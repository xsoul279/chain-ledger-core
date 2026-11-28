import pytest

from chainledger.consensus.chain_selection import select_chain, validate_chain
from chainledger.consensus.pow import mine_header
from chainledger.core.genesis import genesis_block
from chainledger.core.models import Block, BlockHeader, transaction_hash
from chainledger.ledger.errors import InvalidChain


def mined_block(previous, transactions):
    header = BlockHeader(
        chain_id=previous.header.chain_id,
        height=previous.header.height + 1,
        previous_hash=previous.header.block_hash,
        transactions_hash=transaction_hash(transactions),
        timestamp=previous.header.timestamp + 1,
        difficulty=previous.header.difficulty,
        nonce=0,
    )
    mined = mine_header(header, 100_000)
    assert mined is not None
    return Block(header=mined, transactions=transactions)


def test_chain_replay_applies_valid_transactions(make_transfer):
    genesis = genesis_block("test", 1, {"alice": 100})
    transfer = make_transfer()
    block = mined_block(genesis, [transfer])
    accounts, confirmed = validate_chain([genesis, block], genesis)
    assert accounts["alice"].balance == 90
    assert accounts["carol"].balance == 10
    assert confirmed == {transfer.txid}


def test_longer_valid_chain_wins_and_ties_keep_current_tip(make_transfer):
    genesis = genesis_block("test", 1, {"alice": 100})
    local = [genesis, mined_block(genesis, [make_transfer(recipient="bob")])]
    remote = [genesis, mined_block(genesis, [make_transfer(recipient="carol")])]
    assert select_chain(local, remote) is local
    remote.append(mined_block(remote[-1], []))
    assert select_chain(local, remote) is remote


def test_invalid_transaction_hash_rejects_an_entire_candidate(make_transfer):
    genesis = genesis_block("test", 1, {"alice": 100})
    block = mined_block(genesis, [make_transfer()])
    altered = block.model_copy(update={"transactions": [make_transfer(amount=11)]})
    with pytest.raises(InvalidChain, match="transaction hash"):
        select_chain([genesis], [genesis, altered])
