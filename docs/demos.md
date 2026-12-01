# Core demonstrations

Start five nodes:

```bash
docker compose up --build -d
python scripts/check_network.py --recovery node5
```

The acceptance check performs the five required demonstrations.

| Requirement | Check |
| --- | --- |
| Peer discovery | Five distinct node IDs share genesis and each reports four live peers |
| Transaction propagation | A transfer submitted to one node becomes visible on every node |
| Block propagation and replication | Every node returns the same inclusion block hash and account state |
| Basic consensus | Every node selects the same block containing the transfer |
| Node failure/recovery | Four nodes confirm another transfer while node5 is stopped; node5 catches up after restart |

The recovery check always restarts the stopped service when an intermediate check
fails. It uses existing volumes and does not erase the ledger.

To demonstrate bootstrap failure instead:

```bash
python scripts/check_network.py --recovery node1
```

For manual inspection:

```bash
python scripts/submit_transaction.py --node http://localhost:8002 --amount 25
curl http://localhost:8001/status
curl http://localhost:8003/accounts/bob
curl http://localhost:8004/peers
```

Use the returned transaction ID with GET /transactions/{txid} on different nodes.
Compare block hashes at the same confirmed height; continuously mining nodes may
temporarily report different tip heights while propagation is in progress.

The automated tests also exercise equal-length forks, longer valid chain adoption,
invalid longer-chain rejection, pending transfers after restart, and continued
operation when the bootstrap node is unavailable.
