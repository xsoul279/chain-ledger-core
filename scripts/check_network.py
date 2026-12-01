import argparse
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError

if __package__:
    from .submit_transaction import request, submit_transfer
else:
    from submit_transaction import request, submit_transfer


def wait_for(label, check, timeout):
    deadline = time.monotonic() + timeout
    last_error = None
    while True:
        try:
            result = check()
            if result:
                return result
        except (HTTPError, URLError, OSError) as error:
            last_error = error
        if time.monotonic() >= deadline:
            detail = f": {last_error}" if last_error else ""
            raise RuntimeError(f"Timed out waiting for {label}{detail}")
        time.sleep(0.2)


def statuses(nodes):
    return [request(node + "/status") for node in nodes]


def discover(nodes):
    states = statuses(nodes)
    if len({state["genesis_hash"] for state in states}) != 1:
        raise RuntimeError("Nodes have different genesis blocks")
    return (
        states
        if (
            len({state["node_id"] for state in states}) == len(nodes)
            and all(state["active_peers"] >= len(nodes) - 1 for state in states)
        )
        else None
    )


def observed(nodes, txid, confirmed=False):
    results = [request(node + "/transactions/" + txid) for node in nodes]
    if not confirmed:
        return results
    return (
        results
        if (
            all(result["status"] == "confirmed" for result in results)
            and len({result["block_hash"] for result in results}) == 1
        )
        else None
    )


def replicated(nodes, txid):
    transactions = observed(nodes, txid, confirmed=True)
    if not transactions:
        return None
    height = transactions[0]["height"]
    blocks = [request(node + f"/blocks/{height}") for node in nodes]
    if len({block["hash"] for block in blocks}) != 1:
        return None
    for account in ("alice", "bob"):
        accounts = [request(node + "/accounts/" + account) for node in nodes]
        if len({(state["balance"], state["next_nonce"]) for state in accounts}) != 1:
            return None
    states = statuses(nodes)
    if len({(state["height"], state["tip_hash"]) for state in states}) != 1:
        return None
    return {"height": states[0]["height"], "hash": states[0]["tip_hash"]}


def failure_detected(nodes, stopped_id):
    for node in nodes:
        matching = [
            peer for peer in request(node + "/peers")["peers"] if peer["node_id"] == stopped_id
        ]
        if not matching or any(peer["alive"] for peer in matching):
            return False
    return True


def check(nodes, timeout, recovery=None, compose=None):
    wait_for("peer discovery", lambda: discover(nodes), timeout)
    print(f"PASS peer discovery: {len(nodes)} nodes")

    first = submit_transfer(nodes[0], amount=1)
    wait_for("transaction propagation", lambda: observed(nodes, first["txid"]), timeout)
    print("PASS transaction propagation")
    state = wait_for(
        "block propagation and replication", lambda: replicated(nodes, first["txid"]), timeout
    )
    print(f"PASS block propagation and ledger replication: block {state['height']} {state['hash']}")
    print("PASS basic consensus: all nodes selected the same transaction block")

    if recovery is None:
        return
    target_index = int(recovery.removeprefix("node")) - 1
    target = nodes[target_index]
    stopped_id = request(target + "/status")["node_id"]
    remaining = [node for node in nodes if node != target]
    project = Path(__file__).resolve().parents[1]
    compose = compose or subprocess.run
    stopped = False
    try:
        compose(["docker", "compose", "stop", recovery], cwd=project, check=True)
        stopped = True
        wait_for("failed-peer detection", lambda: failure_detected(remaining, stopped_id), timeout)
        second = submit_transfer(remaining[0], amount=1)
        wait_for(
            "operation with a failed node", lambda: replicated(remaining, second["txid"]), timeout
        )
        print(f"PASS node failure: the remaining {len(remaining)} nodes confirmed another transfer")
    finally:
        if stopped:
            compose(["docker", "compose", "start", recovery], cwd=project, check=True)
    state = wait_for("restarted-node catch-up", lambda: replicated(nodes, second["txid"]), timeout)
    print(f"PASS node recovery: {recovery} validated block {state['height']} {state['hash']}")


def main():
    parser = argparse.ArgumentParser(description="Verify the peer-to-peer ledger requirements")
    parser.add_argument("--base-port", type=int, default=8001)
    parser.add_argument("--nodes", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument(
        "--recovery", nargs="?", const="node5", choices=[f"node{index}" for index in range(1, 6)]
    )
    args = parser.parse_args()
    if not 2 <= args.nodes <= 5 or args.timeout <= 0:
        parser.error("Use 2..5 nodes and a positive timeout")
    if args.recovery and int(args.recovery[4:]) > args.nodes:
        parser.error("The recovery node must be among the nodes being checked")
    nodes = [
        f"http://localhost:{port}" for port in range(args.base_port, args.base_port + args.nodes)
    ]
    try:
        check(nodes, args.timeout, args.recovery)
    except (RuntimeError, OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"FAIL {error}") from None


if __name__ == "__main__":
    main()
