"""Run the 6 analytics queries (sql/analytics/*.sql) on the mart and export them to outputs/.

Also exports dq_report and a small warehouse summary used by the dashboard's CSV fallback.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from hive_client import connect, query_df, read_sql_file  # noqa: E402

OUT = ROOT / "outputs"
EXTRA = {
    "dq_report": "SELECT check_id, check_name, layer, table_name, severity, issue_count, status "
                 "FROM dq_report ORDER BY check_id",
    "warehouse_summary": """
        SELECT 'fact_sales' AS table_name, COUNT(*) AS row_count FROM fact_sales
        UNION ALL SELECT 'fact_sales_flat', COUNT(*) FROM fact_sales_flat
        UNION ALL SELECT 'stg_sales', COUNT(*) FROM stg_sales
        UNION ALL SELECT 'dim_customer', COUNT(*) FROM dim_customer
        UNION ALL SELECT 'dim_product', COUNT(*) FROM dim_product
        UNION ALL SELECT 'dim_store', COUNT(*) FROM dim_store
        UNION ALL SELECT 'dim_date', COUNT(*) FROM dim_date""",
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    conn = connect()
    jobs = [(p.stem, read_sql_file(p)) for p in sorted((ROOT / "sql" / "analytics").glob("q*.sql"))]
    jobs += list(EXTRA.items())
    only = set(sys.argv[1:])
    for name, sql in jobs:
        if only and name not in only:
            continue
        t0 = time.time()
        df = query_df(sql, conn)
        df.to_csv(OUT / f"{name}.csv", index=False)
        print(f"  {name:<20} {len(df):>7,} rows  {time.time() - t0:6.1f}s -> outputs/{name}.csv",
              flush=True)
    conn.close()


if __name__ == "__main__":
    main()
