from chainledger.core.models import Transaction
from chainledger.ledger.errors import Conflict, LedgerError
from chainledger.ledger.state import AccountState, apply_transaction


class Mempool:
    def __init__(self, limit: int = 5000):
        self.limit = limit
        self._transactions: dict[str, Transaction] = {}

    def contains(self, txid: str) -> bool:
        return txid in self._transactions

    def copy(self) -> "Mempool":
        pool = Mempool(self.limit)
        pool._transactions = dict(self._transactions)
        return pool

    def pending_state(self, address: str, accounts: dict[str, AccountState]) -> AccountState:
        state = accounts.get(address, AccountState())
        pending = [tx for tx in self._transactions.values() if tx.sender == address]
        reserved = sum(tx.amount for tx in pending if tx.recipient != address)
        return AccountState(state.balance - reserved, state.next_nonce + len(pending))

    def admit(
        self, transaction: Transaction, accounts: dict[str, AccountState], chain_id: str
    ) -> bool:
        if transaction.txid in self._transactions:
            return False
        if len(self._transactions) >= self.limit:
            raise Conflict("Mempool is full")
        available = dict(accounts)
        available[transaction.sender] = self.pending_state(transaction.sender, accounts)
        apply_transaction(available, transaction, chain_id)
        self._transactions[transaction.txid] = transaction.model_copy(deep=True)
        return True

    def snapshot(self, limit: int | None = None) -> list[Transaction]:
        transactions = list(self._transactions.values())
        return [tx.model_copy(deep=True) for tx in transactions[:limit]]

    @classmethod
    def rebuild(
        cls,
        transactions: list[Transaction],
        accounts: dict[str, AccountState],
        chain_id: str,
        confirmed: set[str],
        limit: int,
    ) -> "Mempool":
        pool = cls(limit)
        for tx in sorted(transactions, key=lambda tx: (tx.sender, tx.nonce)):
            if tx.txid in confirmed:
                continue
            try:
                pool.admit(tx, accounts, chain_id)
            except LedgerError:
                continue
        return pool
