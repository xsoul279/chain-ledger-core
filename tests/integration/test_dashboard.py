from contextlib import ExitStack
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from chainledger.api.app import create_app
from chainledger.api.dashboard import (
    ComposeControls,
    DashboardGateway,
    attach_dashboard,
    create_demo_app,
)
from chainledger.config import Settings

pytestmark = pytest.mark.integration
ACTION_HEADERS = {"X-ChainLedger-Dashboard": "1"}


class LocalGateway(DashboardGateway):
    def __init__(self, clients):
        super().__init__({name: "http://unused" for name in [*clients, "node5"]})
        self.clients = clients

    async def request(self, node_id, path, payload=None):
        if node_id not in self.targets:
            raise HTTPException(404, "Unknown node")
        if node_id not in self.clients:
            raise HTTPException(503, "Node is unreachable")
        response = self.clients[node_id].request(
            "POST" if payload is not None else "GET", path, json=payload
        )
        if response.is_error:
            raise HTTPException(response.status_code, response.json()["detail"])
        return response.json()


@pytest.fixture
def console(tmp_path):
    with ExitStack() as stack:
        settings = Settings(data_dir=tmp_path / "ledger", difficulty=1)
        node = stack.enter_context(TestClient(create_app(settings, start_grpc=False)))
        gateway = LocalGateway({"node1": node})
        app = FastAPI()
        attach_dashboard(app, gateway.targets, gateway=gateway)
        yield stack.enter_context(TestClient(app)), node


def test_dashboard_serves_packaged_assets_and_keeps_node_identity(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path), start_grpc=False)) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "A shared ledger, live." in response.text
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/info").json()["node_id"] == "node1"
        assert client.get("/dashboard/config").json()["controls"] is False


def test_console_snapshot_distinguishes_a_stopped_node(console):
    client, _ = console
    snapshot = client.get("/dashboard/nodes").json()
    online, offline = snapshot["nodes"]
    assert online["reachable"] is True
    assert online["status"]["height"] == 0
    assert offline["id"] == "node5"
    assert offline["reachable"] is False
    assert "status" not in offline


def test_browser_transfer_uses_real_pending_nonce_and_confirms(console):
    client, node = console
    transfer = {"sender": "alice", "recipient": "bob", "amount": 25}
    endpoint = "/dashboard/nodes/node1/transactions"
    first = client.post(endpoint, json=transfer, headers=ACTION_HEADERS).json()
    assert first["transaction"]["nonce"] == 0
    assert first["status"] == "pending"
    second = client.post(endpoint, json=transfer, headers=ACTION_HEADERS).json()
    assert second["transaction"]["nonce"] == 1
    assert second["txid"] != first["txid"]
    assert node.get("/accounts/alice").json()["available_balance"] == 999_950
    mined = client.post("/dashboard/nodes/node1/mine", headers=ACTION_HEADERS)
    assert mined.status_code == 200
    confirmed = client.get(f"{endpoint}/{first['txid']}").json()
    assert confirmed["status"] == "confirmed"
    assert confirmed["block_hash"] == mined.json()["hash"]
    assert client.get("/dashboard/nodes/node1/accounts/bob").json()["balance"] == 1_000_050
    assert len(client.get("/dashboard/nodes/node1/blocks?limit=1").json()) == 1
    assert client.get("/dashboard/nodes/node1/blocks/0").json()["header"]["height"] == 0


def test_dashboard_keeps_validation_and_conflict_errors(console):
    client, _ = console
    endpoint = "/dashboard/nodes/node1/transactions"
    for amount in [0, -1, True, 1.5, "25"]:
        assert (
            client.post(
                endpoint,
                json={"sender": "alice", "recipient": "bob", "amount": amount},
                headers=ACTION_HEADERS,
            ).status_code
            == 422
        )
    excessive = client.post(
        endpoint,
        json={"sender": "alice", "recipient": "bob", "amount": 1_000_001},
        headers=ACTION_HEADERS,
    )
    assert excessive.status_code == 409
    assert client.get("/dashboard/nodes/unknown/blocks").status_code == 404
    assert client.get("/dashboard/nodes/node1/blocks?limit=1000").status_code == 422
    assert client.get("/dashboard/nodes/node1/blocks/-1").status_code == 422
    assert client.get("/dashboard/nodes/node5/accounts/alice").status_code == 503


def test_dashboard_actions_reject_cross_origin_requests(console):
    client, node = console
    endpoint = "/dashboard/nodes/node1/transactions"
    transfer = {"sender": "alice", "recipient": "bob", "amount": 25}
    assert client.post(endpoint, json=transfer).status_code == 403
    assert (
        client.post(
            endpoint, json=transfer, headers={**ACTION_HEADERS, "Origin": "https://other.example"}
        ).status_code
        == 403
    )
    assert node.get("/mempool").json() == []
    assert (
        client.post(
            endpoint, json=transfer, headers={**ACTION_HEADERS, "Origin": "http://testserver"}
        ).status_code
        == 202
    )


def test_node_dashboard_does_not_enable_docker_controls(console):
    client, _ = console
    response = client.post(
        "/dashboard/nodes/node1/power", json={"state": "stop"}, headers=ACTION_HEADERS
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_compose_controls_limit_commands_to_known_services(tmp_path, monkeypatch):
    run = Mock(return_value=Mock(returncode=0))
    monkeypatch.setattr("chainledger.api.dashboard.subprocess.run", run)
    controls = ComposeControls(tmp_path, {"node5"})
    assert await controls.change("node5", "stop") == {"node_id": "node5", "requested_state": "stop"}
    assert await controls.change("node5", "start") == {
        "node_id": "node5",
        "requested_state": "start",
    }
    assert run.call_args.args[0] == ["docker", "compose", "start", "node5"]
    assert run.call_args.kwargs["cwd"] == tmp_path
    for node, state in [("node1", "stop"), ("node5", "down"), ("node5; echo bad", "stop")]:
        with pytest.raises(HTTPException):
            await controls.change(node, state)
    assert run.call_count == 2


def test_demo_console_is_restricted_to_local_hostnames(tmp_path):
    with TestClient(create_demo_app(tmp_path), base_url="http://localhost:8080") as client:
        assert client.get("/dashboard/config").json()["controls"] is True
        assert client.get("/", headers={"Host": "other.example"}).status_code == 400
    with TestClient(
        create_demo_app(tmp_path, controls_enabled=False), base_url="http://localhost:8080"
    ) as client:
        assert client.get("/dashboard/config").json()["controls"] is False
