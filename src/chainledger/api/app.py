import asyncio
import random
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from chainledger.api.dashboard import attach_dashboard
from chainledger.config import Settings
from chainledger.consensus.miner import Miner
from chainledger.core.genesis import genesis_block
from chainledger.core.models import AccountName, Hash, Transaction
from chainledger.ledger.errors import Conflict, LedgerError
from chainledger.ledger.service import LedgerService
from chainledger.network.grpc_server import build_server
from chainledger.network.node import NodeNetwork
from chainledger.network.peers import PeerRegistry
from chainledger.storage.sqlite import SQLiteBlockStore


def block_response(block):
    return {
        **block.model_dump(),
        "hash": block.header.block_hash,
        "transactions": [{**tx.model_dump(), "txid": tx.txid} for tx in block.transactions],
    }


def create_app(settings: Settings | None = None, *, start_grpc: bool = True) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.peers = PeerRegistry(
            settings.bootstrap_peers,
            settings.advertised_address,
            settings.peer_limit,
            settings.data_dir / "peers.json",
        )
        genesis = genesis_block(
            settings.chain_id, settings.difficulty, settings.genesis_allocations
        )
        app.state.ledger = LedgerService(
            SQLiteBlockStore(settings.data_dir / "core-ledger.sqlite3"),
            genesis,
            settings.mempool_limit,
        )
        app.state.miner = Miner(app.state.ledger)
        app.state.network = (
            NodeNetwork(settings, app.state.ledger, app.state.peers) if start_grpc else None
        )
        server = (
            build_server(settings, app.state.ledger, app.state.peers, app.state.network)
            if start_grpc
            else None
        )

        async def automatic_mining():
            while True:
                await asyncio.sleep(settings.mining_interval * random.uniform(0.8, 1.2))
                try:
                    block = await app.state.miner.mine_next_block()
                    if app.state.network:
                        app.state.network.gossip.enqueue("block", block)
                except Conflict:
                    continue

        mining_task = None
        try:
            if server:
                await server.start()
                await app.state.network.start()
            if settings.mining_enabled:
                mining_task = asyncio.create_task(automatic_mining())
            yield
        finally:
            if mining_task:
                mining_task.cancel()
                await asyncio.gather(mining_task, return_exceptions=True)
            if app.state.network:
                await app.state.network.close()
            if server:
                await server.stop(grace=2)

    app = FastAPI(title="ChainLedger Node API", version="0.3.0", lifespan=lifespan)

    @app.exception_handler(LedgerError)
    async def ledger_error_handler(request: Request, error: LedgerError):
        return JSONResponse(
            status_code=409 if isinstance(error, Conflict) else 400,
            content={"detail": str(error)},
        )

    @app.get("/info")
    def index():
        return {"name": "ChainLedger", "node_id": settings.node_id, "api_docs": "/docs"}

    @app.get("/health")
    def health():
        return {"status": "ok", "node_id": settings.node_id}

    @app.get("/status")
    def status():
        ledger = app.state.ledger
        tip = ledger.tip.header
        return {
            "node_id": settings.node_id,
            "chain_id": settings.chain_id,
            "height": tip.height,
            "tip_hash": tip.block_hash,
            "genesis_hash": ledger.genesis.header.block_hash,
            "difficulty": settings.difficulty,
            "pending_transactions": len(ledger.pending()),
            "total_supply": sum(ledger.genesis.allocations.values()),
            "mining_enabled": settings.mining_enabled,
            "active_peers": sum(peer.alive for peer in app.state.peers.configured()),
        }

    @app.get("/blocks")
    def blocks(
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=100)] = 100,
    ):
        return [block_response(block) for block in app.state.ledger.blocks(offset, limit)]

    @app.get("/blocks/{height}")
    def block(height: int):
        if height < 0:
            raise HTTPException(400, "Height must be non-negative")
        matches = app.state.ledger.blocks(height, 1)
        if not matches:
            raise HTTPException(404, "Block not found")
        return block_response(matches[0])

    @app.get("/peers")
    def peers():
        return {
            "configured": [peer.address for peer in app.state.peers.configured()],
            "peers": app.state.peers.details(),
        }

    @app.post("/transactions", status_code=202)
    async def submit_transaction(transaction: Transaction):
        accepted = (
            await app.state.network.receive_transaction(transaction)
            if app.state.network
            else await asyncio.to_thread(app.state.ledger.submit, transaction)
        )
        result = app.state.ledger.transaction(transaction.txid)
        return {
            "txid": transaction.txid,
            "accepted": accepted,
            "status": result["status"] if result else "unconfirmed",
        }

    @app.get("/transactions/{txid}")
    def transaction(txid: Hash):
        result = app.state.ledger.transaction(txid)
        if result is None:
            raise HTTPException(404, "Transaction not found")
        return result

    @app.get("/accounts/{account}")
    def account_state(account: AccountName):
        return app.state.ledger.account(account)

    @app.get("/mempool")
    def mempool():
        return [{"txid": tx.txid, **tx.model_dump()} for tx in app.state.ledger.pending()]

    @app.post("/mining/mine")
    async def mine():
        block = await app.state.miner.mine_next_block()
        if app.state.network:
            app.state.network.gossip.enqueue("block", block)
        return {"hash": block.header.block_hash, "block": block.model_dump()}

    @app.post("/sync")
    async def sync():
        if not app.state.network:
            raise HTTPException(503, "Peer networking is disabled")
        await app.state.network.synchronize()
        return {"height": app.state.ledger.tip.header.height}

    attach_dashboard(
        app,
        settings.dashboard_nodes or {settings.node_id: f"http://127.0.0.1:{settings.api_port}"},
        node_id=settings.node_id,
    )
    return app
