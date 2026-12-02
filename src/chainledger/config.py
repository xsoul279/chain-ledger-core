from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from chainledger.core.models import AccountName, Balance


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CHAINLEDGER_", env_file=".env", extra="ignore")

    node_id: str = "node1"
    chain_id: str = "chainledger-dev-v1"
    api_host: str = "0.0.0.0"
    api_port: int = Field(default=8000, ge=1, le=65535)
    grpc_bind: str = "0.0.0.0:50051"
    advertised_address: str = "localhost:50051"
    bootstrap_peers: list[str] = Field(default_factory=list)
    dashboard_nodes: dict[str, str] = Field(default_factory=dict)
    data_dir: Path = Path("data/node1")
    difficulty: int = Field(default=3, ge=1, le=8)
    genesis_allocations: dict[AccountName, Balance] = Field(
        default_factory=lambda: {"alice": 1_000_000, "bob": 1_000_000}
    )
    mempool_limit: int = Field(default=5000, ge=1, le=100_000)
    peer_limit: int = Field(default=64, ge=1, le=256)
    peer_interval: float = Field(default=2.0, ge=0.1, le=300)
    rpc_timeout: float = Field(default=2.0, ge=0.1, le=30)
    mining_enabled: bool = False
    mining_interval: float = Field(default=2.0, ge=0.1, le=300)
