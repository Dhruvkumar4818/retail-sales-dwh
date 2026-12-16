"""Data access for the dashboard: live Hive first, silent fallback to outputs/*.csv.

Live mode runs the same single-SELECT files in sql/analytics/ that scripts/run_queries.py
exports, so the dashboard and the CSV snapshot always show the same numbers. If PyHive is not
installed (Streamlit Cloud) or HiveServer2 is not reachable, the CSV snapshot is used.
"""
from __future__ import annotations

import os
import re
import socket
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT / "outputs"
SQL_DIR = ROOT / "sql" / "analytics"

HIVE_HOST = os.getenv("HIVE_HOST", "localhost")
HIVE_PORT = int(os.getenv("HIVE_PORT", "10000"))
HIVE_DB = os.getenv("HIVE_DB", "retail_dw")

# Columns that are labels and must stay text ("None", "01-04", "2010-01", "85123A" ...).
LABEL_COLS = {
    "year_month", "region", "category", "stock_code", "description", "store_name", "country",
    "discount_band", "rfm_code", "rfm_segment", "check_name", "layer", "table_name",
    "severity", "status", "query_id", "query_name", "variant", "fact_table",
    "rows_scanned_source", "join_type", "sql", "explain", "customer_type",
}

EXTRA_SQL = {
    "dq_report": "SELECT check_id, check_name, layer, table_name, severity, issue_count, status "
                 "FROM dq_report ORDER BY check_id",
}


def hive_reachable(timeout: float = 0.8) -> bool:
    if sys.platform == "emscripten":  # running in the browser (stlite / GitHub Pages)
        return False
    try:
        with socket.create_connection((HIVE_HOST, HIVE_PORT), timeout=timeout):
            return True
    except Exception:  # noqa: BLE001 - any failure means "use the CSV snapshot"
        return False


def _sql_for(name: str) -> str | None:
    path = SQL_DIR / f"{name}.sql"
    if path.exists():
        text = "\n".join(re.sub(r"--.*$", "", ln) for ln in path.read_text(encoding="utf-8").splitlines())
        return text.strip().rstrip(";")
    return EXTRA_SQL.get(name)


def _query_hive(sql: str) -> pd.DataFrame:
    from pyhive import hive  # noqa: PLC0415 - optional dependency

    conn = hive.Connection(host=HIVE_HOST, port=HIVE_PORT, username="hive", database=HIVE_DB,
                           auth="NONE")
    try:
        cur = conn.cursor()
        cur.execute("SET hive.auto.convert.join=false")
        cur.execute(sql)
        cols = [d[0].split(".")[-1] for d in cur.description]
        df = pd.DataFrame(cur.fetchall(), columns=cols)
    finally:
        conn.close()
    for c in df.columns:
        if df[c].map(lambda v: isinstance(v, Decimal)).any():
            df[c] = df[c].astype(float)
    return df


def read_csv(name: str) -> pd.DataFrame:
    """Read an exported CSV without turning labels such as "None" or "NA" into NaN."""
    df = pd.read_csv(OUTPUTS / f"{name}.csv", keep_default_na=False, dtype=str)
    return coerce(df)


def coerce(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        if c in LABEL_COLS:
            df[c] = df[c].astype(str)
            continue
        num = pd.to_numeric(df[c].replace("", None), errors="coerce")
        if num.notna().sum() >= (df[c] != "").sum():  # every non-empty value is numeric
            df[c] = num
    return df


def load(name: str, mode: str = "auto") -> tuple[pd.DataFrame, str]:
    """Return (dataframe, source) where source is 'hive' or 'csv'. Never raises for Hive errors."""
    sql = _sql_for(name)
    if mode != "csv" and sql and hive_reachable():
        try:
            return coerce(_query_hive(sql)), "hive"
        except Exception:  # noqa: BLE001 - silent fallback by design
            pass
    return read_csv(name), "csv"
