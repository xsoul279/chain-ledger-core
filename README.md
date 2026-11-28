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
