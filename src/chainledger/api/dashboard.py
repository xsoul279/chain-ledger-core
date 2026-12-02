import asyncio
import json
import subprocess
import time
from pathlib import Path
from typing import Annotated, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request as URLRequest
from urllib.request import urlopen

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from chainledger.core.models import AccountName, Hash

WEB_ROOT = Path(__file__).resolve().parents[1] / "web"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sender: AccountName
    recipient: AccountName
    amount: Annotated[int, Field(strict=True, gt=0, le=9_007_199_254_740_991)]


class PowerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: Literal["start", "stop"]


class DashboardGateway:
    def __init__(self, targets: dict[str, str], timeout: float = 2):
        self.targets = targets
        self.timeout = timeout

    async def request(self, node_id: str, path: str, payload: dict | None = None):
        if node_id not in self.targets:
            raise HTTPException(404, "Unknown node")
        return await asyncio.to_thread(self._request, node_id, path, payload)

    def _request(self, node_id: str, path: str, payload: dict | None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = URLRequest(
            self.targets[node_id].rstrip("/") + path,
            data=body,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise HTTPException(502, "Node response is too large")
            return json.loads(raw)
        except HTTPError as error:
            try:
                detail = json.loads(error.read(8192)).get("detail", "Node rejected the request")
            except (ValueError, AttributeError):
                detail = "Node rejected the request"
            raise HTTPException(error.code, detail) from error
        except (URLError, TimeoutError, OSError) as error:
            raise HTTPException(503, f"{node_id} is unreachable") from error
        except ValueError as error:
            raise HTTPException(502, "Node returned an invalid response") from error


class ComposeControls:
    def __init__(self, project_dir: Path, services: set[str]):
        self.project_dir = project_dir.resolve()
        self.services = services
        self.lock = asyncio.Lock()

    async def change(self, node_id: str, state: str):
        if node_id not in self.services or state not in {"start", "stop"}:
            raise HTTPException(400, "Unsupported node action")
        async with self.lock:
            return await asyncio.to_thread(self._change, node_id, state)

    def _change(self, node_id: str, state: str):
        try:
            result = subprocess.run(
                ["docker", "compose", state, node_id],
                cwd=self.project_dir,
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
        except FileNotFoundError as error:
            raise HTTPException(503, "Docker is not installed or is not on PATH") from error
        except subprocess.TimeoutExpired as error:
            raise HTTPException(504, "Docker did not finish. Refresh the node status.") from error
        if result.returncode:
            raise HTTPException(503, "Docker could not change the node. Check Docker Desktop.")
        return {"node_id": node_id, "requested_state": state}


def attach_dashboard(
    app: FastAPI,
    targets: dict[str, str],
    *,
    node_id: str | None = None,
    controls: ComposeControls | None = None,
    gateway: DashboardGateway | None = None,
):
    gateway = gateway or DashboardGateway(targets)
    router = APIRouter(prefix="/dashboard", include_in_schema=False)
    app.mount("/static", StaticFiles(directory=WEB_ROOT), name="dashboard-static")

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(WEB_ROOT / "index.html", headers={"Cache-Control": "no-cache"})

    @router.get("/config")
    def config():
        return {
            "nodes": list(targets),
            "selected_node": node_id if node_id in targets else next(iter(targets)),
            "controls": controls is not None,
            "poll_interval": 3000,
        }

    @router.get("/nodes")
    async def nodes():
        async def inspect(name):
            try:
                status = await gateway.request(name, "/status")
            except HTTPException as error:
                return {"id": name, "reachable": False, "error": error.detail}
            try:
                peers = (await gateway.request(name, "/peers"))["peers"]
            except HTTPException:
                peers = []
            return {"id": name, "reachable": True, "status": status, "peers": peers}

        return {
            "nodes": await asyncio.gather(*(inspect(name) for name in targets)),
            "observed_at": time.time(),
        }

    @router.get("/nodes/{name}/accounts/{account}")
    async def account(name: str, account: AccountName):
        return await gateway.request(name, f"/accounts/{account}")

    @router.get("/nodes/{name}/blocks")
    async def blocks(name: str, limit: Annotated[int, Query(ge=1, le=20)] = 8):
        status = await gateway.request(name, "/status")
        offset = max(0, status["height"] - limit + 1)
        return await gateway.request(name, f"/blocks?offset={offset}&limit={limit}")

    @router.get("/nodes/{name}/blocks/{height}")
    async def block(name: str, height: Annotated[int, Field(ge=0)]):
        return await gateway.request(name, f"/blocks/{height}")

    @router.get("/nodes/{name}/mempool")
    async def mempool(name: str):
        return await gateway.request(name, "/mempool")

    @router.get("/nodes/{name}/transactions/{txid}")
    async def transaction(name: str, txid: Hash):
        return await gateway.request(name, f"/transactions/{txid}")

    async def require_dashboard_request(request: Request):
        origin = request.headers.get("origin")
        if request.headers.get("x-chainledger-dashboard") != "1" or (
            origin is not None and origin != str(request.base_url).rstrip("/")
        ):
            raise HTTPException(403, "Use the dashboard on this server to perform this action")

    @router.post("/nodes/{name}/transactions", status_code=202)
    async def transfer(name: str, transfer: TransferRequest, request: Request):
        await require_dashboard_request(request)
        status, account = await asyncio.gather(
            gateway.request(name, "/status"),
            gateway.request(name, f"/accounts/{transfer.sender}"),
        )
        payload = {
            "chain_id": status["chain_id"],
            **transfer.model_dump(),
            "nonce": account["pending_nonce"],
        }
        result = await gateway.request(name, "/transactions", payload)
        return {**result, "transaction": payload}

    @router.post("/nodes/{name}/mine")
    async def mine(name: str, request: Request):
        await require_dashboard_request(request)
        return await gateway.request(name, "/mining/mine", {})

    @router.post("/nodes/{name}/sync")
    async def sync(name: str, request: Request):
        await require_dashboard_request(request)
        return await gateway.request(name, "/sync", {})

    @router.post("/nodes/{name}/power")
    async def power(name: str, power: PowerRequest, request: Request):
        await require_dashboard_request(request)
        if controls is None:
            raise HTTPException(403, "Node power controls are available in the local demo console")
        return await controls.change(name, power.state)

    app.include_router(router)


def create_demo_app(project_dir: Path, *, controls_enabled: bool = True) -> FastAPI:
    targets = {f"node{i}": f"http://127.0.0.1:{8000 + i}" for i in range(1, 6)}
    app = FastAPI(title="ChainLedger Demo Console")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "[::1]"])
    controls = ComposeControls(project_dir, set(targets)) if controls_enabled else None
    attach_dashboard(app, targets, controls=controls)
    return app
