import time

from chainledger.consensus.pow import valid_proof
from chainledger.core.models import Block
from chainledger.ledger.errors import InvalidChain, LedgerError
from chainledger.ledger.state import AccountState, apply_transaction


def validate_block(
    block: Block,
    previous: Block,
    accounts: dict[str, AccountState],
    confirmed: set[str],
    now: int | None = None,
) -> dict[str, AccountState]:
    header = block.header
    if header.chain_id != previous.header.chain_id:
        raise InvalidChain("Wrong chain ID")
    if (
        header.height != previous.header.height + 1
        or header.previous_hash != previous.header.block_hash
    ):
        raise InvalidChain("Invalid block height or parent hash")
    if block.allocations or header.allocation_hash is not None:
        raise InvalidChain("Only genesis may contain allocations")
    if (
        header.timestamp < previous.header.timestamp
        or header.timestamp > (now if now is not None else int(time.time())) + 120
    ):
        raise InvalidChain("Invalid block timestamp")
    if not valid_proof(header, previous.header.difficulty):
        raise InvalidChain("Invalid proof of work or difficulty")
    if not block.has_valid_transactions_hash():
        raise InvalidChain("Invalid transaction hash")
    updated = accounts
    seen = set(confirmed)
    for transaction in block.transactions:
        txid = transaction.txid
        if txid in seen:
            raise InvalidChain("Duplicate confirmed transaction")
        try:
            updated = apply_transaction(updated, transaction, header.chain_id)
        except LedgerError as error:
            raise InvalidChain(str(error)) from error
        seen.add(txid)
    return updated


def validate_chain(chain: list[Block], genesis: Block) -> tuple[dict[str, AccountState], set[str]]:
    if len(chain) > 100_000:
        raise InvalidChain("History exceeds the block limit")
    if not chain or chain[0] != genesis:
        raise InvalidChain("Genesis does not match this network")
    accounts = {address: AccountState(balance) for address, balance in genesis.allocations.items()}
    confirmed: set[str] = set()
    for previous, block in zip(chain, chain[1:], strict=False):
        accounts = validate_block(block, previous, accounts, confirmed)
        confirmed.update(tx.txid for tx in block.transactions)
    return accounts, confirmed


def select_chain(local: list[Block], candidate: list[Block]) -> list[Block]:
    if not local:
        raise InvalidChain("Local genesis is required")
    validate_chain(candidate, local[0])
    return candidate if len(candidate) > len(local) else local
