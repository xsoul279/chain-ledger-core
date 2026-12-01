import asyncio
import time
from collections import OrderedDict

import grpc

from chainledger.network.client import PeerClient
from chainledger.network.generated import peer_pb2
from chainledger.network.peers import PeerRegistry


class Gossip:
    def __init__(self, peers: PeerRegistry, client: PeerClient, own_address: str):
        self.peers, self.client, self.own_address = peers, client, own_address
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=1024)
        self._seen: OrderedDict[tuple[str, str], float] = OrderedDict()
        self._slots = asyncio.Semaphore(8)

    def enqueue(self, kind: str, item, exclude: str = "") -> bool:
        identity = item.txid if kind == "transaction" else item.header.block_hash
        key = (kind, identity)
        now = time.monotonic()
        if now - self._seen.get(key, -1000) < 60:
            return False
        try:
            self.queue.put_nowait((kind, item.model_dump_json().encode(), exclude))
        except asyncio.QueueFull:
            return False
        self._seen[key] = now
        self._seen.move_to_end(key)
        while len(self._seen) > 5000:
            self._seen.popitem(last=False)
        return True

    async def _send(self, address: str, method: str, request) -> None:
        async with self._slots:
            try:
                await self.client.call(address, method, request)
            except grpc.RpcError:
                self.peers.failed(address)

    async def run(self) -> None:
        while True:
            kind, payload, exclude = await self.queue.get()
            try:
                if kind == "transaction":
                    method = "SubmitTransaction"
                    request = peer_pb2.TransactionMessage(
                        transaction_json=payload, origin_address=self.own_address
                    )
                else:
                    method = "SubmitBlock"
                    request = peer_pb2.BlockMessage(
                        block_json=payload, origin_address=self.own_address
                    )
                await asyncio.gather(
                    *[
                        self._send(peer.address, method, request)
                        for peer in self.peers.configured()
                        if peer.address != exclude
                    ]
                )
            finally:
                self.queue.task_done()
