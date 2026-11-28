import asyncio

from chainledger.core.models import Transaction
from chainledger.network.gossip import Gossip
from chainledger.network.peers import PeerRegistry


class Client:
    def __init__(self):
        self.calls = []

    async def call(self, address, method, request):
        self.calls.append((address, method, request))


async def drain(gossip):
    task = asyncio.create_task(gossip.run())
    try:
        await asyncio.wait_for(gossip.queue.join(), timeout=2)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_relay_preserves_transaction_and_skips_the_sender(make_transfer):
    client = Client()
    peers = PeerRegistry(["sender:50051", "neighbor:50051"])
    gossip = Gossip(peers, client, "local:50051")
    transaction = make_transfer()
    assert gossip.enqueue("transaction", transaction, "sender:50051")
    await drain(gossip)
    assert len(client.calls) == 1
    address, method, message = client.calls[0]
    assert address == "neighbor:50051"
    assert method == "SubmitTransaction"
    assert message.origin_address == "local:50051"
    assert Transaction.model_validate_json(message.transaction_json) == transaction


async def test_duplicate_messages_are_relayed_once(make_transfer):
    client = Client()
    gossip = Gossip(PeerRegistry(["neighbor:50051"]), client, "local:50051")
    assert gossip.enqueue("transaction", make_transfer())
    assert not gossip.enqueue("transaction", make_transfer())
    await drain(gossip)
    assert len(client.calls) == 1
