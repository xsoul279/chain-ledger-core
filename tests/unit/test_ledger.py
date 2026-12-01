import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from chainledger.consensus.chain_selection import validate_chain
from chainledger.consensus.miner import Miner
from chainledger.core.genesis import genesis_block
from chainledger.ledger.errors import Conflict, InvalidChain, InvalidTransaction
from chainledger.ledger.service import LedgerService


def test_mempool_reserves_funds_and_enforces_sequential_nonces(ledger_factory, make_transfer):
    ledger = ledger_factory()
    tx = make_transfer(amount=70)
    assert ledger.submit(tx)
    assert not ledger.submit(tx)
    assert ledger.account(tx.sender)["available_balance"] == 30
    with pytest.raises(Conflict, match="funds"):
        ledger.submit(make_transfer(amount=40, nonce=1))
    with pytest.raises(Conflict, match="nonce"):
        ledger.submit(make_transfer(amount=10, nonce=0))
    with pytest.raises(Conflict, match="nonce"):
        ledger.submit(make_transfer(amount=10, nonce=2))
    assert ledger.submit(make_transfer(amount=30, nonce=1))


def test_wrong_network_does_not_enter_pool(ledger_factory, make_transfer):
    ledger = ledger_factory()
    with pytest.raises(InvalidTransaction, match="chain"):
        ledger.submit(make_transfer(chain_id="other"))
    assert ledger.pending() == []


def test_unconfirmed_incoming_funds_cannot_be_spent(ledger_factory, make_transfer):
    ledger = ledger_factory()
    second = make_transfer(sender="bob")
    ledger.submit(make_transfer(recipient=second.sender))
    with pytest.raises(Conflict, match="funds"):
        ledger.submit(second)


def test_concurrent_conflicting_submissions_admit_one(ledger_factory, make_transfer):
    ledger = ledger_factory()
    transactions = [make_transfer(recipient=name) for name in ["bob", "carol"]]

    def submit(tx):
        try:
            return ledger.submit(tx)
        except Conflict:
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sum(executor.map(submit, transactions)) == 1
    assert len(ledger.pending()) == 1


async def test_mining_confirmation_and_restart(ledger_factory, make_transfer):
    ledger = ledger_factory()
    tx = make_transfer(amount=25)
    ledger.submit(tx)
    block = await Miner(ledger).mine_next_block()
    assert block.header.height == 1
    assert ledger.pending() == []
    assert ledger.account(tx.sender)["balance"] == 75
    assert ledger.transaction(tx.txid)["height"] == 1
    restarted = LedgerService(ledger.store, ledger.genesis)
    assert restarted.tip == block
    assert restarted.account(tx.recipient)["balance"] == 25
    assert not restarted.submit(tx)


def test_pending_transactions_survive_restart(ledger_factory, make_transfer):
    ledger = ledger_factory()
    tx = make_transfer()
    ledger.submit(tx)
    restarted = LedgerService(ledger.store, ledger.genesis)
    assert restarted.pending() == [tx]


async def test_reorg_restores_orphans_and_keeps_current_tip_on_ties(ledger_factory, make_transfer):
    local, peer = ledger_factory(), ledger_factory()
    tx = make_transfer()
    local.submit(tx)
    await Miner(local).mine_next_block()
    await Miner(peer).mine_next_block()
    assert not local.adopt(peer.chain())
    await Miner(peer).mine_next_block()
    assert local.adopt(peer.chain())
    assert local.tip == peer.tip
    assert local.account(tx.sender)["balance"] == 100
    assert local.pending() == [tx]


async def test_conflicting_spend_is_removed_after_reorg(ledger_factory, make_transfer):
    local, peer = ledger_factory(), ledger_factory()
    first = make_transfer(recipient="bob")
    second = make_transfer(recipient="carol")
    local.submit(first)
    peer.submit(second)
    await Miner(local).mine_next_block()
    await Miner(peer).mine_next_block()
    await Miner(peer).mine_next_block()
    local.adopt(peer.chain())
    assert local.transaction(first.txid) is None
    assert local.transaction(second.txid)["status"] == "confirmed"
    assert local.pending() == []


async def test_invalid_longer_chain_never_replaces_state(ledger_factory):
    local, peer = ledger_factory(), ledger_factory()
    await Miner(peer).mine_next_block()
    await Miner(peer).mine_next_block()
    chain = peer.chain()
    chain[-1] = chain[-1].model_copy(
        update={"header": chain[-1].header.model_copy(update={"difficulty": 2})}
    )
    with pytest.raises(InvalidChain, match="proof"):
        local.adopt(chain)
    assert local.tip.header.height == 0
    assert not local.pending()


async def test_invalid_stored_transactions_are_rejected(ledger_factory, make_transfer):
    ledger = ledger_factory()
    ledger.submit(make_transfer())
    await Miner(ledger).mine_next_block()
    damaged = ledger.tip.model_copy(update={"transactions": [make_transfer(amount=11)]})
    with sqlite3.connect(ledger.store.path) as connection:
        connection.execute(
            "UPDATE blocks SET body = ? WHERE height = 1", (damaged.model_dump_json(),)
        )
    with pytest.raises(InvalidChain, match="transaction hash"):
        LedgerService(ledger.store, ledger.genesis)


def test_failed_persistence_does_not_publish_new_pending_state(
    ledger_factory, make_transfer, monkeypatch
):
    ledger = ledger_factory()

    def fail(*args):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(ledger.store, "save_pending", fail)
    with pytest.raises(sqlite3.OperationalError):
        ledger.submit(make_transfer())
    assert ledger.pending() == []


def test_allocations_are_bound_to_genesis_and_supply_is_bounded(make_transfer):
    sender = make_transfer().sender
    first = genesis_block("test", 1, {sender: 100})
    second = genesis_block("test", 1, {sender: 101})
    assert first.header.block_hash != second.header.block_hash
    with pytest.raises(InvalidChain, match="Genesis"):
        validate_chain([second], first)
    with pytest.raises(ValueError, match="supply"):
        genesis_block("test", 1, {sender: 2**63 - 1, "b" * 64: 1})


async def test_miner_serializes_simultaneous_requests(ledger_factory):
    ledger = ledger_factory()
    miner = Miner(ledger)
    blocks = await asyncio.gather(miner.mine_next_block(), miner.mine_next_block())
    assert [block.header.height for block in blocks] == [1, 2]


@pytest.mark.parametrize("mutation", ["overspend", "allocation", "future_timestamp"])
def test_invalid_blocks_cannot_change_state(ledger_factory, make_transfer, mutation):
    from chainledger.consensus.pow import mine_header
    from chainledger.core.models import transaction_hash

    ledger = ledger_factory()
    tx = make_transfer(amount=101 if mutation == "overspend" else 10)
    candidate = ledger.candidate()
    header = candidate.header.model_copy(update={"transactions_hash": transaction_hash([tx])})
    if mutation == "future_timestamp":
        header = header.model_copy(update={"timestamp": header.timestamp + 3600})
    mined = mine_header(header, 100_000)
    assert mined is not None
    block = candidate.model_copy(update={"header": mined, "transactions": [tx]})
    if mutation == "allocation":
        block = block.model_copy(update={"allocations": {tx.recipient: 1}})
    with pytest.raises(InvalidChain):
        ledger.accept_block(block)
    assert ledger.tip.header.height == 0
    assert ledger.account(tx.sender)["balance"] == 100


async def test_block_write_failure_rolls_back_database_and_memory(
    ledger_factory, make_transfer, monkeypatch
):
    from chainledger.consensus.pow import mine_header

    ledger = ledger_factory()
    ledger.submit(make_transfer())
    candidate = ledger.candidate()
    mined = mine_header(candidate.header, 100_000)
    block = candidate.model_copy(update={"header": mined})

    def fail(*args):
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(ledger.store, "_write_pending", fail)
    with pytest.raises(sqlite3.OperationalError):
        ledger.accept_block(block)
    assert ledger.tip.header.height == 0
    assert len(ledger.store.read_blocks()) == 1
    assert len(ledger.pending()) == 1
