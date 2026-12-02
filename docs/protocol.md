# Protocol

## Transactions

A transaction contains chain_id, sender, recipient, amount, and nonce.
Accounts are lowercase names containing letters, digits, underscores, or hyphens,
with a maximum length of 64 characters.

Amounts are positive integer units and nonces are nonnegative integers, both at
most 2^63−1. Unknown fields, boolean values, strings in integer fields, and fractional
amounts are rejected.

The transaction ID is SHA-256 of canonical transaction JSON: sorted keys, compact
separators, ASCII Unicode escapes, and UTF-8 encoding.

Transactions operate on simulated named accounts without signatures or caller
authentication. A confirmed account has a balance and next nonce. Pending outgoing
transfers reserve confirmed funds. Pending incoming funds become spendable only
after confirmation. Self-transfers preserve balance and advance the nonce.

## Blocks

Headers contain chain ID, height, parent hash, transaction-list hash, timestamp,
difficulty, nonce, and the genesis allocation hash when applicable.
The header hash is SHA-256 of canonical header JSON with null fields omitted.
The transaction-list hash commits to the complete ordered list of transaction
objects.

Genesis has height, timestamp, and nonce zero. Its allocation hash commits to the
initial account balances. Genesis does not require mined proof of work.
Only genesis may contain allocations. Total supply cannot exceed 2^63−1.
There are no mining rewards or fees.

A valid block must extend its parent, use the fixed network difficulty, satisfy
proof of work, match its transaction-list hash, and contain valid ordered account
transitions. Timestamps cannot precede the parent or exceed the receiver's time
by 120 seconds. Duplicate confirmed transaction IDs are rejected.

A strictly longer fully valid chain wins. Ties preserve the current tip.

## REST API

| Method / route | Result |
| --- | --- |
| GET / | HTML network dashboard |
| GET /info | Node identity and API documentation link |
| GET /health | Process health |
| GET /status | Tip, genesis, difficulty, supply, pending count, active peers |
| GET /blocks?offset=0&limit=100 | Selected-chain blocks |
| GET /blocks/{height} | A selected-chain block |
| GET /peers | Known addresses and liveness |
| POST /transactions | Admit and propagate a transaction |
| GET /transactions/{txid} | Pending/confirmed state and inclusion block |
| GET /accounts/{account} | Confirmed/available balances and next nonces |
| GET /mempool | Pending transfers |
| POST /mining/mine | Mine, commit, and announce one block |
| POST /sync | Run a peer synchronization pass |

Successful admissions return 202. Repeated valid transfers are idempotent.
Wrong network IDs return 400. Nonce, balance, and pool conflicts return 409.
Malformed input returns 422; missing records return 404.

The dashboard uses same-origin `/dashboard/` routes to inspect configured nodes
and relay transfers, mining, and sync requests. It does not change ledger or
consensus rules. Mutations require a custom dashboard header and reject foreign
browser origins. Transactions obtain the target node's chain ID and pending
account nonce immediately before submission; normal validation can still reject
a concurrent conflicting spend.

The separate loopback demo console adds restricted Docker Compose start/stop
controls. Node-served dashboards have no Docker access or power controls.

## Peer communication

proto/peer.proto defines Ping, GetPeers, GetBlocks, GetMempool, SubmitTransaction,
and SubmitBlock. Read requests verify chain ID and genesis hash. Submitted data
uses strict transaction/block JSON and the same ledger validation as REST.

Defaults are 64 known peers, two-second RPC deadlines, eight concurrent peer
calls, a 1,024-item gossip queue, and a 5,000-entry duplicate-relay cache.
GetBlocks returns at most 100 blocks and three MiB per batch. Inbound messages
are limited to four MiB. Synchronization limits candidate history to 64 MiB and
100,000 blocks.
