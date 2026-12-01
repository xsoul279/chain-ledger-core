from itertools import count

import pytest

from chainledger.core.genesis import genesis_block
from chainledger.core.models import Transaction
from chainledger.ledger.service import LedgerService
from chainledger.storage.sqlite import SQLiteBlockStore


def pytest_addoption(parser):
    parser.addoption("--run-network", action="store_true", help="Run local TCP transport tests")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--run-network"):
        return
    for item in items:
        if "network" in item.keywords:
            item.add_marker(
                pytest.mark.skip(reason="Pass --run-network to test local TCP transport")
            )


@pytest.fixture
def make_transfer():
    def create(amount=10, nonce=0, recipient="carol", sender="alice", chain_id="test"):
        return Transaction(
            chain_id=chain_id, sender=sender, recipient=recipient, amount=amount, nonce=nonce
        )

    return create


@pytest.fixture
def ledger_factory(tmp_path):
    sequence = count()

    def create(balance=100, difficulty=1):
        genesis = genesis_block("test", difficulty, {"alice": balance})
        return LedgerService(SQLiteBlockStore(tmp_path / f"node{next(sequence)}.sqlite3"), genesis)

    return create
