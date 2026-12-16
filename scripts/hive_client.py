"""Shared PyHive helpers: connect, run .hql files statement by statement, query to DataFrame."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
HIVE_HOST = os.getenv("HIVE_HOST", "localhost")
HIVE_PORT = int(os.getenv("HIVE_PORT", "10000"))
HIVE_USER = os.getenv("HIVE_USER", "hive")
HIVE_DB = os.getenv("HIVE_DB", "retail_dw")

# Session settings applied to every connection (Windows-safe: no map-join child JVMs).
SESSION_SETTINGS = [
    "SET hive.auto.convert.join=false",
    "SET hive.exec.dynamic.partition.mode=nonstrict",
]


def connect(database: str = HIVE_DB):
    from pyhive import hive  # lazy: the dashboard must run where PyHive is not installed

    conn = hive.Connection(host=HIVE_HOST, port=HIVE_PORT, username=HIVE_USER,
                           database=database, auth="NONE")
    cur = conn.cursor()
    for s in SESSION_SETTINGS:
        cur.execute(s)
    return conn


def split_statements(text: str, variables: dict[str, str] | None = None) -> list[str]:
    """Strip -- comments, substitute ${VAR}, split on ';' at end of line."""
    for key, val in (variables or {}).items():
        text = text.replace("${" + key + "}", val)
    lines = [re.sub(r"--.*$", "", line) for line in text.splitlines()]
    stmts, buf = [], []
    for line in lines:
        buf.append(line)
        if line.rstrip().endswith(";"):
            stmt = "\n".join(buf).strip().rstrip(";").strip()
            if stmt:
                stmts.append(stmt)
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def read_sql_file(path: str | Path) -> str:
    stmts = split_statements(Path(path).read_text(encoding="utf-8"))
    if len(stmts) != 1:
        raise ValueError(f"{path} must contain exactly one statement, found {len(stmts)}")
    return stmts[0]


def hive_vars() -> dict[str, str]:
    return {"STAGING_DIR": "file:///" + (ROOT / "data" / "staging").as_posix().lstrip("/")}


def run_hql_file(path: str | Path, conn=None, verbose: bool = True) -> None:
    own = conn is None
    conn = conn or connect(database="default")
    try:
        cur = conn.cursor()
        for stmt in split_statements(Path(path).read_text(encoding="utf-8"), hive_vars()):
            t0 = time.time()
            first = " ".join(stmt.split())[:90]
            cur.execute(stmt)
            if verbose:
                print(f"  [{time.time() - t0:6.1f}s] {first}", flush=True)
    finally:
        if own:
            conn.close()


def query_df(sql: str, conn=None) -> pd.DataFrame:
    own = conn is None
    conn = conn or connect()
    try:
        cur = conn.cursor()
        cur.execute(sql)
        cols = [d[0].split(".")[-1] for d in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        if own:
            conn.close()
