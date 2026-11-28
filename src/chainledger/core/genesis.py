from chainledger.core.hashing import canonical_json, sha256_hex
from chainledger.core.models import Block, BlockHeader, transaction_hash


def genesis_block(
    chain_id: str, difficulty: int, allocations: dict[str, int] | None = None
) -> Block:
    allocations = dict(allocations or {})
    block = Block(
        header=BlockHeader(
            chain_id=chain_id,
            height=0,
            previous_hash="0" * 64,
            transactions_hash=transaction_hash([]),
            timestamp=0,
            difficulty=difficulty,
            nonce=0,
            allocation_hash=sha256_hex(canonical_json(allocations)) if allocations else None,
        ),
        allocations=allocations,
    )
    if sum(block.allocations.values()) > 2**63 - 1:
        raise ValueError("Initial supply exceeds the maximum integer supply")
    return block
