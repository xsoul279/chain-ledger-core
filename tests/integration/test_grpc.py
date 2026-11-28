import grpc
import pytest

from chainledger.config import Settings
from chainledger.network.generated import peer_pb2, peer_pb2_grpc
from chainledger.network.grpc_server import PeerService, build_server
from chainledger.network.peers import PeerRegistry

pytestmark = pytest.mark.integration


class RpcFailure(grpc.RpcError):
    def __init__(self, status, message):
        self.status, self.message = status, message

    def code(self):
        return self.status


class Context:
    async def abort(self, status, message):
        raise RpcFailure(status, message)


async def test_peer_service_validation_and_writes(ledger_factory, make_transfer):
    ledger = ledger_factory()
    service = PeerService(Settings(chain_id="test", difficulty=1), ledger, PeerRegistry([]))
    identity = dict(chain_id="test", genesis_hash=ledger.genesis.header.block_hash)
    response = await service.Ping(peer_pb2.PingRequest(**identity), Context())
    assert response.height == 0
    assert response.genesis_hash == ledger.genesis.header.block_hash
    with pytest.raises(RpcFailure) as error:
        await service.Ping(peer_pb2.PingRequest(chain_id="wrong"), Context())
    assert error.value.code() == grpc.StatusCode.FAILED_PRECONDITION
    with pytest.raises(RpcFailure):
        await service.GetBlocks(peer_pb2.BlocksRequest(**identity, limit=0), Context())
    with pytest.raises(RpcFailure) as error:
        await service.SubmitBlock(peer_pb2.BlockMessage(block_json=b"{}"), Context())
    assert error.value.code() == grpc.StatusCode.INVALID_ARGUMENT
    tx = make_transfer()
    result = await service.SubmitTransaction(
        peer_pb2.TransactionMessage(transaction_json=tx.model_dump_json().encode()), Context()
    )
    assert result.accepted
    pending = await service.GetMempool(peer_pb2.MempoolRequest(**identity), Context())
    assert len(pending.transaction_json) == 1


@pytest.mark.network
async def test_grpc_transport(ledger_factory):
    ledger = ledger_factory()
    settings = Settings(chain_id="test", difficulty=1)
    server = build_server(settings, ledger, PeerRegistry([]), bind=False)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = peer_pb2_grpc.PeerServiceStub(channel)
            response = await stub.Ping(
                peer_pb2.PingRequest(
                    chain_id="test",
                    genesis_hash=ledger.genesis.header.block_hash,
                ),
                timeout=2,
            )
            assert response.tip_hash == ledger.tip.header.block_hash
    finally:
        await server.stop(grace=0)
