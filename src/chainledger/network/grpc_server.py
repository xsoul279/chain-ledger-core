import asyncio

import grpc
from pydantic import ValidationError

from chainledger.config import Settings
from chainledger.core.models import Block, Transaction
from chainledger.ledger.errors import Conflict, LedgerError
from chainledger.ledger.service import LedgerService
from chainledger.network.generated import peer_pb2, peer_pb2_grpc
from chainledger.network.peers import PeerRegistry


class PeerService(peer_pb2_grpc.PeerServiceServicer):
    def __init__(
        self, settings: Settings, ledger: LedgerService, peers: PeerRegistry, network=None
    ):
        self.settings, self.ledger, self.peers, self.network = settings, ledger, peers, network

    async def check_chain(self, request, context):
        if request.chain_id != self.settings.chain_id:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Wrong chain ID")
        if request.genesis_hash != self.ledger.genesis.header.block_hash:
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, "Wrong genesis hash")

    async def Ping(self, request, context):
        await self.check_chain(request, context)
        tip = self.ledger.tip.header
        return peer_pb2.PingResponse(
            node_id=self.settings.node_id,
            chain_id=self.settings.chain_id,
            height=tip.height,
            tip_hash=tip.block_hash,
            advertised_address=self.settings.advertised_address,
            genesis_hash=self.ledger.genesis.header.block_hash,
        )

    async def GetPeers(self, request, context):
        await self.check_chain(request, context)
        self.peers.add(request.advertised_address)
        return peer_pb2.PeersResponse(
            addresses=[
                self.settings.advertised_address,
                *[peer.address for peer in self.peers.configured()],
            ]
        )

    async def GetBlocks(self, request, context):
        await self.check_chain(request, context)
        if not 1 <= request.limit <= 100 or request.start_height >= 100_000:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid block range")
        encoded, size = [], 0
        for block in self.ledger.blocks(request.start_height, request.limit):
            body = block.model_dump_json().encode("utf-8")
            if size + len(body) > 3 * 1024 * 1024:
                break
            encoded.append(body)
            size += len(body)
        return peer_pb2.BlocksResponse(block_json=encoded)

    async def GetMempool(self, request, context):
        await self.check_chain(request, context)
        return peer_pb2.MempoolResponse(
            transaction_json=[tx.model_dump_json().encode() for tx in self.ledger.pending(1000)]
        )

    async def SubmitTransaction(self, request, context):
        try:
            tx = Transaction.model_validate_json(request.transaction_json)
            accepted = (
                await self.network.receive_transaction(tx, request.origin_address)
                if self.network
                else await asyncio.to_thread(self.ledger.submit, tx)
            )
            return peer_pb2.Ack(id=tx.txid, accepted=accepted)
        except (LedgerError, ValidationError) as error:
            code = (
                grpc.StatusCode.ALREADY_EXISTS
                if isinstance(error, Conflict)
                else grpc.StatusCode.INVALID_ARGUMENT
            )
            await context.abort(code, str(error))

    async def SubmitBlock(self, request, context):
        try:
            block = Block.model_validate_json(request.block_json)
            accepted = (
                await self.network.receive_block(block, request.origin_address)
                if self.network
                else await asyncio.to_thread(self.ledger.accept_block, block)
            )
            return peer_pb2.Ack(id=block.header.block_hash, accepted=accepted)
        except (LedgerError, ValidationError) as error:
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))


def build_server(
    settings: Settings,
    ledger: LedgerService,
    peers: PeerRegistry,
    network=None,
    *,
    bind: bool = True,
) -> grpc.aio.Server:
    server = grpc.aio.server(options=[("grpc.max_receive_message_length", 4 * 1024 * 1024)])
    peer_pb2_grpc.add_PeerServiceServicer_to_server(
        PeerService(settings, ledger, peers, network), server
    )
    if bind and server.add_insecure_port(settings.grpc_bind) == 0:
        raise RuntimeError(f"Could not bind gRPC listener: {settings.grpc_bind}")
    return server
