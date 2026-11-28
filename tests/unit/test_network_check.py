import pytest

from scripts import check_network as checks


def test_recovery_restarts_node_when_validation_fails(monkeypatch):
    nodes = [f"http://localhost:{8001 + index}" for index in range(5)]
    commands = []
    stopped = False

    def compose(command, **kwargs):
        nonlocal stopped
        commands.append(command)
        stopped = command[2] == "stop"

    def replicated(active, txid):
        if stopped:
            raise RuntimeError("remaining nodes did not agree")
        return {"height": 1, "hash": "a" * 64}

    monkeypatch.setattr(checks, "discover", lambda active: True)
    monkeypatch.setattr(checks, "submit_transfer", lambda node, **kwargs: {"txid": "b" * 64})
    monkeypatch.setattr(checks, "observed", lambda active, txid: True)
    monkeypatch.setattr(checks, "replicated", replicated)
    monkeypatch.setattr(checks, "failure_detected", lambda active, node_id: True)
    monkeypatch.setattr(checks, "request", lambda url: {"node_id": "node5"})
    with pytest.raises(RuntimeError, match="did not agree"):
        checks.check(nodes, 1, "node5", compose)
    assert commands == [
        ["docker", "compose", "stop", "node5"],
        ["docker", "compose", "start", "node5"],
    ]
    assert not stopped


def test_replication_check_rejects_divergent_tips(monkeypatch):
    nodes = ["http://first", "http://second"]

    def request(url):
        if "/transactions/" in url:
            return {"status": "confirmed", "height": 1, "block_hash": "a" * 64}
        if "/blocks/" in url:
            return {"hash": "a" * 64}
        if "/accounts/" in url:
            return {"balance": 100, "next_nonce": 1}
        return {"height": 2, "tip_hash": "b" * 64 if url.startswith(nodes[0]) else "c" * 64}

    monkeypatch.setattr(checks, "request", request)
    assert checks.replicated(nodes, "d" * 64) is None
