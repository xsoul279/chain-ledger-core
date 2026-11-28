import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(url, method="GET", data=None):
    body = json.dumps(data).encode() if data is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    with urlopen(Request(url, data=body, method=method, headers=headers), timeout=10) as response:
        return json.load(response)


def submit_transfer(node, sender="alice", recipient="bob", amount=10):
    node = node.rstrip("/")
    status = request(node + "/status")
    account = request(node + "/accounts/" + sender)
    return request(
        node + "/transactions",
        "POST",
        {
            "chain_id": status["chain_id"],
            "sender": sender,
            "recipient": recipient,
            "amount": amount,
            "nonce": account["pending_nonce"],
        },
    )


def main():
    parser = argparse.ArgumentParser(description="Submit a simulated-currency transfer to a node")
    parser.add_argument("--node", default="http://localhost:8001")
    parser.add_argument("--sender", default="alice")
    parser.add_argument("--recipient", default="bob")
    parser.add_argument("--amount", type=int, default=10)
    args = parser.parse_args()
    if args.amount <= 0:
        parser.error("Amount must be positive")
    try:
        result = submit_transfer(args.node, args.sender, args.recipient, args.amount)
    except HTTPError as error:
        raise SystemExit(f"HTTP {error.code}: {error.read().decode()}") from None
    except (URLError, TimeoutError) as error:
        raise SystemExit(f"Could not reach the node: {error}") from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
