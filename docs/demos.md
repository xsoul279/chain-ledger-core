# Core demonstrations

## Browser presentation

Before presenting, install the project with `python -m pip install -e .`, then
run `python scripts/run_dashboard.py --start-network`. Open
http://localhost:8080 and keep the terminal running. Wait for five reachable
nodes and matching genesis hashes. Mining can cause brief differences in tip
heights or hashes.

1. Show the peer diagram and each node's independently reported height and tip.
   Lines represent reported live peers, not a measurement of individual packets.
2. In Make a transfer, submit 25 units from alice to bob through node2. The nonce
   is supplied automatically. The transaction ID appears in the tracking field.
3. Wait for Confirmed on every node. Show that all five rows report the same
   inclusion height and block hash. Latest tips can keep advancing afterward.
4. Click a block or View genesis to inspect its hash, parent hash, and nonce.
5. In Recovery, choose node5 and click Stop node. Wait for it to become
   unreachable. The other four nodes remain available.
6. Send another transfer through node2. Show confirmation on the remaining four
   nodes while node5 is unavailable.
7. Click Restart node. Wait for node5 to become reachable and report the same
   inclusion block for the transfer created during its outage.

The interfaces served directly by node1 through node5 provide the same transfer
and inspection tools. Docker stop/start controls are available only in the local
console on port 8080, which remains independent of the node being stopped.
Stopping the console does not stop the containers or delete their data.

## Automated acceptance check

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
