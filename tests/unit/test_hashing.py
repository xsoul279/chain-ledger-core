import json

import pytest

from chainledger.core.hashing import canonical_json, sha256_hex


def test_canonical_encoding_is_stable_and_ascii():
    assert canonical_json({"b": 2, "a": "é"}) == b'{"a":"\\u00e9","b":2}'
    assert canonical_json({"b": 2, "a": 1}) == canonical_json({"a": 1, "b": 2})
    assert json.loads(canonical_json({"a": 1})) == {"a": 1}


def test_nonfinite_json_is_rejected():
    with pytest.raises(ValueError):
        canonical_json({"amount": float("nan")})


def test_sha256_known_vector():
    assert sha256_hex(b"abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
