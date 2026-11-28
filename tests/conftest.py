import pytest

from chainledger.core.models import Transaction


@pytest.fixture
def make_transfer():
    def create(amount=10, nonce=0, recipient="carol", sender="alice", chain_id="test"):
        return Transaction(
            chain_id=chain_id, sender=sender, recipient=recipient, amount=amount, nonce=nonce
        )

    return create
