import asyncio
import logging

import grpc
from pydantic import ValidationError

from chainledger.config import Settings
from chainledger.consensus.pow import valid_proof
from chainledger.core.models import Block, Transaction
from chainledger.ledger.errors import InvalidChain, LedgerError, MissingParent
from chainledger.ledger.service import LedgerService
from chainledger.network.client import PeerClient
from chainledger.network.generated import peer_pb2
from chainledger.network.gossip import Gossip
from chainledger.network.peers import PeerRegistry
from chainledger.network.sync import Synchronizer

logger = logging.getLogger(__name__)


class NodeNetwork:
    def __init__(self, settings: Settings, ledger: LedgerService, peers: PeerRegistry):
        self.settings, self.ledger, self.peers = settings, ledger, peers
        self.client = PeerClient(settings.rpc_timeout)
        self.gossip = Gossip(peers, self.client, settings.advertised_address)
        self.synchronizer = Synchronizer(ledger, self.client)
        self._wake = asyncio.Event()
        self._slots = asyncio.Semaphore(8)
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self.gossip.run()),
            asyncio.create_task(self._maintain()),
        ]

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def wake(self) -> None:
        self._wake.set()

    async def receive_transaction(self, transaction: Transaction, origin: str = "") -> bool:
        accepted = await asyncio.to_thread(self.ledger.submit, transaction)
        if accepted:
            self.gossip.enqueue("transaction", transaction, origin)
        return accepted

    async def receive_block(self, block: Block, origin: str = "") -> bool:
        try:
            accepted = await asyncio.to_thread(self.ledger.accept_block, block)
        except MissingParent:
            if (
                block.header.chain_id != self.settings.chain_id
                or not valid_proof(block.header, self.settings.difficulty)
                or not block.has_valid_transactions_hash()
            ):
                raise InvalidChain("Invalid announced block") from None
            if origin:
                self.peers.add(origin)
            self.wake()
            return False
        if accepted:
            self.gossip.enqueue("block", block, origin)
        return accepted

    async def _visit(self, address: str) -> None:
        async with self._slots:
            try:
                identity = dict(
                    chain_id=self.settings.chain_id,
                    genesis_hash=self.ledger.genesis.header.block_hash,
                )
                tip = await self.client.call(address, "Ping", peer_pb2.PingRequest(**identity))
                if tip.genesis_hash != self.ledger.genesis.header.block_hash:
                    raise InvalidChain("Peer has a different genesis")
                self.peers.succeeded(address, tip)
                response = await self.client.call(
                    address,
                    "GetPeers",
                    peer_pb2.PeersRequest(
                        **identity,
                        advertised_address=self.settings.advertised_address,
                    ),
                )
                for discovered in response.addresses[: self.settings.peer_limit]:
                    self.peers.add(discovered)
                await self.synchronizer.sync_from(address, tip)
                pending = await self.client.call(
                    address, "GetMempool", peer_pb2.MempoolRequest(**identity)
                )
                for body in pending.transaction_json[:1000]:
                    try:
                        await self.receive_transaction(
                            Transaction.model_validate_json(body), address
                        )
                    except (LedgerError, ValidationError):
                        continue
            except grpc.RpcError:
                self.peers.failed(address)
            except (LedgerError, ValidationError) as error:
                logger.warning("Rejected peer history from %s: %s", address, error)

    async def synchronize(self) -> None:
        await asyncio.gather(*[self._visit(peer.address) for peer in self.peers.configured()])

    async def _maintain(self) -> None:
        while True:
            self._wake.clear()
            await self.synchronize()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.settings.peer_interval)
            except asyncio.TimeoutError:
                continue
