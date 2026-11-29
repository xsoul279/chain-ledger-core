from dataclasses import dataclass

from chainledger.core.models import Transaction
from chainledger.ledger.errors import Conflict, InvalidTransaction


@dataclass(frozen=True)
class AccountState:
    balance: int = 0
    next_nonce: int = 0


def apply_transaction(
    accounts: dict[str, AccountState], transaction: Transaction, chain_id: str
) -> dict[str, AccountState]:
    if transaction.chain_id != chain_id:
        raise InvalidTransaction("Wrong chain ID")
    sender = accounts.get(transaction.sender, AccountState())
    if transaction.nonce != sender.next_nonce:
        raise Conflict(f"Expected nonce {sender.next_nonce}")
    if transaction.amount > sender.balance:
        raise Conflict("Insufficient available funds")
    updated = dict(accounts)
    if transaction.sender == transaction.recipient:
        updated[transaction.sender] = AccountState(sender.balance, sender.next_nonce + 1)
    else:
        recipient = accounts.get(transaction.recipient, AccountState())
        updated[transaction.sender] = AccountState(
            sender.balance - transaction.amount, sender.next_nonce + 1
        )
        updated[transaction.recipient] = AccountState(
            recipient.balance + transaction.amount, recipient.next_nonce
        )
    return updated
