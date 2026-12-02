# Testing

```bash
python -m pip install -e ".[dev]"
python scripts/generate_proto.py
python -m pytest -v
```

| Suite | Coverage |
| --- | --- |
| tests/integration/test_dashboard.py | Dashboard assets, real transfer admission and confirmation, offline nodes, origin checks, restricted local controls |
| tests/unit/test_hashing.py | Canonical JSON and SHA-256 |
| tests/unit/test_models.py | Strict transfer input, transaction identity, genesis, proof of work |
| tests/unit/test_state.py | Confirmed balance and nonce transitions |
| tests/unit/test_mempool.py | Pending fund reservations, duplicates, pool rebuild |
| tests/unit/test_chain_selection.py | Proof validation, chain replay, fork selection |
| tests/unit/test_gossip.py | Message preservation, relay exclusion, duplicate suppression |
| tests/unit/test_ledger.py | Concurrent admission, mining, persistence, chain replacement |
| tests/integration/test_api.py | REST admission, balances, mining, restart |
| tests/integration/test_storage.py | Invalid persisted history and wrong networks |
| tests/integration/test_grpc.py | Peer protocol validation and TCP transport |
| tests/integration/test_sync.py | Missing-block fetch and invalid-history rejection |
| tests/integration/test_network.py | Five-replica propagation, consensus, failure/recovery |
| tests/integration/test_live_network.py | Five peers using real TCP gRPC connections |

Run tests that open local listeners:

```bash
python -m pytest --run-network -v
```

The default suite uses serialized in-process peer calls and isolated SQLite stores.
The TCP tests use real gRPC clients, independent listeners, persistent restart, a
competing offline history, and continued operation after bootstrap failure.

Run the container acceptance check separately:

```bash
docker compose up --build -d
python scripts/check_network.py --recovery node5
```

GitHub Actions runs both the Python transport tests and a separate five-container
acceptance job.

```bash
python -m ruff check .
python -m ruff format --check .
python -m build
docker compose config --quiet
```

Recorded results are in [test-results.md](test-results.md).
