import pytest
from pydantic import ValidationError

from chainledger.consensus.pow import mine_header, valid_proof
from chainledger.core.genesis import genesis_block
from chainledger.core.models import Transaction, transaction_hash


@pytest.mark.parametrize("amount", [0, -1, 1.5, True, "10"])
def test_amount_requires_positive_integer_units(amount):
    with pytest.raises(ValidationError):
        Transaction(chain_id="test", sender="alice", recipient="bob", amount=amount, nonce=0)


@pytest.mark.parametrize("nonce", [-1, 1.5, True, "0"])
def test_nonce_requires_nonnegative_integer(nonce):
    with pytest.raises(ValidationError):
        Transaction(chain_id="test", sender="alice", recipient="bob", amount=1, nonce=nonce)


@pytest.mark.parametrize("account", ["", "Alice", "alice@example.com", "a" * 65])
def test_account_names_are_validated(account):
    with pytest.raises(ValidationError):
        Transaction(chain_id="test", sender=account, recipient="bob", amount=1, nonce=0)


def test_unknown_fields_are_rejected(make_transfer):
    with pytest.raises(ValidationError):
        Transaction.model_validate({**make_transfer().model_dump(), "fee": 0})


def test_transaction_identity_and_round_trip(make_transfer):
    transaction = make_transfer()
    assert Transaction.model_validate_json(transaction.model_dump_json()) == transaction
    assert transaction.txid == make_transfer().txid
    assert transaction.txid != make_transfer(amount=11).txid


def test_shared_genesis_is_deterministic_and_network_specific():
    assert genesis_block("test", 1) == genesis_block("test", 1)
    assert genesis_block("test", 1) != genesis_block("other-network", 1)
    assert genesis_block("test", 1).has_valid_transactions_hash()


def test_transaction_list_hash_commits_to_order_and_contents(make_transfer):
    first, second = make_transfer(), make_transfer(nonce=1)
    assert transaction_hash([first, second]) != transaction_hash([second, first])
    assert transaction_hash([first]) != transaction_hash([make_transfer(amount=11)])


def test_proof_of_work_checks_fixed_network_difficulty():
    header = genesis_block("test", 1).header.model_copy(update={"height": 1})
    mined = mine_header(header, max_attempts=10_000)
    assert mined is not None
    assert valid_proof(mined, 1)
    assert not valid_proof(mined, 2)
    assert mine_header(header, max_attempts=0) is None
