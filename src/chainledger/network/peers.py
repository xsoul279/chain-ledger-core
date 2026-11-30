import json
import re
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class Peer:
    address: str
    alive: bool = False
    failures: int = 0
    last_seen: float | None = None
    node_id: str = ""
    height: int = 0
    tip_hash: str = ""


class PeerRegistry:
    def __init__(
        self,
        addresses: list[str],
        own_address: str = "",
        limit: int = 64,
        path: Path | None = None,
    ):
        self.own_address = own_address
        self.limit = limit
        self.path = path
        self._lock = threading.RLock()
        self._peers: dict[str, Peer] = {}
        saved = []
        if path is not None and path.exists():
            try:
                saved = json.loads(path.read_text())
                if not isinstance(saved, list):
                    saved = []
            except (ValueError, OSError):
                saved = []
        for address in [*addresses, *saved[:limit]]:
            self.add(address)

    def add(self, address: str) -> bool:
        if not isinstance(address, str) or len(address) > 255 or address == self.own_address:
            return False
        match = re.fullmatch(
            r"([a-zA-Z0-9][a-zA-Z0-9_.-]*|\[[0-9a-fA-F:]+\]):([0-9]{1,5})", address
        )
        if match is None or not 1 <= int(match.group(2)) <= 65535:
            return False
        with self._lock:
            if address in self._peers or len(self._peers) >= self.limit:
                return False
            self._peers[address] = Peer(address=address)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix(".tmp")
                temporary.write_text(json.dumps(list(self._peers)))
                temporary.replace(self.path)
            return True

    def configured(self) -> list[Peer]:
        with self._lock:
            return [Peer(**asdict(peer)) for peer in self._peers.values()]

    def details(self) -> list[dict]:
        return [asdict(peer) for peer in self.configured()]

    def succeeded(self, address: str, response) -> None:
        with self._lock:
            peer = self._peers.get(address)
            if peer is not None:
                peer.alive, peer.failures, peer.last_seen = True, 0, time.time()
                peer.node_id, peer.height, peer.tip_hash = (
                    response.node_id,
                    response.height,
                    response.tip_hash,
                )

    def failed(self, address: str) -> None:
        with self._lock:
            peer = self._peers.get(address)
            if peer is not None:
                peer.failures += 1
                if peer.failures >= 3:
                    peer.alive = False
