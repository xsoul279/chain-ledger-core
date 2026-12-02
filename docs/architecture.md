# Architecture

## Browser console

Each node serves the same HTML, CSS, and JavaScript dashboard. Same-origin
dashboard routes query a fixed configured set of node REST addresses, relay
transfers, and request mining or synchronization. The browser polls every three
seconds and compares a tracked transfer's inclusion block across nodes. The
diagram shows peer connections reported by reachable nodes.

The optional local console runs independently on port 8080 and can start or stop
the five Compose services. It binds to loopback and has no role in consensus,
mining, gossip, or recovery. Closing it does not stop the peer network. Node
containers have no access to the Docker socket or power-control commands.

Each node owns a REST API, gRPC listener, full chain, derived account state,
bounded mempool, proof-of-work miner, and SQLite database.

## Network overview

```mermaid
flowchart LR
    client([Client / scripts]) -- "REST :8001-8005" --> n1
    client -.-> n3

    subgraph compose["Docker Compose network: ledger"]
        n1[node1<br/>bootstrap]
        n2[node2]
        n3[node3]
        n4[node4]
        n5[node5]
        n1 <-- gRPC --> n2
        n1 <-- gRPC --> n3
        n1 <-- gRPC --> n4
        n1 <-- gRPC --> n5
        n2 <-- gRPC --> n3
        n2 <-- gRPC --> n4
        n2 <-- gRPC --> n5
        n3 <-- gRPC --> n4
        n3 <-- gRPC --> n5
        n4 <-- gRPC --> n5
    end
```

Nodes 2–5 start with node1 as their only bootstrap peer. Peer-list exchange then
connects every node to every other node, so node1 is no longer required.

## Inside one node

```mermaid
flowchart TB
    rest[FastAPI REST API] --> ledger
    grpc[gRPC PeerService] --> network[NodeNetwork]
    network --> ledger
    miner[Miner] --> ledger
    ledger[LedgerService<br/>single lock for all state changes] --> mempool[Mempool]
    ledger --> consensus[Chain validation<br/>and selection]
    ledger --> store[(SQLite)]
    network --> gossip[Gossip]
    network --> sync[Synchronizer]
    network --> peers[PeerRegistry<br/>peers.json]
    gossip -- SubmitTransaction / SubmitBlock --> others([Other nodes])
    sync -- Ping / GetBlocks --> others
```

## Transaction lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant A as node2
    participant B as Other nodes
    participant M as Mining node
    C->>A: POST /transactions
    A->>A: Check chain ID, nonce, available funds<br/>save to mempool
    A-->>C: 202 accepted, status pending
    A->>B: gossip SubmitTransaction
    B->>B: Same checks, save, relay onward
    M->>M: Build candidate from mempool<br/>search for proof of work
    M->>B: gossip SubmitBlock
    B->>B: Validate block, apply transfers,<br/>commit block + mempool in one SQLite transaction
    Note over A,B: A node missing the parent block pulls<br/>the history with GetBlocks instead
```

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
