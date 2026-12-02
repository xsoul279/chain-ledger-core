# Known limitations

ChainLedger Core targets the five course requirements: peer discovery, ledger
replication, transaction/block propagation, basic consensus, and node
failure/recovery. The items below are deliberate scope cuts or known weaknesses.
Each lists the impact and what a fuller system would do.

## Security

| Limitation | Impact | Production approach |
| --- | --- | --- |
| Transfers are not signed | Any client can submit a transfer from any account, including `alice` | Each account owns a keypair (e.g. Ed25519); nodes verify a signature over the transaction before admission |
| Peers are not authenticated | Any process that knows the chain ID and genesis hash can join, announce peers, and relay data | Mutual TLS or signed node identities |
| gRPC and REST are plaintext | Traffic can be read or altered on the network | TLS on both listeners |
| Peer announcements are trusted | A malicious peer can fill the 64-slot registry with fake addresses | Verify reachability before storing; limit addresses per source |

Validation still prevents a malicious peer from corrupting the ledger itself:
every block and history is fully replayed and checked before it is accepted.

## Consensus

| Limitation | Impact | Production approach |
| --- | --- | --- |
| Fixed difficulty | Block rate depends on hardware and the mining interval, not a target | Periodic difficulty retargeting |
| Longest chain by block count | Correct only because every block has the same difficulty | Select by cumulative work once difficulty varies |
| Equal-length forks persist | Two nodes with different tips at the same height keep their own tip until either side mines another block | Same as Bitcoin; resolves naturally as mining continues |
| No finality | A confirmed transfer can be reversed by a longer competing chain (see `test_partition_double_spend_resolves_to_longer_valid_chain`) | Wait for several confirmations before treating a transfer as final |
| No mining reward | Mining has no incentive; supply is fixed at genesis | Coinbase transaction per block |
| Full-chain validation on every reorg | Cost grows with chain length (capped at 100,000 blocks) | Validate only the new branch from the common ancestor |

## Networking and recovery

| Limitation | Impact | Production approach |
| --- | --- | --- |
| node1 is the only Compose bootstrap peer | On a fresh start (empty volumes) with node1 down, nodes 2–5 cannot find each other. After first discovery, peer lists are saved and node1 is no longer needed | List two or more bootstrap peers |
| Dead peers are never removed | Offline peers stay in the registry (marked not alive) and are retried each interval; the registry caps at 64 | Evict peers after a failure threshold or age |
| Gossip sends to every known peer | Message count grows with peer count; fine for five nodes | Relay to a random subset (fan-out) |
| Single region, single host | All five containers share one Docker bridge network | Multi-host deployment, real latency and packet loss |

## Operations

- The browser dashboard polls node APIs; its peer diagram shows reported
  connections, not packet-level traffic. Live tip snapshots are not atomic
  across nodes. Transaction tracking compares inclusion blocks instead.
- Container stop/start buttons require the separate local demo console and a
  running Docker installation. They are not exposed by node containers.
- There is no metrics endpoint beyond `/status`.
- Changing genesis settings requires wiping data (`docker compose down -v`).
