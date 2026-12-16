-- 03 Fact tables.
--   int_sales_clean   cleaned, de-duplicated sales lines (one shared source for both facts)
--   fact_sales        ORC, PARTITIONED BY (year, month), CLUSTERED BY customer_id INTO 8 BUCKETS
--   fact_sales_flat   unoptimised baseline: same rows, TEXTFILE, no partitions, no buckets
USE retail_dw;
SET hive.enforce.bucketing=true;
SET hive.enforce.sorting=true;
SET hive.exec.dynamic.partition=true;
SET hive.exec.dynamic.partition.mode=nonstrict;

-- Cleaning rules (counts of every rule are reported in dq_report):
--   drop cancellations (invoice 'C...'), quantity <= 0, price <= 0, non-merchandise codes
--   (postage, fees, manual adjustments) and exact duplicate source lines (keep the first).
DROP TABLE IF EXISTS int_sales_clean;
CREATE TABLE int_sales_clean STORED AS ORC AS
SELECT s.row_id                                  AS sales_id,
       s.invoice                                 AS invoice_no,
       CAST(DATE_FORMAT(s.ts, 'yyyyMMdd') AS INT) AS date_key,
       COALESCE(s.customer_id, 0)                AS customer_id,
       p.product_id,
       st.store_id,
       s.quantity,
       s.price                                   AS unit_price,
       p.list_price,
       CAST(ROUND(GREATEST(1 - s.price / p.list_price, 0), 4) AS DECIMAL(6,4)) AS discount_pct,
       CAST(ROUND(s.quantity * GREATEST(p.list_price, s.price), 2) AS DECIMAL(14,2)) AS gross_amount,
       CAST(ROUND(s.quantity * s.price, 2) AS DECIMAL(14,2)) AS net_amount,
       YEAR(s.ts)                                AS year,
       MONTH(s.ts)                               AS month
FROM (
  SELECT x.*, CAST(x.invoice_ts AS TIMESTAMP) AS ts,
         ROW_NUMBER() OVER (PARTITION BY x.invoice, x.stock_code, x.description, x.quantity,
                                         x.invoice_ts, x.price, x.customer_id, x.country
                            ORDER BY x.row_id) AS dup_rank
  FROM stg_sales x
) s
JOIN dim_product p ON s.stock_code = p.stock_code
JOIN dim_store  st ON s.country = st.country
WHERE s.dup_rank = 1
  AND s.invoice NOT LIKE 'C%'
  AND s.quantity > 0
  AND s.price > 0
  AND p.is_merchandise = true;

DROP TABLE IF EXISTS fact_sales;
CREATE TABLE fact_sales (
  sales_id        BIGINT,
  invoice_no      STRING,
  date_key        INT,
  customer_id     INT,
  product_id      INT,
  store_id        INT,
  quantity        INT,
  unit_price      DECIMAL(10,2),
  list_price      DECIMAL(10,2),
  discount_pct    DECIMAL(6,4),
  gross_amount    DECIMAL(14,2),
  net_amount      DECIMAL(14,2)
)
PARTITIONED BY (year INT, month INT)
CLUSTERED BY (customer_id) SORTED BY (customer_id) INTO 8 BUCKETS
STORED AS ORC
TBLPROPERTIES ('orc.compress'='ZLIB');

INSERT OVERWRITE TABLE fact_sales PARTITION (year, month)
SELECT sales_id, invoice_no, date_key, customer_id, product_id, store_id, quantity,
       unit_price, list_price, discount_pct, gross_amount, net_amount, year, month
FROM int_sales_clean;

DROP TABLE IF EXISTS fact_sales_flat;
CREATE TABLE fact_sales_flat (
  sales_id        BIGINT,
  invoice_no      STRING,
  date_key        INT,
  customer_id     INT,
  product_id      INT,
  store_id        INT,
  quantity        INT,
  unit_price      DECIMAL(10,2),
  list_price      DECIMAL(10,2),
  discount_pct    DECIMAL(6,4),
  gross_amount    DECIMAL(14,2),
  net_amount      DECIMAL(14,2),
  year            INT,
  month           INT
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY '|'
STORED AS TEXTFILE;

INSERT OVERWRITE TABLE fact_sales_flat
SELECT sales_id, invoice_no, date_key, customer_id, product_id, store_id, quantity,
       unit_price, list_price, discount_pct, gross_amount, net_amount, year, month
FROM int_sales_clean;
