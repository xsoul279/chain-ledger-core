import pytest

from chainledger.ledger.errors import Conflict
from chainledger.ledger.mempool import Mempool
from chainledger.ledger.state import AccountState


def test_pending_transfers_reserve_funds_and_require_contiguous_nonces(make_transfer):
    pool = Mempool()
    accounts = {"alice": AccountState(100)}
    assert pool.admit(make_transfer(amount=70), accounts, "test")
    with pytest.raises(Conflict, match="funds"):
        pool.admit(make_transfer(amount=40, nonce=1), accounts, "test")
    with pytest.raises(Conflict, match="nonce"):
        pool.admit(make_transfer(amount=10, nonce=2), accounts, "test")
    assert pool.admit(make_transfer(amount=30, nonce=1), accounts, "test")
    assert pool.pending_state("alice", accounts) == AccountState(0, 2)


def test_duplicate_admission_is_idempotent_at_capacity(make_transfer):
    pool = Mempool(limit=1)
    accounts = {"alice": AccountState(100)}
    transaction = make_transfer()
    assert pool.admit(transaction, accounts, "test")
    assert not pool.admit(transaction, accounts, "test")
    with pytest.raises(Conflict, match="full"):
        pool.admit(make_transfer(nonce=1), accounts, "test")


def test_rebuild_removes_confirmed_and_unfunded_transactions(make_transfer):
    confirmed = make_transfer()
    valid = make_transfer(nonce=1, amount=70)
    unfunded = make_transfer(nonce=2, amount=30)
    pool = Mempool.rebuild(
        [unfunded, valid, confirmed],
        {"alice": AccountState(90, 1)},
        "test",
        {confirmed.txid},
        10,
    )
    assert pool.snapshot() == [valid]
