import grpc

from chainledger.network.generated import peer_pb2_grpc


class PeerClient:
    def __init__(self, timeout: float = 2):
        self.timeout = timeout

    async def call(self, address: str, method: str, request):
        async with grpc.aio.insecure_channel(
            address, options=[("grpc.max_receive_message_length", 4 * 1024 * 1024)]
        ) as channel:
            stub = peer_pb2_grpc.PeerServiceStub(channel)
            return await getattr(stub, method)(request, timeout=self.timeout)
