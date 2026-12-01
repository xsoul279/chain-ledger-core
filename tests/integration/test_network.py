import asyncio
from types import SimpleNamespace

import grpc
import pytest

from chainledger.config import Settings
from chainledger.consensus.miner import Miner
from chainledger.ledger.service import LedgerService
from chainledger.network.grpc_server import PeerService
from chainledger.network.node import NodeNetwork
from chainledger.network.peers import PeerRegistry

pytestmark = pytest.mark.integration


class RpcFailure(grpc.RpcError):
    pass


class Context:
    async def abort(self, code, detail):
        raise RpcFailure(f"{code}: {detail}")


class Transport:
    def __init__(self):
        self.services = {}
        self.groups = None
        self.calls = []

    def for_node(self, origin):
        transport = self

        class Client:
            async def call(self, address, method, request):
                transport.calls.append((origin, address, method, request))
                if address not in transport.services:
                    raise RpcFailure("Unavailable")
                if (
                    transport.groups is not None
                    and transport.groups[origin] != transport.groups[address]
                ):
                    raise RpcFailure("Partitioned")
                handler = getattr(transport.services[address], method)
                copied = type(request).FromString(request.SerializeToString())
                response = await handler(copied, Context())
                return type(response).FromString(response.SerializeToString())

        return Client()


async def eventually(condition, timeout=4):
    async def wait():
        while not condition():
            await asyncio.sleep(0.01)

    await asyncio.wait_for(wait(), timeout=timeout)


@pytest.fixture
async def network_factory(ledger_factory):
    nodes = []
    transport = Transport()

    def create(index, ledger=None):
        address = f"node{index}:50051"
        settings = Settings(
            node_id=f"node{index}",
            chain_id="test",
            difficulty=1,
            advertised_address=address,
            peer_interval=0.1,
            mining_enabled=False,
        )
        ledger = ledger or ledger_factory()
        peers = PeerRegistry([] if index == 1 else ["node1:50051"], address)
        network = NodeNetwork(settings, ledger, peers)
        client = transport.for_node(address)
        network.client = network.gossip.client = network.synchronizer.client = client
        transport.services[address] = PeerService(settings, ledger, peers, network)
        node = SimpleNamespace(
            ledger=ledger, network=network, peers=peers, address=address, miner=Miner(ledger)
        )
        nodes.append(node)
        return node

    yield create, transport
    for node in nodes:
        await node.network.close()


async def test_five_nodes_discover_gossip_and_confirm(network_factory, make_transfer):
    create, _ = network_factory
    nodes = [create(index) for index in range(1, 6)]
    for node in nodes:
        await node.network.start()
    await eventually(lambda: all(len(node.peers.configured()) == 4 for node in nodes))
    transfer = make_transfer()
    await nodes[0].network.receive_transaction(transfer)
    await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in nodes))
    mined = await nodes[2].miner.mine_next_block()
    nodes[2].network.gossip.enqueue("block", mined)
    await eventually(
        lambda: all(node.ledger.tip.header.block_hash == mined.header.block_hash for node in nodes)
    )
    assert all(node.ledger.account(transfer.recipient)["balance"] == 10 for node in nodes)


async def test_partition_double_spend_resolves_to_longer_valid_chain(
    network_factory, make_transfer
):
    create, transport = network_factory
    nodes = [create(index) for index in range(1, 6)]
    for node in nodes:
        for other in nodes:
            node.peers.add(other.address)
    transport.groups = {node.address: int(index >= 2) for index, node in enumerate(nodes)}
    first = make_transfer(amount=70, recipient="bob")
    second = make_transfer(amount=70, recipient="carol")
    await nodes[0].network.receive_transaction(first)
    await nodes[2].network.receive_transaction(second)
    for node in nodes:
        await node.network.start()
    await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in nodes))
    await nodes[0].miner.mine_next_block()
    await nodes[2].miner.mine_next_block()
    await nodes[2].miner.mine_next_block()
    transport.groups = None
    for node in nodes:
        node.network.wake()
    await eventually(lambda: all(node.ledger.tip.header.height == 2 for node in nodes))
    assert len({node.ledger.tip.header.block_hash for node in nodes}) == 1
    assert all(node.ledger.transaction(first.txid) is None for node in nodes)
    assert all(node.ledger.transaction(second.txid)["status"] == "confirmed" for node in nodes)


async def test_restart_fetches_missing_blocks_and_bootstrap_can_fail(
    network_factory, make_transfer
):
    create, transport = network_factory
    nodes = [create(index) for index in range(1, 6)]
    for node in nodes:
        await node.network.start()
    await eventually(lambda: all(len(node.peers.configured()) == 4 for node in nodes))
    await nodes[0].network.receive_transaction(make_transfer())
    await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in nodes))
    block = await nodes[0].miner.mine_next_block()
    nodes[0].network.gossip.enqueue("block", block)
    await eventually(lambda: all(node.ledger.tip.header.height == 1 for node in nodes))
    stopped = nodes.pop()
    await stopped.network.close()
    transport.services.pop(stopped.address)
    for _ in range(2):
        block = await nodes[1].miner.mine_next_block()
        nodes[1].network.gossip.enqueue("block", block)
    await eventually(lambda: all(node.ledger.tip.header.height == 3 for node in nodes))
    restarted = create(5, LedgerService(stopped.ledger.store, stopped.ledger.genesis))
    await restarted.network.start()
    await eventually(lambda: restarted.ledger.tip.header.height == 3)
    fetched = [
        request.start_height
        for origin, _, method, request in transport.calls
        if origin == restarted.address and method == "GetBlocks"
    ]
    assert 2 in fetched
    await nodes[0].network.close()
    transport.services.pop(nodes[0].address)
    remaining = [*nodes[1:], restarted]
    transfer = make_transfer(nonce=1)
    await remaining[0].network.receive_transaction(transfer)
    await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in remaining))
    block = await remaining[0].miner.mine_next_block()
    remaining[0].network.gossip.enqueue("block", block)
    await eventually(lambda: all(node.ledger.tip.header.height == 4 for node in remaining))
