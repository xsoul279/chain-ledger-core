# ChainLedger Core

A peer-to-peer transaction ledger with five independent nodes.

| Requirement | Implementation |
| --- | --- |
| Peer discovery | Bootstrap hints, peer-list exchange, periodic pings |
| Ledger replication | Each node stores and validates the complete chain in SQLite |
| Transaction/block propagation | Gossip relays accepted transfers and mined blocks |
| Basic consensus | Fixed-difficulty proof of work; longer valid chains win |
| Node failure/recovery | Remaining nodes continue; restarted nodes fetch and validate missing history |

Transfers use named simulated accounts. Alice and Bob start with 1,000,000 units
each. Account nonces and available-balance checks reject conflicting or excessive
spends. Caller authentication is outside this version's scope.

## Start five nodes

Requires Docker Engine and Docker Compose v2.

```bash
docker compose up --build -d
python scripts/check_network.py --recovery node5
```

The check verifies discovery, submits a transfer, compares the replicated block and
account state, stops node5, confirms another transfer on the remaining nodes, and
restarts node5 to verify catch-up. It prints PASS for each requirement.

| Node | REST API | Host gRPC port |
| --- | --- | --- |
| node1 | http://localhost:8001 | 50051 |
| node2 | http://localhost:8002 | 50052 |
| node3 | http://localhost:8003 | 50053 |
| node4 | http://localhost:8004 | 50054 |
| node5 | http://localhost:8005 | 50055 |

```bash
python scripts/submit_transaction.py --node http://localhost:8002 --amount 25
curl http://localhost:8001/status
curl http://localhost:8003/accounts/bob
docker compose logs -f node1
docker compose down
```

Containers mine automatically. Each has its own persistent volume. Stopping a
container preserves its data; docker compose down also preserves volumes.

### Browser dashboard

Open http://localhost:8001 after starting the containers. Every node serves the
dashboard. It shows live node reachability, reported peer connections, block
heights, tip hashes, and genesis agreement. Use the transfer form to send funds;
the dashboard obtains the next pending nonce and tracks the transaction on all
five nodes. Click a block to inspect its hashes, mining nonce, and transfers.
The dashboard also provides Mine one block and Sync now buttons.

For a presentation with stop/start buttons, install the project in your Python
environment and launch the local demo console from this folder:

```bash
python -m pip install -e .
python scripts/run_dashboard.py --start-network
```

Open http://localhost:8080 and leave that terminal running. The startup command
builds and starts the five containers. During the demo, send transfers and stop
or restart nodes using the browser. The console stays available when any node is
stopped. Starting a stopped node preserves its ledger and lets normal peer
synchronization recover missing blocks.

If the containers are already running, omit --start-network. Docker Desktop must
be running for node power controls. The local console binds only to 127.0.0.1;
--no-controls disables its Docker buttons. It runs Docker Compose from this
repository and permits only start/stop actions on node1 through node5. Node
containers do not receive access to the Docker socket.

The node's JSON identity response is now at /info. The existing ledger APIs and
/docs remain available. For nodes running outside Compose, set
CHAINLEDGER_DASHBOARD_NODES to a JSON object mapping node names to REST base URLs;
without it, the dashboard shows the current node only.

### Reset to a fresh network

```bash
docker compose down -v          # stop and delete all five ledgers
docker compose up --build -d    # start again from genesis
```

Use this after changing the chain ID, difficulty, or genesis allocations, or to
rerun a demo from height 0.

## Run a single node

Requires Python 3.10 or later.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python scripts/generate_proto.py
cp -n .env.example .env
python -m chainledger
```

Open http://localhost:8000/docs for the REST API. In another terminal:

```bash
python scripts/submit_transaction.py --node http://localhost:8000 --amount 25
curl -X POST http://localhost:8000/mining/mine
curl http://localhost:8000/accounts/bob
```

A local node mines on request unless CHAINLEDGER_MINING_ENABLED=true.
Stop it or another ChainLedger deployment before starting Compose because the host ports overlap.
The Compose project name is chainledger-core and its volumes are separate.

The database is CHAINLEDGER_DATA_DIR/core-ledger.sqlite3.

## Transaction format

```json
{
  "chain_id": "chainledger-dev-v1",
  "sender": "alice",
  "recipient": "bob",
  "amount": 25,
  "nonce": 0
}
```

POST this object to /transactions. The command-line client reads the next pending
nonce automatically. Transfers remain pending until a valid block confirms them.

## Checks

```bash
python -m pytest -v
python -m pytest --run-network -v
python -m ruff check .
python -m ruff format --check .
python -m build
docker compose config --quiet
```

The default suite validates ledger rules, persistence, APIs, and five-replica
protocol behavior with serialized in-process peer calls. --run-network adds real
TCP gRPC checks, including five-node replication, fork selection, restart catch-up,
and continued operation after bootstrap failure.

GitHub Actions runs the Python checks and a separate five-container acceptance
check with node5 failure/recovery.

## Configuration

| Variable | Default |
| --- | --- |
| CHAINLEDGER_NODE_ID | node1 |
| CHAINLEDGER_CHAIN_ID | chainledger-dev-v1 |
| CHAINLEDGER_API_PORT | 8000 |
| CHAINLEDGER_GRPC_BIND | 0.0.0.0:50051 |
| CHAINLEDGER_ADVERTISED_ADDRESS | localhost:50051 |
| CHAINLEDGER_BOOTSTRAP_PEERS | [] |
| CHAINLEDGER_DATA_DIR | data/node1 |
| CHAINLEDGER_DIFFICULTY | 3 leading zero hex digits |
| CHAINLEDGER_GENESIS_ALLOCATIONS | {"alice":1000000,"bob":1000000} |
| CHAINLEDGER_MINING_ENABLED | false locally; true in Compose |
| CHAINLEDGER_MINING_INTERVAL | 2 seconds |
| CHAINLEDGER_PEER_INTERVAL | 2 seconds |

All peers must use the same chain ID, difficulty, and initial allocation.
Use a separate data directory or volume when changing genesis.

## Source

| Directory | Responsibility |
| --- | --- |
| src/chainledger/core/ | Strict transactions, block hashes, shared genesis |
| src/chainledger/ledger/ | Account state, mempool, serialized state changes |
| src/chainledger/consensus/ | PoW mining and chain validation |
| src/chainledger/network/ | gRPC, discovery, gossip, synchronization |
| src/chainledger/storage/ | Atomic SQLite persistence |
| src/chainledger/api/ | REST submission and inspection |
| src/chainledger/web/ | Browser dashboard, transfer tracking, block inspection |
| proto/ | Peer message schema |
| scripts/ | Protocol generation, transaction client, network acceptance check |
| tests/ | Core ledger and network validation |

## Documentation

| Document | Contents |
| --- | --- |
| [Architecture](docs/architecture.md) | Diagrams, components, replication, consensus, recovery |
| [Design decisions](docs/design-decisions.md) | Why each technology and algorithm was chosen; CAP trade-off |
| [Protocol](docs/protocol.md) | Transaction and block format, REST API, peer RPCs |
| [Demonstrations](docs/demos.md) | Step-by-step demos of each requirement |
| [Testing](docs/testing.md) | How to run every test and check |
| [Test results](docs/test-results.md) | Recorded test and acceptance-check output |
| [Known limitations](docs/limitations.md) | Scope cuts, weaknesses, and how a production system would differ |

## Team

| Member | Contributions |
| --- | --- |
| Soul Martin | Developer |
| Cameron Pruett | Tester |
| Jose Lopez | Documentation |

## Github Link
https://github.com/xsoul279/chain-ledger-core
