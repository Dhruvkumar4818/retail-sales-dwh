# Hive-Based Retail Sales Data Warehouse with Partitioning & Bucketing

A retail sales data warehouse on **Apache Hive 3.1.3** built from the real
**UCI Online Retail II** dataset (1,067,371 invoice lines, Dec 2009 – Dec 2011). Text staging →
ORC star schema → a partitioned and bucketed fact table, with a benchmark against a flat
baseline, a data-quality report, 6 window-function analytics queries and a Streamlit dashboard.

- **GitHub:** https://github.com/Dhruvkumar4818/retail-sales-dwh
- **Website on GitHub Pages (runs in your browser, no server):** https://dhruvkumar4818.github.io/retail-sales-dwh/ (Streamlit + Pyodide via [stlite](https://github.com/whitphx/stlite), same `app/` code and `outputs/*.csv`; first load takes 20-60 s)
- **Live dashboard (Streamlit Community Cloud, CSV snapshot):** https://retail-sales-dwh-ds4vo74jykhyarycmuuiou.streamlit.app (main file `app/dashboard.py`, Python 3.11, reads the committed `outputs/*.csv`)

Tested on **Hive 3.1.3 on Windows 11** (Hadoop 3.2.4 jars, JDK 8, Python 3.11), no Docker,
HiveServer2 in local mode with its own config in `hive_local/`.

## Architecture

```
online_retail_II.csv ──► scripts/prepare_data.py ──► data/staging/*.psv  (+ derived reference data)
                                                          │
                 HiveServer2 (scripts/hive_local.py, local FS + local MapReduce, Derby metastore)
                                                          │
  01_staging.hql   EXTERNAL text tables  stg_sales · stg_products · stg_stores · stg_calendar
  02_dimensions    ORC  dim_customer (8 buckets) · dim_product · dim_store · dim_date
  03_fact          ORC  fact_sales  PARTITIONED BY (year, month) CLUSTERED BY (customer_id) INTO 8 BUCKETS
                   TEXT fact_sales_flat (unoptimised baseline, same rows)
  04_mart          VIEW mart_sales (fact + 4 dimensions)
  05_dq            ORC  dq_report (nulls, negatives, duplicates, orphan keys, reconciliation)
                                                          │
   scripts/benchmark.py ──► outputs/benchmark.csv, outputs/explain/*.txt
   scripts/run_queries.py (sql/analytics/q1..q6.sql) ──► outputs/*.csv
                                                          │
   app/dashboard.py (Streamlit + Plotly): live Hive ──(silent fallback)──► outputs/*.csv
```

## Star schema

```
                 dim_date (date_key)
                        │
 dim_customer ── fact_sales ── dim_product
 (customer_id)   │  grain: one cleaned     (product_id)
 8 buckets       │  sales line
                 │  partitions: year/month
                 │  8 buckets on customer_id
             dim_store (store_id → region)
```

| Table | Rows | Storage |
|---|---:|---|
| stg_sales | 1,067,371 | EXTERNAL text (= source rows) |
| fact_sales | 1,003,417 | ORC, 25 partitions × 8 buckets = 200 files, 10.2 MB |
| fact_sales_flat | 1,003,417 | TEXTFILE, 1 file, 70.5 MB |
| dim_customer | 5,943 | ORC, 8 buckets (5,942 customers + guest 0) |
| dim_product | 5,131 | ORC (4,731 merchandise, 10 categories) |
| dim_store | 43 | ORC (43 country stores, 5 regions) |
| dim_date | 761 | ORC (2009-12-01 → 2011-12-31) |

Column-level details, and which fields are **derived**, are in
[docs/data_dictionary.md](docs/data_dictionary.md).

## Data: real source, clearly labelled derived fields

The source has invoice, stock code, description, quantity, date, price, customer ID and
country, but no category, store, region or discount. These are **derived deterministically**
(no random/synthetic values), and labelled as derived in the data dictionary and on the dashboard:

- **category**: keyword rules on the product description → 10 categories
- **list_price / discount_pct**: the product's most frequent price is its list price; a line sold
  below it gets `discount_pct = 1 − price / list_price`
- **store / region**: the shop is one web store, so each customer country is a "store"
  (43 stores) grouped into 5 regions

Cleaning rules (counted in `dq_report`): cancellations (`C…` invoices), quantity ≤ 0,
price ≤ 0, non-merchandise codes (postage, fees, adjustments) and exact duplicate lines are
removed from the fact; lines without a Customer ID are kept under the guest customer `0`.

`dq_report` after `make load`:

| Check (staging, INFO: found and cleaned) | Rows | | Check (warehouse, GATE: must be 0) | Result |
|---|---:|---|---|---|
| null customer_id (→ guest 0) | 243,007 | | null keys / measures in fact | 0 PASS |
| negative quantity | 22,950 | | quantity ≤ 0, price ≤ 0 in fact | 0 PASS |
| cancelled invoices | 19,494 | | duplicate sales_id / dimension keys (5 checks) | 0 PASS |
| zero or negative price | 6,225 | | orphan customer/product/store/date keys (4 checks) | 0 PASS |
| exact duplicate lines | 34,335 | | fact_sales vs fact_sales_flat row difference | 0 PASS |
| non-merchandise lines | 6,251 | | duplicate staging row_id | 0 PASS |

## Partitioning and bucketing: the reasoning

- **Partition by (year, month)**: nearly every retail question is time-bound (this month, last
  quarter, YoY). Hive turns `WHERE year = 2011 AND month = 11` into reading one directory out of
  25, so the scan shrinks before any data is read. Month granularity gives 25 partitions of about
  40k rows each: enough pruning without the small-file problem daily partitions would cause.
  `year`/`month` are low-cardinality and never updated, so they are good partition keys.
- **Bucket by customer_id into 8 buckets (sorted)**: customer_id is the high-cardinality key
  used for customer aggregations, RFM and the customer join, so it cannot be a partition key.
  Hashing it into 8 files per partition puts all lines of a customer in the same bucket file. With
  `dim_customer` bucketed and sorted the same way, Hive can join bucket *i* to bucket *i*
  (**sort-merge bucket join**) instead of shuffling both tables, and `TABLESAMPLE(BUCKET x OUT OF 8)`
  can sample customers. 8 buckets × 25 partitions = 200 ORC files of about 5k rows each.
- **ORC + ZLIB**: columnar, compressed, with min/max indexes, so a query reads only the
  columns it needs; the flat TEXTFILE baseline has to parse every column of every line.
- **Honest caveat**: guest lines (customer 0, ~23 % of lines) all hash to one bucket, so that
  bucket is skewed. That is a real-data effect worth discussing; a production design would give
  guests surrogate IDs or salt the key.

## Benchmark: flat vs optimized

`make benchmark` runs each query 3 times per variant (median reported) on the same 1,003,417
rows, in one HiveServer2 JVM with the local MapReduce runner. **Rows scanned** = table-scan row
count in EXPLAIN after `ANALYZE TABLE … COMPUTE STATISTICS` (it reflects partition pruning).
**MB read** = size of the files in the partitions/tables listed by `EXPLAIN DEPENDENCY`.

| Query | Flat (text) | Optimized (ORC + partitions + buckets) | Rows scanned flat → opt | MB read flat → opt |
|---|---:|---:|---:|---:|
| Q1 Monthly revenue | 4.19 s | 5.90 s | 1,003,417 → 1,003,417 | 70.5 → 10.2 |
| Q2 Single-month filter (2011-11) | 2.67 s | **1.71 s (1.56×)** | 1,003,417 → **81,727** | 70.5 → **0.8** |
| Q3 Customer aggregation | 5.23 s | 7.87 s | 1,003,417 → 1,003,417 | 70.5 → 10.2 |
| Q4 Bucketed join (fact ⋈ dim_customer) | 11.83 s (shuffle join) | 34.10 s (sort-merge bucket join) | 1,003,417 → 1,003,417 | 70.9 → 10.2 |

**How to read this (the honest version):**

- **What the optimisation clearly wins:** data read. ORC stores the fact in **86 % fewer bytes**
  (10.2 vs 70.5 MB), and partition pruning makes the single-month query read **8 of 200 files,
  92 % fewer rows and 99 % fewer bytes**, which is also the one query that gets faster here.
  EXPLAIN shows the pruned scan (`Num rows: 81727`) and, for Q4, the
  `Sorted Merge Bucket Map Join Operator`, so the bucketed join plan is really used.
- **Why full scans and the bucket join are slower on this laptop:** the local MapReduce runner
  executes map tasks **one at a time in one JVM** (Hive's operators are not safe to run in parallel
  there; we tried `mapreduce.local.map.tasks.maximum=4` and the job fails). 25 partitions × 8
  buckets gives 200 ORC files of ~50 KB, and each costs a file open plus ORC footer read, so on
  1M rows that fixed per-file cost outweighs the smaller reads. The SMB join reads its 200 bucket
  files through `BucketizedHiveInputFormat`, one task per file, so it pays this cost the most, and
  the guest bucket (customer 0, ~23 % of lines) is skewed.
- **On a cluster** those 200 files become 200 parallel tasks, and the 86 to 99 % I/O reduction is
  what dominates as data grows. The SMB join also avoids shuffling the fact table. A 1M-row
  dataset on one JVM is too small for partition + bucket overhead to pay off on full scans. That
  is the small-files trade-off, and it is the main talking point of the benchmark.

Full SQL and EXPLAIN plans: `outputs/benchmark.csv` and `outputs/explain/`.

## Analytics queries (`sql/analytics/`, each a single SELECT on `mart_sales`)

| File | Question | Hive features |
|---|---|---|
| q1_sales_trend.sql | Monthly revenue trend by region/category | GROUP BY, COUNT DISTINCT |
| q2_top_products.sql | Top 20 products per year/region/category | `RANK() OVER (PARTITION BY …)` |
| q3_store_region.sql | Store and region performance, share of region | `SUM() OVER (PARTITION BY …)` |
| q4_rfm.sql | RFM customer segmentation | `NTILE(5) OVER (ORDER BY …)`, CASE segments |
| q5_discount_impact.sql | Do lower prices mean bigger baskets? | CASE bands, AVG |
| q6_running_total.sql | Running total, MoM change, 3-month moving average | `SUM … ROWS UNBOUNDED PRECEDING`, `LAG`, moving `AVG` |

`make queries` exports them to `outputs/*.csv`; the dashboard runs the same files live.

## Dashboard

`make dashboard` → http://localhost:8501. Four pages: **Sales Overview**, **Products and
Stores**, **Customers**, **Optimization Benchmark**; filters for year, region and category.
It queries Hive live when HiveServer2 answers on `localhost:10000` and otherwise falls back
silently to `outputs/*.csv` (that is how it runs on Streamlit Cloud). CSVs are read with
`keep_default_na=False` so labels like `None` stay text, axes with labels like `01-04` are forced
categorical, and legends sit under the plots so they never overlap titles. The look is CSS only
(dark gradient, blurred floating orbs, glass cards with a hover tilt, transparent Plotly
template), with an **Animations** toggle and `prefers-reduced-motion` support.

## Setup (Windows, PowerShell, no Docker)

Prerequisites: Hive 3.1.3, Hadoop 3.2.4 (with `winutils.exe`), JDK 8, Python 3.11, GNU make.
Paths default to `C:\hive\apache-hive-3.1.3-bin.tar\apache-hive-3.1.3-bin`,
`C:\hadoopsetup\hadoop-3.2.4` and `C:\Java\jdk1.8.0_501`. Override them with `HIVE_HOME`,
`HADOOP_HOME` and `JAVA_HOME`.

```powershell
git clone https://github.com/Dhruvkumar4818/retail-sales-dwh.git; cd retail-sales-dwh
```
Put `online_retail_II.csv` (or its zip) in `data/raw/`, then start Hive and build the
warehouse (PowerShell 7: `make up && make load`; Windows PowerShell 5.1 has no `&&`, so use the
single make call below, which does the same in any shell):
```powershell
make up load
```
```powershell
make benchmark queries test
```
```powershell
make dashboard
```
`make up` creates `.venv` (Python 3.11) on first run and starts HiveServer2 with the config in
`hive_local/conf` (embedded Derby metastore, local filesystem, local MapReduce,
`hive.auto.convert.join=false` because map-join child JVMs fail on Windows). It never touches an
existing HDFS/YARN/Derby. `make down` stops it.

`make test` checks: staging rows = source rows, fact_sales = fact_sales_flat, 25 partitions
exist, 8 bucket files per partition, no orphan keys, all DQ gates pass, every export has rows,
and the dashboard starts and renders all 4 pages in CSV fallback (Streamlit `AppTest`, with Hive
pointed at a closed port). It prints a summary table.

## Viva demo script (about 10 minutes)

1. `make up`: show the separate `hive_local/conf/hive-site.xml` (local FS, Derby, map-join off).
2. `make load`: staging external tables → star schema; open `hive/03_fact.hql` and point at
   `PARTITIONED BY` / `CLUSTERED BY … INTO 8 BUCKETS`.
3. In beeline (`.venv\Scripts\python.exe scripts\hive_local.py beeline`):
   `SHOW PARTITIONS retail_dw.fact_sales;` and `DESCRIBE FORMATTED retail_dw.fact_sales;`
   (Num Buckets: 8), then open `hive_local/warehouse/retail_dw.db/fact_sales/year=2011/month=11`
   to show the 8 bucket files.
4. `SELECT * FROM retail_dw.dq_report;`: INFO rows (raw problems found) vs GATE rows (all 0).
5. Dashboard → **Optimization Benchmark**: runtime and rows scanned, then open the EXPLAIN for Q2
   (partition pruning) and Q4 (Sorted Merge Bucket Map Join Operator).
6. Dashboard → **Customers** (RFM with NTILE) and **Sales Overview** (running total window).
7. `make test`: the summary table.

## Changes from the original brief, and why

| Brief | What was built | Why |
|---|---|---|
| Synthetic data: 500k transactions, 5,000 customers, 500 products, 20 stores in 5 regions | Real UCI Online Retail II: 1,067,371 source lines → 1,003,417 fact rows, 5,942 customers, 4,731 merchandise products, 43 country stores in 5 regions, 25 months | You chose the uploaded dataset. No random data is used anywhere |
| Category, store, region, discount fields | **Derived** deterministically (keyword categories, list price = modal price, discount = % below list, store = country) and labelled as derived | The source has no such columns |
| `make up && make load` from PowerShell | `make up load` (also `make up; if ($?) { make load }`); `&&` works in PowerShell 7 | Windows PowerShell 5.1, the one installed, does not support `&&` |
| fact_sales CLUSTERED BY customer_id INTO 8 BUCKETS | Same, plus `SORTED BY (customer_id)`; dim_customer bucketed/sorted the same way | Needed for the sort-merge bucket join in benchmark Q4 |
| Rows scanned per query | From EXPLAIN table-scan statistics after `ANALYZE`, plus an extra **MB read** metric | HiveServer2 in local mode does not return MapReduce counters to the client |
| DQ checks pass | Staging issues are reported as INFO (they are real and get cleaned); the 14 warehouse GATE checks must be 0 and are tested | A real dataset has nulls, returns and duplicates in staging by nature |
| Optimized should be faster | Reported as measured: faster only for the partition-pruned query on this one-JVM setup; the I/O reductions are shown separately | See "How to read this" above: honest numbers rather than tuned ones |
| — | `requirements-dev.txt` (PyHive etc.) next to the minimal `requirements.txt` | Streamlit Cloud only needs streamlit/pandas/plotly |
| — | Q2 keeps the top 20 products per year × region × category | Keeps the export small; the dashboard's combined top 10 is drawn from these lists |
| — | Live dashboard queries take ~1 to 1.5 min each on first load (cached for 1 h); a "CSV snapshot" switch is in the sidebar | Each mart query runs 4 shuffle joins on local MapReduce |

## Repository layout

```
hive/              01–05 HiveQL build scripts
sql/analytics/     q1–q6 analytics SELECTs (shared by exports and dashboard)
scripts/           hive_local.py, prepare_data.py, run_hql.py, benchmark.py, run_queries.py
app/               dashboard.py, data.py (Hive → CSV fallback), theme.py (CSS + Plotly template)
tests/             pytest suite + run_tests.py summary
outputs/           committed CSV snapshot used by the dashboard
hive_local/conf/   project-local Hive/Hadoop config templates
docs/              data_dictionary.md
```

Data: Daqing Chen, *Online Retail II*, UCI Machine Learning Repository, CC BY 4.0.
