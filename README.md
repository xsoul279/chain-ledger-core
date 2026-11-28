# ChainLedger Core

A peer-to-peer transaction ledger for simulated named accounts.

## Development

Requires Python 3.10 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Run a node

```bash
python scripts/generate_proto.py
python -m chainledger
```

The node API is available at http://localhost:8000/docs.
GET /status reports its selected chain tip. POST /transactions accepts a transfer
between named simulated accounts, and POST /mining/mine confirms pending transfers
in a proof-of-work block.

## Run five nodes

```bash
docker compose up --build -d
docker compose ps
```

Each node owns a persistent volume. APIs use ports 8001 through 8005. Stop another
local ChainLedger deployment before starting these containers because the host
ports are shared. The Compose project name is chainledger-core.

## Submit transfers and check recovery

```bash
python scripts/submit_transaction.py --node http://localhost:8002 --amount 25
python scripts/check_network.py --recovery node5
```
