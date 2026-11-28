import threading
import time

from chainledger.consensus.chain_selection import validate_block, validate_chain
from chainledger.core.models import Block, BlockHeader, Transaction, transaction_hash
from chainledger.ledger.errors import Conflict, InvalidTransaction, MissingParent
from chainledger.ledger.mempool import Mempool
from chainledger.ledger.state import AccountState
from chainledger.storage.sqlite import SQLiteBlockStore


class LedgerService:
    def __init__(self, store: SQLiteBlockStore, genesis: Block, mempool_limit: int = 5000):
        self.store = store
        self.genesis = genesis.model_copy(deep=True)
        self._lock = threading.RLock()
        self.store.initialize(self.genesis)
        self._chain = self.store.read_blocks(0, 100_000)
        self._accounts, self._confirmed = validate_chain(self._chain, self.genesis)
        self._pool = Mempool.rebuild(
            self.store.read_pending(),
            self._accounts,
            genesis.header.chain_id,
            self._confirmed,
            mempool_limit,
        )
        self.store.save_pending(self._pool.snapshot())

    def blocks(self, offset: int = 0, limit: int = 100) -> list[Block]:
        with self._lock:
            return [block.model_copy(deep=True) for block in self._chain[offset : offset + limit]]

    def chain(self) -> list[Block]:
        with self._lock:
            return [block.model_copy(deep=True) for block in self._chain]

    @property
    def tip(self) -> Block:
        with self._lock:
            return self._chain[-1].model_copy(deep=True)

    def pending(self, limit: int | None = None) -> list[Transaction]:
        with self._lock:
            return self._pool.snapshot(limit)

    def account(self, address: str) -> dict:
        with self._lock:
            confirmed = self._accounts.get(address, AccountState())
            pending = self._pool.pending_state(address, self._accounts)
            return {
                "account": address,
                "balance": confirmed.balance,
                "available_balance": pending.balance,
                "next_nonce": confirmed.next_nonce,
                "pending_nonce": pending.next_nonce,
            }

    def submit(self, transaction: Transaction) -> bool:
        transaction = transaction.model_copy(deep=True)
        if transaction.chain_id != self.genesis.header.chain_id:
            raise InvalidTransaction("Wrong chain ID")
        with self._lock:
            if transaction.txid in self._confirmed or self._pool.contains(transaction.txid):
                return False
            pool = self._pool.copy()
            if not pool.admit(transaction, self._accounts, self.genesis.header.chain_id):
                return False
            self.store.save_pending(pool.snapshot())
            self._pool = pool
            return True

    def candidate(self) -> Block:
        with self._lock:
            previous = self._chain[-1].header
            transactions = self._pool.snapshot(1000)
            return Block(
                header=BlockHeader(
                    chain_id=previous.chain_id,
                    height=previous.height + 1,
                    previous_hash=previous.block_hash,
                    transactions_hash=transaction_hash(transactions),
                    timestamp=max(int(time.time()), previous.timestamp),
                    difficulty=previous.difficulty,
                    nonce=0,
                ),
                transactions=transactions,
            )

    def accept_block(self, block: Block) -> bool:
        block = block.model_copy(deep=True)
        with self._lock:
            if len(self._chain) >= 100_000:
                raise Conflict("Chain reached the block limit")
            if any(item.header.block_hash == block.header.block_hash for item in self._chain):
                return False
            if block.header.previous_hash != self._chain[-1].header.block_hash:
                raise MissingParent("Block does not extend the current tip")
            accounts = validate_block(block, self._chain[-1], self._accounts, self._confirmed)
            confirmed = self._confirmed | {tx.txid for tx in block.transactions}
            pool = Mempool.rebuild(
                self._pool.snapshot(),
                accounts,
                self.genesis.header.chain_id,
                confirmed,
                self._pool.limit,
            )
            chain = [*self._chain, block]
            self.store.replace(chain, pool.snapshot())
            self._chain, self._accounts, self._confirmed, self._pool = (
                chain,
                accounts,
                confirmed,
                pool,
            )
            return True

    def adopt(self, candidate: list[Block]) -> bool:
        candidate = [block.model_copy(deep=True) for block in candidate]
        accounts, confirmed = validate_chain(candidate, self.genesis)
        with self._lock:
            if len(candidate) <= len(self._chain):
                return False
            orphaned = [tx for block in self._chain[1:] for tx in block.transactions]
            pool = Mempool.rebuild(
                [*self._pool.snapshot(), *orphaned],
                accounts,
                self.genesis.header.chain_id,
                confirmed,
                self._pool.limit,
            )
            self.store.replace(candidate, pool.snapshot())
            self._chain, self._accounts, self._confirmed, self._pool = (
                candidate,
                accounts,
                confirmed,
                pool,
            )
            return True

    def transaction(self, txid: str) -> dict | None:
        with self._lock:
            for block in self._chain:
                for tx in block.transactions:
                    if tx.txid == txid:
                        return {
                            "txid": txid,
                            "status": "confirmed",
                            "height": block.header.height,
                            "block_hash": block.header.block_hash,
                            "transaction": tx.model_dump(),
                        }
            for tx in self._pool.snapshot():
                if tx.txid == txid:
                    return {"txid": txid, "status": "pending", "transaction": tx.model_dump()}
            return None

    def require_tip(self, expected_hash: str) -> None:
        if self.tip.header.block_hash != expected_hash:
            raise Conflict("Chain tip changed; mine a new candidate")
