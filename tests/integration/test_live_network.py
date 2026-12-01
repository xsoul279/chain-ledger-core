import asyncio
from types import SimpleNamespace

import pytest

from chainledger.config import Settings
from chainledger.consensus.miner import Miner
from chainledger.ledger.service import LedgerService
from chainledger.network.grpc_server import build_server
from chainledger.network.node import NodeNetwork
from chainledger.network.peers import PeerRegistry

pytestmark = [pytest.mark.integration, pytest.mark.network]


async def eventually(condition):
    async def wait():
        while not condition():
            await asyncio.sleep(0.02)

    await asyncio.wait_for(wait(), timeout=15)


async def test_five_tcp_peers_replicate_and_recover_a_restarted_fork(
    ledger_factory, make_transfer, tmp_path
):
    created = []

    async def start(index, ledger=None, address=None):
        ledger = ledger or ledger_factory()
        settings = Settings(
            node_id=f"node{index}",
            chain_id="test",
            difficulty=1,
            peer_interval=0.1,
            rpc_timeout=1.0,
            mining_enabled=False,
        )
        peers = PeerRegistry(
            [] if index == 1 else [created[0].address],
            address or "",
            path=tmp_path / f"peers{index}.json",
        )
        network = NodeNetwork(settings, ledger, peers)
        server = build_server(settings, ledger, peers, network, bind=False)
        port = server.add_insecure_port(address or "127.0.0.1:0")
        actual_address = address or f"127.0.0.1:{port}"
        settings.advertised_address = peers.own_address = network.gossip.own_address = (
            actual_address
        )
        node = SimpleNamespace(
            ledger=ledger,
            network=network,
            peers=peers,
            address=actual_address,
            miner=Miner(ledger),
            server=server,
        )
        created.append(node)
        await server.start()
        await network.start()
        return node

    async def stop(node):
        await node.network.close()
        await node.server.stop(grace=0)

    try:
        nodes = [await start(index) for index in range(1, 6)]
        await eventually(
            lambda: all(sum(peer.alive for peer in node.peers.configured()) == 4 for node in nodes)
        )
        first = make_transfer(recipient="bob")
        await nodes[0].network.receive_transaction(first)
        await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in nodes))
        block = await nodes[1].miner.mine_next_block()
        nodes[1].network.gossip.enqueue("block", block)
        await eventually(
            lambda: all(
                node.ledger.tip.header.block_hash == block.header.block_hash for node in nodes
            )
        )

        stopped = nodes.pop()
        await stop(stopped)
        await stopped.network.receive_transaction(
            make_transfer(nonce=1, amount=5, recipient="carol")
        )
        await stopped.miner.mine_next_block()

        competing = make_transfer(nonce=1, amount=7, recipient="dave")
        await nodes[1].network.receive_transaction(competing)
        await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in nodes))
        for _ in range(2):
            block = await nodes[1].miner.mine_next_block()
            nodes[1].network.gossip.enqueue("block", block)
        await eventually(lambda: all(node.ledger.tip.header.height == 3 for node in nodes))

        restarted = await start(
            5, LedgerService(stopped.ledger.store, stopped.ledger.genesis), stopped.address
        )
        nodes.append(restarted)
        await eventually(
            lambda: all(
                node.ledger.tip.header.block_hash == block.header.block_hash for node in nodes
            )
        )
        assert all(node.ledger.account("carol")["balance"] == 0 for node in nodes)
        assert all(node.ledger.account("dave")["balance"] == 7 for node in nodes)

        await stop(nodes[0])
        remaining = nodes[1:]
        final = make_transfer(nonce=2, amount=1, recipient="bob")
        await remaining[0].network.receive_transaction(final)
        await eventually(lambda: all(len(node.ledger.pending()) == 1 for node in remaining))
        block = await remaining[0].miner.mine_next_block()
        remaining[0].network.gossip.enqueue("block", block)
        await eventually(
            lambda: all(
                node.ledger.tip.header.block_hash == block.header.block_hash for node in remaining
            )
        )
        assert all(node.ledger.account("bob")["balance"] == 11 for node in remaining)
    finally:
        for node in reversed(created):
            await stop(node)
