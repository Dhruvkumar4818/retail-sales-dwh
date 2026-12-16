"""Benchmark the unoptimised baseline (fact_sales_flat: TEXTFILE, no partitions, no buckets)
against the optimised star schema (fact_sales: ORC, partitioned by year/month, bucketed by
customer_id) on 4 queries. Records runtime, rows scanned and the EXPLAIN plan for each run.

Rows scanned = rows the table scan actually read, taken from Hive's job counters
(RECORDS_IN of the fact table's map operators) when the operation log reports them, otherwise
from the table-scan statistics in EXPLAIN (requires ANALYZE ... COMPUTE STATISTICS, done here).

    python scripts/benchmark.py [--runs N]
Writes outputs/benchmark.csv and outputs/explain/<query>_<variant>.txt
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from hive_client import connect  # noqa: E402

OUT = ROOT / "outputs"
WAREHOUSE = ROOT / "hive_local" / "warehouse"

PREP = [
    "DROP TABLE IF EXISTS dim_customer_flat",
    "CREATE TABLE dim_customer_flat ROW FORMAT DELIMITED FIELDS TERMINATED BY '|' "
    "STORED AS TEXTFILE AS SELECT * FROM dim_customer",
    "ANALYZE TABLE fact_sales_flat COMPUTE STATISTICS",
    "ANALYZE TABLE fact_sales PARTITION (year, month) COMPUTE STATISTICS",
    "ANALYZE TABLE dim_customer COMPUTE STATISTICS",
    "ANALYZE TABLE dim_customer_flat COMPUTE STATISTICS",
]

# Settings that let Hive join two tables bucketed + sorted on the same key bucket-by-bucket
# (sort-merge bucket join) without building a hash table in a child JVM.
SMB_SETTINGS = [
    "SET hive.optimize.bucketmapjoin=true",
    "SET hive.optimize.bucketmapjoin.sortedmerge=true",
    "SET hive.auto.convert.sortmerge.join=true",
    "SET hive.auto.convert.sortmerge.join.to.mapjoin=false",
    "SET hive.input.format=org.apache.hadoop.hive.ql.io.BucketizedHiveInputFormat",
]
RESET_SETTINGS = [
    "SET hive.optimize.bucketmapjoin=false",
    "SET hive.optimize.bucketmapjoin.sortedmerge=false",
    "SET hive.auto.convert.sortmerge.join=false",
    "SET hive.input.format=org.apache.hadoop.hive.ql.io.CombineHiveInputFormat",
]

QUERIES = [
    {
        "id": "Q1", "name": "Monthly revenue",
        "what": "Full aggregation by year/month: ORC column pruning vs reading every text column.",
        "sql": "SELECT year, month, ROUND(SUM(net_amount), 2) AS revenue, COUNT(*) AS lines "
               "FROM {fact} GROUP BY year, month ORDER BY year, month",
    },
    {
        "id": "Q2", "name": "Single-month filter",
        "what": "WHERE year = 2011 AND month = 11: partition pruning reads one partition only.",
        "sql": "SELECT COUNT(*) AS lines, ROUND(SUM(net_amount), 2) AS revenue, "
               "COUNT(DISTINCT invoice_no) AS invoices FROM {fact} WHERE year = 2011 AND month = 11",
    },
    {
        "id": "Q3", "name": "Customer aggregation",
        "what": "Revenue per customer, top 20: grouping on the bucketing key.",
        "sql": "SELECT customer_id, COUNT(DISTINCT invoice_no) AS invoices, "
               "ROUND(SUM(net_amount), 2) AS revenue FROM {fact} WHERE customer_id <> 0 "
               "GROUP BY customer_id ORDER BY revenue DESC LIMIT 20",
    },
    {
        "id": "Q4", "name": "Bucketed join",
        "what": "fact JOIN dim_customer on customer_id: both bucketed + sorted into 8 buckets, "
                "so Hive can use a sort-merge bucket join instead of a shuffle join.",
        "sql": "SELECT c.region, ROUND(SUM(f.net_amount), 2) AS revenue, "
               "COUNT(DISTINCT f.customer_id) AS customers FROM {fact} f "
               "JOIN {dim_customer} c ON f.customer_id = c.customer_id GROUP BY c.region "
               "ORDER BY revenue DESC",
        "smb": True,
    },
]
VARIANTS = {
    "flat": {"fact": "fact_sales_flat", "dim_customer": "dim_customer_flat"},
    "optimized": {"fact": "fact_sales", "dim_customer": "dim_customer"},
}

RECORDS_RE = re.compile(r"RECORDS_IN[^=:\n]*[=:]\s*(\d+)")
MAP_INPUT_RE = re.compile(r"Map input records\s*=\s*(\d+)")
SCAN_STATS_RE = re.compile(r"TableScan\s*\n\s*alias: (\w+).*?Statistics: Num rows: (\d+)", re.S)


def execute(cur, sql: str):
    cur.execute(sql)
    try:
        rows = cur.fetchall()
    except Exception:  # noqa: BLE001 - statements without a result set
        rows = []
    return rows


def explain(cur, sql: str) -> str:
    return "\n".join(r[0] for r in execute(cur, "EXPLAIN " + sql) if r[0] is not None)


def scanned_from_explain(plan: str, fact: str) -> int | None:
    alias_rows = SCAN_STATS_RE.findall(plan)
    for alias, rows in alias_rows:
        if alias in (fact, "f"):
            return int(rows)
    return int(alias_rows[0][1]) if alias_rows else None


def input_bytes(cur, sql: str) -> tuple[int, int]:
    """Bytes and files of the partitions/tables the query reads, from EXPLAIN DEPENDENCY."""
    dep = json.loads(execute(cur, "EXPLAIN DEPENDENCY " + sql)[0][0])
    dirs = []
    parts = dep.get("input_partitions", [])
    part_tables = set()
    for p in parts:  # "retail_dw@fact_sales@year=2011/month=11"
        db, table, spec = p["partitionName"].split("@")
        part_tables.add(table)
        dirs.append(WAREHOUSE / f"{db}.db" / table / spec)
    for t in dep.get("input_tables", []):
        db, table = t["tablename"].split("@")
        if table not in part_tables and t.get("tabletype") != "VIRTUAL_VIEW":
            dirs.append(WAREHOUSE / f"{db}.db" / table)
    files = [f for d in dirs if d.exists() for f in d.rglob("*")
             if f.is_file() and not f.name.startswith((".", "_"))]
    return sum(f.stat().st_size for f in files), len(files)


def scanned_from_logs(logs: str) -> int | None:
    vals = [int(v) for v in MAP_INPUT_RE.findall(logs)]
    return sum(vals) if vals else None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=2, help="timed runs per query and variant")
    args = ap.parse_args()

    (OUT / "explain").mkdir(parents=True, exist_ok=True)
    conn = connect()
    cur = conn.cursor()
    print("Preparing baseline dimension copy and table statistics ...", flush=True)
    for s in PREP:
        execute(cur, s)
    execute(cur, "SELECT COUNT(*) FROM dim_date")  # warm-up: JVM/JIT and metastore caches

    records = []
    for q in QUERIES:
        for variant, tables in VARIANTS.items():
            sql = q["sql"].format(**tables)
            use_smb = q.get("smb") and variant == "optimized"
            for s in (SMB_SETTINGS if use_smb else RESET_SETTINGS):
                execute(cur, s)
            plan = explain(cur, sql)
            (OUT / "explain" / f"{q['id']}_{variant}.txt").write_text(plan, encoding="utf-8")
            nbytes, nfiles = input_bytes(cur, sql)
            times, scanned, result_rows = [], None, 0
            for _ in range(args.runs):
                t0 = time.perf_counter()
                cur.execute(sql)
                result_rows = len(cur.fetchall())
                times.append(time.perf_counter() - t0)
                logs = "\n".join(cur.fetch_logs())
                scanned = scanned_from_logs(logs) or scanned
            source = "job counters"
            if scanned is None:
                scanned, source = scanned_from_explain(plan, tables["fact"]), "explain stats"
            join_type = ("sort-merge bucket join" if "Sorted Merge Bucket" in plan
                         else "shuffle join" if "Join Operator" in plan else "no join")
            rec = {
                "query_id": q["id"], "query_name": q["name"], "variant": variant,
                "fact_table": tables["fact"],
                "runtime_s": round(statistics.median(times), 2),
                "runtime_min_s": round(min(times), 2), "runs": args.runs,
                "rows_scanned": scanned, "rows_scanned_source": source,
                "input_mb": round(nbytes / 1024 / 1024, 2), "input_files": nfiles,
                "result_rows": result_rows, "join_type": join_type,
                "description": q["what"], "sql": sql, "explain": plan,
            }
            records.append(rec)
            print(f"  {q['id']} {variant:<9} {rec['runtime_s']:7.2f}s  scanned={scanned}  "
                  f"({source}, {join_type})", flush=True)
    for s in RESET_SETTINGS:
        execute(cur, s)
    conn.close()

    df = pd.DataFrame(records)
    flat = df[df.variant == "flat"].set_index("query_id")["runtime_s"]
    df["speedup_vs_flat"] = df.apply(lambda r: round(flat[r.query_id] / r.runtime_s, 2), axis=1)
    df.to_csv(OUT / "benchmark.csv", index=False)
    print(df[["query_id", "variant", "runtime_s", "rows_scanned", "input_mb", "input_files",
              "speedup_vs_flat", "join_type"]].to_string(index=False))
    print("-> outputs/benchmark.csv, outputs/explain/")


if __name__ == "__main__":
    main()
