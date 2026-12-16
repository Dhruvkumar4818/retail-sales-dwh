"""Run one or more .hql files against the local HiveServer2, statement by statement.

    python scripts/run_hql.py hive/01_staging.hql hive/02_dimensions.hql ...
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hive_client import connect, run_hql_file  # noqa: E402

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    conn = connect(database="default")
    t_all = time.time()
    for f in sys.argv[1:]:
        t0 = time.time()
        print(f"== {f}", flush=True)
        run_hql_file(f, conn)
        print(f"== {f} done in {time.time() - t0:.0f}s", flush=True)
    conn.close()
    print(f"All HQL finished in {time.time() - t_all:.0f}s")
