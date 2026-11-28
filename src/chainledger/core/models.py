from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from chainledger.core.hashing import canonical_json, sha256_hex

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
AccountName = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")]
Balance = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]


class WireModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class Transaction(WireModel):
    chain_id: str = Field(min_length=1, max_length=100)
    sender: AccountName
    recipient: AccountName
    amount: int = Field(gt=0, le=2**63 - 1)
    nonce: int = Field(ge=0, le=2**63 - 1)

    @property
    def txid(self) -> str:
        return sha256_hex(canonical_json(self.model_dump()))


def transaction_hash(transactions: list[Transaction]) -> str:
    return sha256_hex(canonical_json([transaction.model_dump() for transaction in transactions]))


class BlockHeader(WireModel):
    chain_id: str = Field(min_length=1, max_length=100)
    height: int = Field(ge=0)
    previous_hash: Hash
    transactions_hash: Hash
    timestamp: int = Field(ge=0)
    difficulty: int = Field(ge=1, le=8)
    nonce: int = Field(ge=0)
    allocation_hash: Hash | None = None

    @property
    def block_hash(self) -> str:
        return sha256_hex(canonical_json(self.model_dump(exclude_none=True)))


class Block(WireModel):
    header: BlockHeader
    transactions: list[Transaction] = Field(default_factory=list, max_length=1000)
    allocations: dict[AccountName, Balance] = Field(default_factory=dict)

    def has_valid_transactions_hash(self) -> bool:
        return self.header.transactions_hash == transaction_hash(self.transactions)
