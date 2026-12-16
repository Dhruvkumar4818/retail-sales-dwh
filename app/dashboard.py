"""Retail Sales DWH dashboard (Streamlit + Plotly).

Reads the Hive mart live (same SQL as sql/analytics/*.sql) and silently falls back to the
exported outputs/*.csv snapshot, so it also runs on Streamlit Community Cloud without Hive.

    streamlit run app/dashboard.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data  # noqa: E402
import theme  # noqa: E402

st.set_page_config(page_title="Retail Sales DWH", page_icon="📊", layout="wide")
theme.register_plotly_template()

PAGES = ["Sales Overview", "Products and Stores", "Customers", "Optimization Benchmark"]
BAND_ORDER = ["None", "01-04", "05-09", "10-24", "25+"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
REGION_COLORS: dict[str, str] = {}


# ------------------------------------------------------------------------------ data
@st.cache_data(ttl=3600, show_spinner="Querying the warehouse ...")
def get(name: str, mode: str) -> tuple[pd.DataFrame, str]:
    return data.load(name, mode)


def money(v: float) -> str:
    v = float(v)
    for unit, div in (("M", 1e6), ("k", 1e3)):
        if abs(v) >= div:
            return f"£{v / div:,.2f}{unit}"
    return f"£{v:,.0f}"


def kpi(col, label: str, value: str, note: str = "") -> None:
    with col.container(border=True):
        st.markdown(f'<div class="kpi"><div class="label">{label}</div>'
                    f'<div class="value">{value}</div><div class="note">{note}</div></div>',
                    unsafe_allow_html=True)


def headroom(fig: go.Figure, values, axis: str = "x", factor: float = 1.18) -> None:
    """Leave room for outside value labels so the longest bar's label is not clipped."""
    top = float(pd.Series(values).max() or 0) * factor
    (fig.update_xaxes if axis == "x" else fig.update_yaxes)(range=[0, top])


def chart(fig: go.Figure, height: int = 380) -> None:
    fig.update_layout(height=height, legend_title_text="",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
    # theme=None: keep our transparent "glass" template instead of Streamlit's chart theme
    st.plotly_chart(fig, width="stretch", theme=None, config={"displayModeBar": False})


def apply_filters(df: pd.DataFrame, f: dict, year_col: str = "year") -> pd.DataFrame:
    out = df
    if year_col in out and f["years"]:
        out = out[out[year_col].isin(f["years"])]
    if "region" in out and f["regions"]:
        out = out[out["region"].isin(f["regions"])]
    if "category" in out and f["categories"]:
        out = out[out["category"].isin(f["categories"])]
    return out


def region_color_map(regions) -> dict[str, str]:
    # colour follows the entity, never its rank: fixed alphabetical slot per region
    for i, r in enumerate(sorted(set(regions) | set(REGION_COLORS))):
        REGION_COLORS.setdefault(r, theme.SERIES[i % len(theme.SERIES)])
    return REGION_COLORS


def empty_note(df: pd.DataFrame) -> bool:
    if df.empty:
        st.info("No rows for the selected filters.")
        return True
    return False


# ------------------------------------------------------------------------------ pages
def page_overview(f: dict, mode: str) -> None:
    trend, _ = get("q1_sales_trend", mode)
    run, _ = get("q6_running_total", mode)
    t = apply_filters(trend, f)
    if empty_note(t):
        return
    gross = t["revenue"].sum() + t["discount_amount"].sum()
    c = st.columns(4)
    kpi(c[0], "Net revenue", money(t["revenue"].sum()), "after price below list")
    kpi(c[1], "Units sold", f"{t['units'].sum():,.0f}")
    kpi(c[2], "Order lines", f"{t['order_lines'].sum():,.0f}")
    kpi(c[3], "Avg discount vs list", f"{t['discount_amount'].sum() / gross:.1%}" if gross else "–",
        "derived from list price")

    left, right = st.columns([3, 2])
    with left.container(border=True):
        m = t.groupby(["year_month", "region"], as_index=False)["revenue"].sum()
        cmap = region_color_map(trend["region"].unique())
        fig = px.line(m, x="year_month", y="revenue", color="region", markers=True, log_y=True,
                      color_discrete_map=cmap, title="Monthly net revenue by region",
                      labels={"year_month": "Month", "revenue": "Revenue (£, log scale)",
                              "region": "Region"})
        fig.update_traces(line_width=2, marker_size=6)
        fig.update_xaxes(type="category", categoryorder="category ascending")
        chart(fig)
    with right.container(border=True):
        cat = t.groupby("category", as_index=False)["revenue"].sum().sort_values("revenue")
        fig = px.bar(cat, x="revenue", y="category", orientation="h",
                     title="Net revenue by category", text_auto=".3s",
                     labels={"revenue": "Revenue (£)", "category": ""})
        fig.update_traces(marker_color=theme.ACCENT, textposition="outside", cliponaxis=False)
        fig.update_yaxes(type="category")
        headroom(fig, cat["revenue"])
        chart(fig)

    with st.container(border=True):
        r = apply_filters(run, f)
        ytd = r.groupby(["year", "month"], as_index=False)["revenue"].sum().sort_values(["year", "month"])
        ytd["running_revenue"] = ytd.groupby("year")["revenue"].cumsum()
        ytd["month_name"] = ytd["month"].astype(int).map(lambda x: MONTHS[x - 1])
        ytd["year"] = ytd["year"].astype(int).astype(str)
        fig = px.line(ytd, x="month_name", y="running_revenue", color="year", markers=True,
                      title="Year-to-date running revenue (window SUM OVER, restarts each year)",
                      labels={"month_name": "Month", "running_revenue": "Running revenue (£)",
                              "year": "Year"})
        fig.update_xaxes(type="category", categoryorder="array", categoryarray=MONTHS)
        fig.update_traces(line_width=2, marker_size=7)
        chart(fig, 340)
        st.caption("2009 contains December only; 2011 ends on 9 December (source data range).")


def page_products(f: dict, mode: str) -> None:
    top, _ = get("q2_top_products", mode)
    stores, _ = get("q3_store_region", mode)
    disc, _ = get("q5_discount_impact", mode)

    row1 = st.columns([3, 2])
    with row1[0].container(border=True):
        p = apply_filters(top, f)
        if not empty_note(p):
            g = (p.groupby(["stock_code", "description"], as_index=False)["revenue"].sum()
                 .nlargest(10, "revenue").sort_values("revenue"))
            g["label"] = g["description"].str.slice(0, 32) + " (" + g["stock_code"] + ")"
            fig = px.bar(g, x="revenue", y="label", orientation="h", text_auto=".3s",
                         title="Top 10 products by net revenue",
                         labels={"revenue": "Revenue (£)", "label": ""})
            fig.update_traces(marker_color=theme.ACCENT, textposition="outside", cliponaxis=False)
            fig.update_yaxes(type="category")
            headroom(fig, g["revenue"], factor=1.25)
            chart(fig, 420)
    with row1[1].container(border=True):
        s = apply_filters(stores, f)
        if not empty_note(s):
            g = s.groupby("region", as_index=False)["revenue"].sum().sort_values("revenue")
            fig = px.bar(g, x="revenue", y="region", orientation="h", text_auto=".3s",
                         color="region", color_discrete_map=region_color_map(stores["region"].unique()),
                         title="Net revenue by region", labels={"revenue": "Revenue (£)", "region": ""})
            fig.update_traces(textposition="outside", cliponaxis=False)
            fig.update_layout(showlegend=False)
            fig.update_yaxes(type="category")
            headroom(fig, g["revenue"])
            chart(fig, 340)

    row2 = st.columns([3, 2])
    with row2[0].container(border=True):
        s = apply_filters(stores, f)
        if not empty_note(s):
            g = (s.groupby(["store_name", "region"], as_index=False)["revenue"].sum()
                 .nlargest(12, "revenue").sort_values("revenue"))
            fig = px.bar(g, x="revenue", y="store_name", color="region", orientation="h",
                         color_discrete_map=region_color_map(stores["region"].unique()),
                         title="Top 12 stores (one online store per country)",
                         labels={"revenue": "Revenue (£)", "store_name": "", "region": "Region"})
            fig.update_xaxes(type="log", title="Revenue (£, log scale)")
            fig.update_yaxes(type="category", categoryorder="total ascending")
            fig.update_layout(margin_t=128)  # room for a 3-row region legend under the title
            chart(fig, 460)
    with row2[1].container(border=True):
        d = apply_filters(disc, f)
        if not empty_note(d):
            g = d.groupby("discount_band", as_index=False)[["units", "order_lines", "revenue"]].sum()
            g["avg_units_per_line"] = g["units"] / g["order_lines"]
            fig = px.bar(g, x="discount_band", y="avg_units_per_line", text_auto=".1f",
                         title="Discount impact: average units per order line",
                         labels={"discount_band": "Price below list price (%)",
                                 "avg_units_per_line": "Avg units per line"})
            fig.update_traces(marker_color=theme.SERIES[2], textposition="outside", cliponaxis=False)
            # force a categorical axis so labels like "01-04" are not parsed as dates
            fig.update_xaxes(type="category", categoryorder="array", categoryarray=BAND_ORDER)
            headroom(fig, g["avg_units_per_line"], axis="y", factor=1.2)
            chart(fig, 340)
            share = (g.set_index("discount_band")["revenue"] / g["revenue"].sum()).reindex(BAND_ORDER)
            st.caption("Revenue share by band: " + " · ".join(
                f"{b}: {v:.1%}" for b, v in share.dropna().items()))


def page_customers(f: dict, mode: str) -> None:
    rfm, _ = get("q4_rfm", mode)
    r = apply_filters(rfm, {"years": f["years"], "regions": f["regions"], "categories": []},
                      year_col="last_year")
    st.caption("RFM covers registered customers over the whole period; the year filter keeps "
               "customers whose last purchase fell in the selected years. Category does not apply.")
    if empty_note(r):
        return
    c = st.columns(4)
    kpi(c[0], "Customers", f"{len(r):,}")
    kpi(c[1], "Median recency", f"{r['recency_days'].median():.0f} days")
    kpi(c[2], "Median frequency", f"{r['frequency'].median():.0f} invoices")
    kpi(c[3], "Median monetary", money(r["monetary"].median()))

    left, right = st.columns(2)
    with left.container(border=True):
        seg = (r.groupby("rfm_segment", as_index=False)
               .agg(customers=("customer_id", "count"), revenue=("monetary", "sum"))
               .sort_values("customers"))
        fig = px.bar(seg, x="customers", y="rfm_segment", orientation="h", text_auto=True,
                     title="Customers per RFM segment",
                     labels={"customers": "Customers", "rfm_segment": ""})
        fig.update_traces(marker_color=theme.ACCENT, textposition="outside", cliponaxis=False)
        fig.update_yaxes(type="category")
        headroom(fig, seg["customers"])
        chart(fig, 360)
    with right.container(border=True):
        seg = seg.sort_values("revenue")
        fig = px.bar(seg, x="revenue", y="rfm_segment", orientation="h", text_auto=".3s",
                     title="Revenue per RFM segment",
                     labels={"revenue": "Revenue (£)", "rfm_segment": ""})
        fig.update_traces(marker_color=theme.SERIES[1], textposition="outside", cliponaxis=False)
        fig.update_yaxes(type="category")
        headroom(fig, seg["revenue"], factor=1.22)
        chart(fig, 360)

    left, right = st.columns([2, 3])
    with left.container(border=True):
        grid = r.pivot_table(index="r_score", columns="f_score", values="customer_id",
                             aggfunc="count", fill_value=0).sort_index()  # Plotly draws R1 at the bottom
        fig = go.Figure(go.Heatmap(
            z=grid.values, x=[f"F{int(v)}" for v in grid.columns], y=[f"R{int(v)}" for v in grid.index],
            colorscale=[[0, "#16203d"], [1, "#338ced"]], text=grid.values, texttemplate="%{text}",
            hovertemplate="%{y} %{x}: %{z} customers<extra></extra>", showscale=False))
        fig.update_layout(title="Recency × frequency score (NTILE 5)")
        fig.update_xaxes(type="category")
        fig.update_yaxes(type="category")
        chart(fig, 360)
    with right.container(border=True):
        st.markdown("**Top 15 customers by monetary value**")
        cols = ["customer_id", "country", "region", "recency_days", "frequency", "monetary",
                "rfm_code", "rfm_segment"]
        st.dataframe(r.nlargest(15, "monetary")[cols], hide_index=True, width="stretch",
                     column_config={"monetary": st.column_config.NumberColumn("monetary (£)", format="%.2f")})


def page_benchmark(f: dict, mode: str) -> None:  # noqa: ARG001 - filters do not apply here
    bench = data.read_csv("benchmark")
    st.caption("Benchmark and data-quality results come from `make benchmark` / `make load`; "
               "the dashboard filters do not apply on this page.")
    q = bench.assign(label=bench["query_id"] + " " + bench["query_name"])
    vcolors = {"flat": theme.SERIES[1], "optimized": theme.SERIES[0]}
    metrics = [("runtime_s", "Median runtime (s)", ".1f", False, "Runtime"),
               ("rows_scanned", "Rows (log scale)", ".3s", True, "Rows scanned (fact table scan)"),
               ("input_mb", "MB read (log scale)", ".2f", True, "Data read from disk (MB)")]
    metrics = [m for m in metrics if m[0] in q]
    for col, (field, axis, fmt, log, title) in zip(st.columns(len(metrics)), metrics):
        with col.container(border=True):
            fig = px.bar(q, x="query_id", y=field, color="variant", barmode="group",
                         text_auto=False if log else fmt, color_discrete_map=vcolors,
                         log_y=log, title=title,
                         hover_data={"query_name": True},
                         labels={"query_id": "", field: axis, "variant": "Table"})
            fig.update_traces(textposition="outside", cliponaxis=False)
            fig.update_xaxes(type="category")
            if not log:
                headroom(fig, q[field], axis="y", factor=1.15)
            chart(fig, 360)
    st.caption("flat = fact_sales_flat (TEXTFILE, no partitions, no buckets) · optimized = "
               "fact_sales (ORC, partitioned by year/month, 8 buckets on customer_id). "
               "Q1 monthly revenue · Q2 single-month filter · Q3 customer aggregation · Q4 bucketed join.")

    with st.container(border=True):
        values = [v for v in ("runtime_s", "rows_scanned", "input_mb") if v in bench]
        wide = bench.pivot_table(index=["query_id", "query_name"], columns="variant",
                                 values=values, aggfunc="first")
        wide.columns = [f"{a}_{b}" for a, b in wide.columns]
        wide = wide.reset_index()
        summary = pd.DataFrame({
            "query": wide["query_id"] + " " + wide["query_name"],
            "flat s": wide["runtime_s_flat"],
            "optimized s": wide["runtime_s_optimized"],
            "speed-up": (wide["runtime_s_flat"] / wide["runtime_s_optimized"]).round(2),
            "rows scanned flat": wide["rows_scanned_flat"],
            "rows scanned opt.": wide["rows_scanned_optimized"],
            "fewer rows": 1 - wide["rows_scanned_optimized"] / wide["rows_scanned_flat"],
        })
        if "input_mb_flat" in wide:
            summary["MB read flat"] = wide["input_mb_flat"]
            summary["MB read opt."] = wide["input_mb_optimized"]
            summary["fewer bytes"] = 1 - wide["input_mb_optimized"] / wide["input_mb_flat"]
        st.markdown("**Summary**")
        pct = st.column_config.NumberColumn(format="percent")
        st.dataframe(summary, hide_index=True, width="stretch",
                     column_config={"fewer rows": pct, "fewer bytes": pct,
                                    "speed-up": st.column_config.NumberColumn(format="%.2f×")})
        for _, row in bench.iterrows():
            with st.expander(f"EXPLAIN · {row['query_id']} {row['query_name']} · {row['variant']} "
                             f"({row['join_type']})"):
                st.markdown(row["description"])
                st.code(row["sql"], language="sql")
                st.code(row["explain"], language="text")

    left, right = st.columns([3, 2])
    with left.container(border=True):
        dq, _ = get("dq_report", mode)
        st.markdown("**Data-quality report** (`dq_report`)")
        st.dataframe(dq, hide_index=True, width="stretch")
        gates = dq[dq["severity"] == "GATE"]
        ok = (gates["status"] == "PASS").all()
        st.markdown(f'<span class="badge">{"✅ all" if ok else "❌ not all"} {len(gates)} '
                    f'warehouse gates pass</span>', unsafe_allow_html=True)
    with right.container(border=True):
        summary = data.read_csv("warehouse_summary")
        st.markdown("**Warehouse row counts**")
        st.dataframe(summary, hide_index=True, width="stretch")


RENDER = dict(zip(PAGES, [page_overview, page_products, page_customers, page_benchmark]))


# ------------------------------------------------------------------------------ layout
def main() -> None:
    with st.sidebar:
        st.markdown("### 📊 Retail Sales DWH")
        page = st.radio("Page", PAGES, label_visibility="collapsed")
        st.divider()
        trend = data.read_csv("q1_sales_trend")
        years = sorted(trend["year"].astype(int).unique())
        regions = sorted(trend["region"].unique())
        categories = sorted(trend["category"].unique())
        # an empty selection means "all"
        f = {
            "years": st.multiselect("Year", years, placeholder="All years"),
            "regions": st.multiselect("Region", regions, placeholder="All regions"),
            "categories": st.multiselect("Category", categories, placeholder="All categories"),
        }
        st.divider()
        source = st.selectbox("Data source", ["Auto (live Hive, CSV fallback)", "CSV snapshot"])
        animate = st.toggle("Animations", value=True,
                            help="Floating orbs and card tilt. Also off when your OS asks for reduced motion.")
        if st.button("Refresh data"):
            get.clear()

    st.markdown(theme.BASE_CSS, unsafe_allow_html=True)
    if not animate:
        st.markdown(theme.NO_MOTION_CSS, unsafe_allow_html=True)

    mode = "csv" if source == "CSV snapshot" else "auto"
    _, src = get("q1_sales_trend", mode)
    badge = "live Hive · retail_dw" if src == "hive" else "CSV snapshot · outputs/"
    st.markdown(f'<div class="hero"><h1>{page}</h1><p>Online Retail II (UCI), Dec 2009 – Dec 2011 · '
                f'Hive 3.1.3 star schema &nbsp;<span class="badge">{badge}</span></p></div>',
                unsafe_allow_html=True)
    RENDER[page](f, mode)
    st.caption("Category, list price / discount, store and region are derived fields (see "
               "docs/data_dictionary.md); all other values come from the source data.")


main()
