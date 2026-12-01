import asyncio

from chainledger.consensus.pow import mine_header
from chainledger.core.models import Block
from chainledger.ledger.service import LedgerService


class Miner:
    def __init__(self, ledger: LedgerService):
        self.ledger = ledger
        self._lock = asyncio.Lock()

    async def mine_next_block(self) -> Block:
        async with self._lock:
            candidate = self.ledger.candidate()
            header = candidate.header
            while True:
                self.ledger.require_tip(candidate.header.previous_hash)
                result = await asyncio.to_thread(mine_header, header, 2000)
                if result is not None:
                    self.ledger.require_tip(candidate.header.previous_hash)
                    block = candidate.model_copy(update={"header": result})
                    await asyncio.to_thread(self.ledger.accept_block, block)
                    return block
                header = header.model_copy(update={"nonce": header.nonce + 2000})
