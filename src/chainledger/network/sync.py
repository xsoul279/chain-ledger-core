import asyncio

from chainledger.core.models import Block
from chainledger.ledger.errors import InvalidChain
from chainledger.ledger.service import LedgerService
from chainledger.network.client import PeerClient
from chainledger.network.generated import peer_pb2


class Synchronizer:
    def __init__(self, ledger: LedgerService, client: PeerClient):
        self.ledger, self.client = ledger, client
        self._lock = asyncio.Lock()

    async def _blocks(self, address: str, start: int, limit: int) -> list[Block]:
        response = await self.client.call(
            address,
            "GetBlocks",
            peer_pb2.BlocksRequest(
                chain_id=self.ledger.genesis.header.chain_id,
                genesis_hash=self.ledger.genesis.header.block_hash,
                start_height=start,
                limit=limit,
            ),
        )
        return [Block.model_validate_json(body) for body in response.block_json]

    async def sync_from(self, peer_address: str, tip=None) -> bool:
        async with self._lock:
            if tip is None:
                tip = await self.client.call(
                    peer_address,
                    "Ping",
                    peer_pb2.PingRequest(
                        chain_id=self.ledger.genesis.header.chain_id,
                        genesis_hash=self.ledger.genesis.header.block_hash,
                    ),
                )
            if tip.genesis_hash != self.ledger.genesis.header.block_hash:
                raise InvalidChain("Peer has a different genesis")
            local = self.ledger.chain()
            if tip.height <= local[-1].header.height:
                return False
            if tip.height >= 100_000:
                raise InvalidChain("Peer history exceeds the configured block limit")
            low, high = 0, min(local[-1].header.height, tip.height)
            while low < high:
                middle = (low + high + 1) // 2
                block = await self._blocks(peer_address, middle, 1)
                if block and block[0].header.block_hash == local[middle].header.block_hash:
                    low = middle
                else:
                    high = middle - 1
            candidate = local[: low + 1]
            total_bytes = 0
            while len(candidate) <= tip.height:
                batch = await self._blocks(
                    peer_address, len(candidate), min(100, tip.height + 1 - len(candidate))
                )
                if not batch:
                    raise InvalidChain("Peer returned an incomplete chain")
                for block in batch:
                    if block.header.height != len(candidate):
                        raise InvalidChain("Peer returned blocks out of order")
                    total_bytes += len(block.model_dump_json())
                    if total_bytes > 64 * 1024 * 1024:
                        raise InvalidChain("Peer history exceeds the synchronization byte limit")
                    candidate.append(block)
            if candidate[-1].header.block_hash != tip.tip_hash:
                raise InvalidChain("Peer tip changed during synchronization")
            return await asyncio.to_thread(self.ledger.adopt, candidate)
