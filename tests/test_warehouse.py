"""Warehouse tests: need the local HiveServer2 (`make up && make load`)."""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "hive_local" / "warehouse" / "retail_dw.db"


def test_staging_rows_equal_source_rows(hive, manifest):
    """stg_sales row count = rows in the source CSV (nothing lost in staging)."""
    assert hive.scalar("SELECT COUNT(*) FROM stg_sales") == manifest["source_rows"]
    assert hive.scalar("SELECT COUNT(*) FROM stg_products") == manifest["products"]
    assert hive.scalar("SELECT COUNT(*) FROM stg_stores") == manifest["stores"]
    assert hive.scalar("SELECT COUNT(*) FROM stg_calendar") == manifest["calendar_days"]


def test_fact_sales_equals_flat(hive):
    """fact_sales and fact_sales_flat hold the same number of rows and revenue."""
    a = hive.rows("SELECT COUNT(*), SUM(net_amount) FROM fact_sales")[0]
    b = hive.rows("SELECT COUNT(*), SUM(net_amount) FROM fact_sales_flat")[0]
    assert a[0] > 0
    assert a == b


def test_partitions_exist(hive):
    """fact_sales has one partition per (year, month) present in the data."""
    parts = [r[0] for r in hive.rows("SHOW PARTITIONS fact_sales")]
    expected = hive.scalar("SELECT COUNT(DISTINCT year, month) FROM fact_sales_flat")
    assert len(parts) == expected == 25
    assert "year=2011/month=11" in parts


def test_buckets_written(hive):
    """fact_sales is bucketed by customer_id into 8 buckets (8 files per partition)."""
    desc = "\n".join(str(r) for r in hive.rows("DESCRIBE FORMATTED fact_sales"))
    assert "Num Buckets:" in desc and "8" in desc.split("Num Buckets:")[1][:30]
    assert "customer_id" in desc.split("Bucket Columns:")[1][:60]
    files = [p for p in (WAREHOUSE / "fact_sales" / "year=2011" / "month=11").iterdir()
             if p.is_file() and not p.name.startswith((".", "_"))]
    assert len(files) == 8


def test_no_orphan_keys(hive):
    """Every fact row joins to all 4 dimensions (mart inner join keeps every row)."""
    assert hive.scalar("SELECT COUNT(*) FROM mart_sales") == hive.scalar("SELECT COUNT(*) FROM fact_sales")
    orphans = hive.rows("SELECT check_name, issue_count FROM dq_report WHERE check_name LIKE 'orphan%'")
    assert len(orphans) == 4 and all(n == 0 for _, n in orphans), orphans


def test_dq_checks_pass(hive):
    """All dq_report GATE checks are PASS (INFO rows document raw issues that were cleaned)."""
    rows = hive.rows("SELECT check_name, severity, issue_count, status FROM dq_report")
    gates = [r for r in rows if r[1] == "GATE"]
    assert len(gates) >= 14
    failed = [r for r in gates if r[3] != "PASS"]
    assert not failed, failed
    assert all(r[3] == "INFO" for r in rows if r[1] == "INFO")


def test_queries_export_rows():
    """All 6 analytics exports, the benchmark and the DQ export have rows."""
    out = ROOT / "outputs"
    names = ["q1_sales_trend", "q2_top_products", "q3_store_region", "q4_rfm",
             "q5_discount_impact", "q6_running_total", "dq_report", "warehouse_summary"]
    for n in names:
        df = pd.read_csv(out / f"{n}.csv", keep_default_na=False)
        assert len(df) > 0, n
    bench = pd.read_csv(out / "benchmark.csv", keep_default_na=False)
    assert len(bench) == 8 and set(bench["variant"]) == {"flat", "optimized"}
    assert (bench["runtime_s"].astype(float) > 0).all()
    assert bench["explain"].str.len().min() > 100
