import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


@pytest.fixture(scope="session")
def manifest() -> dict:
    path = ROOT / "data" / "staging" / "manifest.json"
    assert path.exists(), "data/staging/manifest.json missing: run `make load` first"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def hive():
    from hive_client import connect

    try:
        conn = connect()
    except Exception as exc:  # noqa: BLE001
        pytest.fail(f"HiveServer2 not reachable on localhost:10000 (run `make up`): {exc}")
    cur = conn.cursor()

    def scalar(sql: str):
        cur.execute(sql)
        return cur.fetchall()[0][0]

    def rows(sql: str):
        cur.execute(sql)
        return cur.fetchall()

    yield type("Hive", (), {"scalar": staticmethod(scalar), "rows": staticmethod(rows)})
    conn.close()
