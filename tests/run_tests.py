"""Run the whole test suite and print a summary table (used by `make test`)."""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Summary:
    def __init__(self):
        self.rows = []

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
            doc = ""
            item = self.items.get(report.nodeid)
            if item is not None and item.function.__doc__:
                doc = item.function.__doc__.strip().splitlines()[0]
            self.rows.append((report.nodeid.split("::", 1)[1], doc, report.outcome.upper(),
                              report.duration))

    def pytest_collection_modifyitems(self, items):
        self.items = {i.nodeid: i for i in items}


if __name__ == "__main__":
    summary = Summary()
    t0 = time.time()
    code = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests")], plugins=[summary])
    w = max(len(r[0]) for r in summary.rows) if summary.rows else 20
    print("\n" + "=" * (w + 82))
    print(f"{'TEST':<{w}}  {'STATUS':<7} {'TIME':>7}  CHECKS")
    print("-" * (w + 82))
    for name, doc, status, dur in summary.rows:
        print(f"{name:<{w}}  {status:<7} {dur:6.1f}s  {doc[:70]}")
    print("-" * (w + 82))
    passed = sum(r[2] == "PASSED" for r in summary.rows)
    print(f"{passed}/{len(summary.rows)} passed in {time.time() - t0:.0f}s"
          f"  ->  {'ALL TESTS PASSED' if code == 0 else 'FAILURES'}")
    sys.exit(code)
