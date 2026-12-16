"""Dashboard tests in CSV-fallback mode: Hive is pointed at a closed port."""
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()  # nothing listens here any more
    return port


CLOSED_PORT = _closed_port()
sys.path.insert(0, str(ROOT / "app"))

from streamlit.testing.v1 import AppTest  # noqa: E402

import data  # noqa: E402

# Point only the dashboard's data module at the closed port (AppTest runs the app in this
# process and reuses this module); the warehouse tests keep talking to the real HiveServer2.
data.HIVE_HOST = "127.0.0.1"
data.HIVE_PORT = CLOSED_PORT

PAGES = ["Sales Overview", "Products and Stores", "Customers", "Optimization Benchmark"]


def test_fallback_source_is_csv():
    """With Hive on a closed port the loader silently returns the CSV snapshot."""
    data.HIVE_PORT = CLOSED_PORT
    assert not data.hive_reachable()
    df, source = data.load("q1_sales_trend")
    assert source == "csv" and len(df) > 0


def test_none_label_is_not_nan():
    """keep_default_na=False keeps the discount band label "None" as text."""
    df = data.read_csv("q5_discount_impact")
    assert "None" in set(df["discount_band"])
    assert df["discount_band"].isna().sum() == 0
    assert df["revenue"].dtype.kind == "f"


@pytest.fixture(scope="module")
def app():
    data.HIVE_PORT = CLOSED_PORT
    at = AppTest.from_file(str(ROOT / "app" / "dashboard.py"), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return at


def test_dashboard_starts(app):
    """The app starts in CSV fallback and shows the CSV badge."""
    html = " ".join(m.value for m in app.markdown)
    assert "CSV snapshot" in html
    assert len(app.sidebar.multiselect) == 3  # year, region, category filters


@pytest.mark.parametrize("page", PAGES)
def test_every_page_renders(app, page):
    """Each of the 4 pages renders without exceptions and draws its charts."""
    app.sidebar.radio[0].set_value(page).run()
    assert not app.exception, app.exception
    html = " ".join(m.value for m in app.markdown)
    assert f"<h1>{page}</h1>" in html
    charts = app.get("plotly_chart")
    assert len(charts) >= 2, f"{page}: {len(charts)} charts"
