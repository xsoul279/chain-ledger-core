# Architecture

Each node owns a REST API, gRPC listener, full chain, derived account state,
bounded mempool, proof-of-work miner, and SQLite database.

| Component | Responsibility |
| --- | --- |
| LedgerService | Serialize admission, block commits, and chain replacement |
| Mempool | Reserve confirmed funds and require contiguous sender nonces |
| Miner | Search nonce batches outside the event loop and abandon stale work |
| PeerService | Route peer traffic through the same validation as REST |
| NodeNetwork | Discover neighbors, check liveness, and initiate synchronization |
| Gossip | Relay accepted transactions and blocks with bounded duplicate suppression |
| Synchronizer | Find a common ancestor and fetch the remaining valid history |
| SQLiteBlockStore | Persist chain and pending transfers atomically |

## Replication and propagation

The client submits a named-account transfer to any node. The receiver checks chain
identity, amount, nonce, and available funds, persists the pending transfer, and
relays it to peers. A miner includes pending transfers in a block and announces the
result. Every receiver verifies the block and applies its transfers in order.

Block headers commit to their parent and the SHA-256 hash of the complete ordered
transaction list. Genesis commits to the shared initial allocation.

## Consensus

Each block must satisfy the configured fixed difficulty. A strictly longer valid
chain replaces the current chain; equal-length forks retain the selected local
tip. Replacement validates the complete candidate and reconstructs account state.
Confirmed or conflicting pending transfers are removed, and still-valid orphaned
transfers can return to the mempool.

## Failure and recovery

Initial peer addresses are bootstrap hints. Peer-list exchange discovers additional
neighbors, so the bootstrap node is not required after discovery. Learned addresses
are persisted and retried. Three failed calls mark a peer offline.

A restarting node validates its local SQLite history, compares tips, finds a common
ancestor, and requests missing blocks in bounded batches. It adopts a candidate only
after full validation. Invalid local history stops startup rather than being used.

Block commits and pending-pool replacement use one SQLite transaction. In-memory
state changes only after the database commit succeeds. This keeps restart state
consistent after a process crash.

REST and gRPC share a serialized ledger boundary. CPU-bound mining runs in worker
batches; changed tips cancel stale candidates. Each RPC has a deadline, and peer
counts, queues, message sizes, and downloaded history are bounded.
