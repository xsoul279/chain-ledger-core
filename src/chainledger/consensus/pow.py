from chainledger.core.models import BlockHeader


def valid_proof(header: BlockHeader, expected_difficulty: int) -> bool:
    return header.difficulty == expected_difficulty and header.block_hash.startswith(
        "0" * expected_difficulty
    )


def mine_header(header: BlockHeader, max_attempts: int = 1_000_000) -> BlockHeader | None:
    for nonce in range(header.nonce, header.nonce + max_attempts):
        candidate = header.model_copy(update={"nonce": nonce})
        if valid_proof(candidate, header.difficulty):
            return candidate
    return None
