import json
import sqlite3

import pytest

from chainledger.core.genesis import genesis_block
from chainledger.storage.sqlite import SQLiteBlockStore

pytestmark = pytest.mark.integration


def test_disk_genesis_tampering_is_detected_on_restart(tmp_path):
    store = SQLiteBlockStore(tmp_path / "chain.sqlite3")
    genesis = genesis_block("test", 1)
    store.initialize(genesis)
    with sqlite3.connect(store.path) as connection:
        body = genesis.model_dump()
        body["header"]["timestamp"] = 123
        connection.execute("UPDATE blocks SET body = ? WHERE height = 0", (json.dumps(body),))
    with pytest.raises(ValueError, match="altered"):
        store.initialize(genesis)


def test_wrong_network_database_is_rejected(tmp_path):
    store = SQLiteBlockStore(tmp_path / "chain.sqlite3")
    store.initialize(genesis_block("network-a", 1))
    with pytest.raises(ValueError, match="another network"):
        store.initialize(genesis_block("network-b", 1))
