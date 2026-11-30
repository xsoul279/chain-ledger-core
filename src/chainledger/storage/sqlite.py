import sqlite3
from pathlib import Path

from chainledger.core.models import Block, Transaction
from chainledger.ledger.errors import InvalidChain


class SQLiteBlockStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with sqlite3.connect(self.path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                "CREATE TABLE IF NOT EXISTS blocks "
                "(height INTEGER PRIMARY KEY, hash TEXT NOT NULL UNIQUE, body TEXT NOT NULL)"
            )
            connection.execute(
                "CREATE TABLE IF NOT EXISTS pending "
                "(position INTEGER PRIMARY KEY, txid TEXT NOT NULL UNIQUE, body TEXT NOT NULL)"
            )

    def initialize(self, genesis: Block) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR IGNORE INTO blocks(height, hash, body) VALUES (?, ?, ?)",
                (0, genesis.header.block_hash, genesis.model_dump_json()),
            )
        blocks = self.read_blocks(0, 100_001)
        if len(blocks) > 100_000:
            raise InvalidChain("Stored history exceeds the block limit")
        if not blocks or blocks[0] != genesis:
            raise InvalidChain("Stored genesis was altered or belongs to another network")

    def read_blocks(self, offset: int = 0, limit: int = 100) -> list[Block]:
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute(
                "SELECT height, hash, body FROM blocks ORDER BY height LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
        blocks = []
        for height, stored_hash, body in rows:
            block = Block.model_validate_json(body)
            if block.header.height != height or block.header.block_hash != stored_hash:
                raise InvalidChain("Stored block was altered")
            blocks.append(block)
        return blocks

    def read_pending(self) -> list[Transaction]:
        with sqlite3.connect(self.path) as connection:
            rows = connection.execute("SELECT body FROM pending ORDER BY position").fetchall()
        return [Transaction.model_validate_json(row[0]) for row in rows]

    def save_pending(self, pending: list[Transaction]) -> None:
        with sqlite3.connect(self.path) as connection:
            self._write_pending(connection, pending)

    @staticmethod
    def _write_pending(connection: sqlite3.Connection, pending: list[Transaction]) -> None:
        connection.execute("DELETE FROM pending")
        connection.executemany(
            "INSERT INTO pending(position, txid, body) VALUES (?, ?, ?)",
            [(i, tx.txid, tx.model_dump_json()) for i, tx in enumerate(pending)],
        )

    def replace(self, chain: list[Block], pending: list[Transaction]) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute("DELETE FROM blocks")
            connection.executemany(
                "INSERT INTO blocks(height, hash, body) VALUES (?, ?, ?)",
                [
                    (block.header.height, block.header.block_hash, block.model_dump_json())
                    for block in chain
                ],
            )
            self._write_pending(connection, pending)
