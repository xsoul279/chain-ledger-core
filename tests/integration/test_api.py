import pytest
from fastapi.testclient import TestClient

from chainledger.api.app import create_app
from chainledger.config import Settings

pytestmark = pytest.mark.integration


def settings_at(path):
    return Settings(data_dir=path, chain_id="test", difficulty=1, mining_enabled=False)


def test_api_reads(tmp_path):
    with TestClient(create_app(settings_at(tmp_path), start_grpc=False)) as client:
        assert client.get("/info").json()["api_docs"] == "/docs"
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/status").json()["height"] == 0
        assert client.get("/blocks").json()[0]["header"]["height"] == 0
        assert client.get("/blocks/1").status_code == 404
        assert client.get("/blocks?limit=1000").status_code == 422
        assert client.get("/accounts/carol").json()["balance"] == 0
        assert client.get("/accounts/invalid@name").status_code == 422
        assert client.get("/transactions/" + "f" * 64).status_code == 404


def test_transfer_mining_and_persisted_balance(tmp_path, make_transfer):
    settings = settings_at(tmp_path)
    transaction = make_transfer(amount=25)
    with TestClient(create_app(settings, start_grpc=False)) as client:
        sender = "/accounts/alice"
        recipient = "/accounts/carol"
        assert client.get(sender).json()["balance"] == 1_000_000
        submitted = client.post("/transactions", json=transaction.model_dump())
        assert submitted.status_code == 202
        assert submitted.json()["status"] == "pending"
        assert client.get(sender).json()["available_balance"] == 999_975
        assert client.get(recipient).json()["balance"] == 0
        assert len(client.get("/mempool").json()) == 1
        assert not client.post("/transactions", json=transaction.model_dump()).json()["accepted"]
        mined = client.post("/mining/mine")
        assert mined.status_code == 200
        assert mined.json()["block"]["header"]["height"] == 1
        assert client.get("/mempool").json() == []
        assert client.get("/transactions/" + transaction.txid).json()["status"] == "confirmed"
        tip = client.get("/status").json()["tip_hash"]
    with TestClient(create_app(settings, start_grpc=False)) as client:
        assert client.get("/status").json()["tip_hash"] == tip
        assert client.get(recipient).json()["balance"] == 25
        assert client.get(sender).json()["next_nonce"] == 1


def test_invalid_transfers_and_conflicts_are_rejected(tmp_path, make_transfer):
    with TestClient(create_app(settings_at(tmp_path), start_grpc=False)) as client:
        assert (
            client.post(
                "/transactions", json=make_transfer(chain_id="other").model_dump()
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/transactions", json=make_transfer(amount=1_000_001).model_dump()
            ).status_code
            == 409
        )
        assert client.post("/transactions", json=make_transfer().model_dump()).status_code == 202
        assert (
            client.post("/transactions", json=make_transfer(amount=11).model_dump()).status_code
            == 409
        )
        assert len(client.get("/mempool").json()) == 1


def test_failed_submission_does_not_change_state(tmp_path):
    with TestClient(create_app(settings_at(tmp_path), start_grpc=False)) as client:
        assert client.post("/transactions", json={}).status_code == 422
        assert client.get("/accounts/alice").json()["balance"] == 1_000_000
        assert client.get("/mempool").json() == []


def test_configured_allocations_are_shared(tmp_path):
    settings = settings_at(tmp_path)
    settings.genesis_allocations = {"alice": 123}
    with TestClient(create_app(settings, start_grpc=False)) as client:
        assert client.get("/accounts/alice").json()["balance"] == 123
        assert client.get("/status").json()["total_supply"] == 123
