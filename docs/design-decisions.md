# Design decisions

This document explains why ChainLedger Core is built the way it is and which
trade-offs each choice accepts. See [architecture](architecture.md) for how the
pieces fit together and [limitations](limitations.md) for what is out of scope.

## Fully replicated, leaderless nodes

Every node stores the complete chain, validates everything itself, and can accept
client transfers. There is no leader or coordinator.

- **Why:** any node can fail without stopping the system, which directly serves the
  failure/recovery requirement. It also avoids leader election.
- **Trade-off:** every node repeats the same validation and storage work, and
  nodes can briefly disagree about the latest block.

## Proof of work with longest-chain selection

A block is valid only if its header hash starts with a fixed number of zero hex
digits. When chains conflict, the longer valid chain wins.

- **Why:** proof of work makes producing blocks costly, so no single node can rewrite
  history cheaply. Longest-chain selection is a simple rule that every node
  applies independently and that always converges once nodes can communicate.
- **Alternatives considered:**
  - *Raft / Paxos:* strong consistency and immediate finality, but they need a
    majority to be reachable and a leader. A minority partition stops accepting
    writes entirely.
  - *Practical BFT (PBFT):* tolerates malicious nodes with finality, but needs a
    fixed, known membership and O(n²) messages per round.
  - Proof of work fits an open peer-to-peer ledger and is the textbook blockchain
    mechanism, which matches the course topic.
- **Trade-off:** finality is probabilistic. A confirmed block can be replaced by a
  longer chain (demonstrated by
  `test_partition_double_spend_resolves_to_longer_valid_chain` in
  `tests/integration/test_network.py`).

## Consistency vs availability (CAP)

During a network partition the system chooses **availability**. Both sides keep
accepting transfers and mining blocks. When the partition heals, the shorter side's
blocks are discarded, and any transfers in them that are still valid return to the
mempool to be mined again. Transfers that conflict with the winning chain (for
example, the same sender nonce spent twice) are dropped.

The ledger is therefore **eventually consistent**: all connected nodes converge on
the same chain, but a client reading from a minority node during a partition can
see a confirmation that is later reversed. A consensus protocol like Raft would make
the opposite choice: the minority side would refuse writes, and no confirmation
would ever be reversed.

## Account balances with nonces (not UTXOs)

State is a map of account → (balance, next nonce). Each transfer must use the
sender's next nonce.

- **Why:** simpler to explain and inspect than Bitcoin's unspent-output model.
  Nonces give replay protection and make double spends easy to detect: two
  transfers with the same sender and nonce cannot both be confirmed.
- **Trade-off:** a sender's transfers must be confirmed in nonce order. One stuck
  transfer blocks the sender's later transfers until it is mined.

## gRPC between nodes, REST for clients

- **Why gRPC for peers:** the protocol is defined in one schema
  (`proto/peer.proto`), messages are compact binary, and every call has a
  deadline, which makes failure detection straightforward.
- **Why REST for clients:** it works with `curl`, a browser, and FastAPI's
  automatic `/docs` page, which is useful for demonstrations.
- Both entry points call the same `LedgerService`, so a transfer is validated
  identically no matter how it arrives.

## Gossip propagation

Accepted transfers and blocks are relayed to every known peer, except the peer
they came from. Each node remembers recently relayed items for 60 seconds and
does not relay them again.

- **Why:** no node needs a full view of the network, and a message reaches every
  connected node as long as the peer graph is connected.
- **Trade-off:** messages are duplicated. With five nodes this is negligible; a
  large network would relay to a random subset instead.

## Pull-based synchronization

If a node receives a block whose parent it does not have, or a periodic ping shows
a peer with a higher tip, it pulls the missing history. It binary-searches for the
last block both chains share, downloads the rest in batches of up to 100 blocks,
validates the complete candidate chain, and only then switches.

- **Why:** the same mechanism handles a restarted node, a node that missed a gossip
  message, and a healed partition. A node never adopts history it has not fully
  validated.

## SQLite with atomic commits

Each node persists its chain and pending transfers in its own SQLite file. A block
commit and the matching mempool update happen in one database transaction, and the
in-memory state changes only after that commit succeeds.

- **Why:** a crash at any point leaves the database in a consistent state, so a
  restarted node can trust and re-validate its own history. SQLite needs no
  separate server, which keeps each container self-contained.

## Docker Compose for five nodes

Each node runs in its own container with its own volume and network identity.

- **Why:** stopping a container is a realistic node failure, the five nodes are
  reproducible on any machine with Docker, and `docker network disconnect`
  creates real partitions for testing.
