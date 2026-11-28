# Contributing

Changes should support peer discovery, ledger replication, transaction/block
propagation, basic consensus, or node failure/recovery.

REST and gRPC share LedgerService validation. Preserve integer balances, contiguous
nonces, atomic persistence, fixed-difficulty block validation, and complete replay
before adopting another chain.

Run formatting, lint, tests, packaging, and Compose checks:

```bash
python -m ruff check .
python -m ruff format --check .
python -m pytest --run-network
python -m build
docker compose config --quiet
```

For network changes, also run scripts/check_network.py --recovery node5 against
the five-container deployment.
