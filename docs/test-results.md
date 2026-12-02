# Test results

Recorded results for the final submission.

## Browser dashboard validation — 2026-12-01

The dashboard update was tested with Python 3.12 on Linux:

- `python -m pytest --run-network -q`: 72 passed, including eight dashboard tests.
- Python lint and formatting checks passed. JavaScript syntax validation passed.
- Source and wheel builds included all three browser assets.
- A Chromium browser check exercised five separate node processes over real
  HTTP and gRPC: transfer submission, matching inclusion hashes, one node
  stopping, another transfer confirming on four nodes, restart catch-up, manual
  mining, synchronization, genesis inspection, and a mobile viewport.
- The browser recorded no JavaScript errors and no horizontal page overflow at
  a 390-pixel viewport width.

The browser recovery check used a native-process control adapter. Docker was not
available in this environment; Docker command dispatch was tested separately
with a subprocess stub. A fresh five-container dashboard check remains a local
pre-presentation check.

The results below describe the original core baseline.

## Environment

| Item | Value |
| --- | --- |
| Code tested | Original core baseline at commit `2923886` |
| Date | 2026-11-30 |
| Local run | Linux, Python 3.13, five nodes as separate processes (no Docker) |
| CI run | GitHub Actions, Ubuntu, Python 3.10 and 3.12; containers use Python 3.12 |
| Difficulty | 3 leading zero hex digits |
| Mining interval | 2 seconds (±20% jitter) |

## Automated test suite

```bash
python -m pytest --run-network -v
```

Result (local run, 2026-11-30): **64 passed, 0 failed.**

| Suite | Tests | What it proves |
| --- | ---: | --- |
| tests/unit/test_models.py | 18 | Strict input validation, transaction IDs, genesis, proof of work |
| tests/unit/test_ledger.py | 17 | Concurrent admission, mining, persistence, reorgs restore orphaned transfers |
| tests/integration/test_api.py | 5 | REST admission, balances, mining, restart |
| tests/unit/test_hashing.py | 3 | Canonical JSON and SHA-256 |
| tests/unit/test_mempool.py | 3 | Pending fund reservations, duplicates, pool rebuild |
| tests/unit/test_chain_selection.py | 3 | Proof validation, chain replay, fork selection |
| tests/integration/test_network.py | 3 | Five-node gossip and confirmation; partition double spend resolves to the longer chain; restart catch-up with bootstrap down |
| tests/unit/test_gossip.py | 2 | Relay excludes the sender; duplicates suppressed |
| tests/unit/test_network_check.py | 2 | Acceptance script restarts a stopped node on failure; rejects divergent tips |
| tests/integration/test_grpc.py | 2 | Peer protocol validation over real TCP |
| tests/integration/test_storage.py | 2 | Corrupt history and wrong network are rejected at startup |
| tests/integration/test_sync.py | 2 | Missing-block fetch; invalid history rejected |
| tests/unit/test_state.py | 1 | Balance and nonce transitions |
| tests/integration/test_live_network.py | 1 | Five real TCP gRPC peers replicate and recover a restarted fork |

Lint and formatting: `ruff check .` and `ruff format --check .` pass.

## Five-node acceptance check

### Local processes (no Docker), 2026-11-30

Five nodes started as separate processes on one machine (REST 8001–8005, gRPC
50051–50055, node1 as bootstrap), mining enabled.

```text
$ python scripts/check_network.py
PASS peer discovery: 5 nodes
PASS transaction propagation
PASS block propagation and ledger replication: block 15 00055eeb75955ff7e72c96e52a736804907982d7ea4ab6c94805fac45a635f17
PASS basic consensus: all nodes selected the same transaction block
```

Failure/recovery was checked by hand: node5's process was stopped, a transfer was
submitted to node1 and confirmed on all four remaining nodes, and after restart
node5 reported the same transfer as confirmed.

### Docker Compose (GitHub Actions)

The CI workflow's `five-nodes` job builds the five containers and runs the same
acceptance check with node5 failure and recovery:

```bash
docker compose up --build -d
python scripts/check_network.py --recovery node5
```

This job passes on the documentation pull request (#19). The full output is in
the job log under **Actions → CI → five-nodes**.

## Network partition

A network split with a double spend is covered by
`test_partition_double_spend_resolves_to_longer_valid_chain`
(tests/integration/test_network.py, passing above). Nodes 1–2 and 3–5 are cut
off from each other, each side confirms a different transfer that spends the
same alice nonce, the 3-node side mines two blocks to the other side's one, and after the split
heals all five nodes converge on that chain. The other transfer is dropped on
every node.
