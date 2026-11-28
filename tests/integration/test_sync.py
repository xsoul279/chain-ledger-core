import json

import pytest

from chainledger.config import Settings
from chainledger.consensus.miner import Miner
from chainledger.ledger.errors import InvalidChain
from chainledger.network.generated import peer_pb2
from chainledger.network.grpc_server import PeerService
from chainledger.network.peers import PeerRegistry
from chainledger.network.sync import Synchronizer


class Context:
    async def abort(self, status, detail):
        raise RuntimeError(f"{status}: {detail}")


class Client:
    def __init__(self, ledger, alter=False):
        self.service = PeerService(
            Settings(chain_id="test", difficulty=1), ledger, PeerRegistry([])
        )
        self.calls = []
        self.alter = alter

    async def call(self, address, method, request):
        self.calls.append((method, request))
        response = await getattr(self.service, method)(request, Context())
        if self.alter and method == "GetBlocks":
            blocks = []
            for body in response.block_json:
                block = json.loads(body)
                if block["transactions"]:
                    block["transactions"][0]["amount"] += 1
                blocks.append(json.dumps(block).encode())
            return peer_pb2.BlocksResponse(block_json=blocks)
        return response


async def test_sync_fetches_only_history_after_the_common_ancestor(ledger_factory):
    local, remote = ledger_factory(), ledger_factory()
    first = await Miner(remote).mine_next_block()
    local.accept_block(first)
    await Miner(remote).mine_next_block()
    await Miner(remote).mine_next_block()
    client = Client(remote)
    assert await Synchronizer(local, client).sync_from("peer:50051")
    assert local.tip == remote.tip
    assert any(
        method == "GetBlocks" and request.start_height == 2 for method, request in client.calls
    )


async def test_sync_rejects_altered_transaction_content(ledger_factory, make_transfer):
    local, remote = ledger_factory(), ledger_factory()
    remote.submit(make_transfer())
    await Miner(remote).mine_next_block()
    with pytest.raises(InvalidChain, match="transaction hash"):
        await Synchronizer(local, Client(remote, alter=True)).sync_from("peer:50051")
    assert local.tip.header.height == 0
    assert local.account("alice")["balance"] == 100
