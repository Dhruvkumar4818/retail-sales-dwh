# Data dictionary

Database: `retail_dw` (Hive 3.1.3). Source: UCI **Online Retail II** (`online_retail_II.csv`,
1,067,371 invoice lines, 2009-12-01 → 2011-12-09, a UK online gift wholesaler).

**Field origin** column: **source** = taken from the CSV (only re-formatted);
**derived** = computed deterministically by `scripts/prepare_data.py` or the HiveQL because the
source has no such field. No random/synthetic values are used anywhere.

| Derived field | Rule |
|---|---|
| `category` | Keyword rules on the product description → 10 merchandise categories (first matching rule wins, otherwise *Gifts & Other*). Postage/fees/manual codes → *Non-merchandise* (excluded from the fact). |
| `list_price` | The most frequent unit price of the product over all valid sales lines (its "shelf" price). |
| `discount_pct` | `max(0, 1 − unit_price / list_price)`: how far below its usual price the line was sold (wholesale/volume pricing). |
| `discount_band` | `None` (0 %), `01-04`, `05-09`, `10-24`, `25+` (% below list price). |
| store | One online store per customer country (`<Country> Online`); the source is a single web shop, so "store" = country storefront. |
| `region` | Country grouped into 5 regions: UK & Ireland, Western Europe, Northern Europe, Southern & Eastern Europe, Rest of World. |
| customer country | The country of most of the customer's lines. |
| customer 0 | "Guest (no Customer ID)": all lines without a Customer ID. |

## Staging (EXTERNAL, pipe-delimited text over `data/staging/`)

### stg_sales — one row per source row (row count = source)
| Column | Type | Origin | Description |
|---|---|---|---|
| row_id | BIGINT | derived | Source line number (1..N), unique |
| invoice | STRING | source | Invoice number; `C…` = cancellation |
| stock_code | STRING | source | Product code (upper-cased) |
| description | STRING | source | Product description (upper-cased, trimmed) |
| quantity | INT | source | Units; negative for returns/cancellations |
| invoice_ts | STRING | source | `yyyy-MM-dd HH:mm:ss` |
| price | DECIMAL(10,2) | source | Unit price in GBP |
| customer_id | INT | source | Customer ID, NULL for guest lines |
| country | STRING | source | Customer country |

### stg_products, stg_stores, stg_calendar
Reference files produced by `prepare_data.py` with the columns of `dim_product`, `dim_store`
(without `store_type`) and `dim_date` below.

## Dimensions (ORC)

### dim_customer — CLUSTERED BY (customer_id) SORTED BY (customer_id) INTO 8 BUCKETS
| Column | Type | Origin | Description |
|---|---|---|---|
| customer_id | INT | source | Natural key; 0 = guest / unknown |
| customer_type | STRING | derived | `Registered` or `Guest (no Customer ID)` |
| country | STRING | derived | Country of most of the customer's lines |
| region | STRING | derived | Region of that country |
| first_order_date | DATE | derived | First invoice date |
| last_order_date | DATE | derived | Last invoice date |

### dim_product
| Column | Type | Origin | Description |
|---|---|---|---|
| product_id | INT | derived | Surrogate key (sorted stock codes) |
| stock_code | STRING | source | Natural key |
| description | STRING | source | Most frequent description of the code |
| category | STRING | derived | Keyword category (see above) |
| list_price | DECIMAL(10,2) | derived | Most frequent unit price |
| is_merchandise | BOOLEAN | derived | False for postage, fees, manual adjustments |

### dim_store
| Column | Type | Origin | Description |
|---|---|---|---|
| store_id | INT | derived | Surrogate key |
| store_name | STRING | derived | `<Country> Online` |
| country | STRING | source | Country |
| region | STRING | derived | One of 5 regions |
| store_type | STRING | derived | `Online (derived from country)` |

### dim_date
| Column | Type | Description |
|---|---|---|
| date_key | INT | `yyyyMMdd` |
| full_date | DATE | Calendar date |
| year, quarter, month | INT | |
| month_name, day_name | STRING | e.g. `November`, `Monday` |
| day_of_month, day_of_week, week_of_year | INT | day_of_week 1 = Monday |
| is_weekend | BOOLEAN | Saturday/Sunday |

## Facts

### fact_sales — ORC (ZLIB), PARTITIONED BY (year, month), CLUSTERED BY (customer_id) SORTED BY (customer_id) INTO 8 BUCKETS
Grain: one cleaned sales line. Cleaning: cancellations, quantity ≤ 0, price ≤ 0,
non-merchandise codes and exact duplicate lines are removed (counts in `dq_report`).

| Column | Type | Origin | Description |
|---|---|---|---|
| sales_id | BIGINT | derived | = `stg_sales.row_id` of the line |
| invoice_no | STRING | source | Invoice number |
| date_key | INT | derived | FK → dim_date |
| customer_id | INT | source | FK → dim_customer (0 = guest) |
| product_id | INT | derived | FK → dim_product |
| store_id | INT | derived | FK → dim_store |
| quantity | INT | source | Units |
| unit_price | DECIMAL(10,2) | source | Price paid per unit |
| list_price | DECIMAL(10,2) | derived | Product list price |
| discount_pct | DECIMAL(6,4) | derived | Share below list price |
| gross_amount | DECIMAL(14,2) | derived | quantity × max(list_price, unit_price) |
| net_amount | DECIMAL(14,2) | source-based | quantity × unit_price (revenue) |
| year, month | INT | derived | Partition columns from the invoice date |

### fact_sales_flat — TEXTFILE, not partitioned, not bucketed
Same rows and columns as `fact_sales` (`year`, `month` as ordinary columns). The unoptimised
baseline for the benchmark. `dim_customer_flat` (TEXTFILE, unbucketed copy of `dim_customer`) is
its join partner in benchmark Q4.

### int_sales_clean — ORC
Intermediate cleaned lines; both fact tables are loaded from it so they always match.

## Mart

### mart_sales (VIEW)
`fact_sales` joined to all four dimensions. Columns: sales_id, invoice_no, full_date, year,
month, quarter, month_name, day_name, is_weekend, customer_id, customer_type,
customer_country, customer_region, stock_code, description, category, store_id, store_name,
country, region, quantity, unit_price, list_price, discount_pct, discount_band, gross_amount,
discount_amount (= gross − net), net_amount.

## Data quality

### dq_report — ORC
| Column | Type | Description |
|---|---|---|
| check_id | INT | 1–7 staging, 10–30 warehouse |
| check_name | STRING | What is checked |
| layer | STRING | `staging` or `warehouse` |
| table_name | STRING | Checked table |
| severity | STRING | `INFO` = raw issue that cleaning removes; `GATE` = must be 0 |
| issue_count | BIGINT | Number of offending rows |
| status | STRING | `INFO`, `PASS` or `FAIL` |
| checked_at | TIMESTAMP | Run time |

## Exports (`outputs/`)
| File | Content |
|---|---|
| q1_sales_trend.csv | Revenue, discount, units, lines, invoices per year-month × region × category |
| q2_top_products.csv | Top 20 products per year × region × category (RANK) |
| q3_store_region.csv | Store/region revenue, share of region (window SUM) |
| q4_rfm.csv | RFM per registered customer, NTILE(5) scores and segment |
| q5_discount_impact.csv | Lines, units, revenue per discount band |
| q6_running_total.csv | Monthly revenue, running total (SUM OVER), MoM change (LAG), 3-month moving average |
| benchmark.csv | 4 queries × flat/optimized: runtime, rows scanned, join type, SQL, EXPLAIN |
| explain/*.txt | EXPLAIN plans as text |
| dq_report.csv, warehouse_summary.csv | DQ results and table row counts |
