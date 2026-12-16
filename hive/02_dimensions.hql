-- 02 Dimensions (ORC). dim_customer is bucketed on customer_id like fact_sales, so the two can
-- be joined bucket-by-bucket (sort-merge bucket join) in the benchmark.
USE retail_dw;
SET hive.enforce.bucketing=true;
SET hive.enforce.sorting=true;

DROP TABLE IF EXISTS dim_store;
CREATE TABLE dim_store (
  store_id   INT,
  store_name STRING,
  country    STRING,
  region     STRING,
  store_type STRING
) STORED AS ORC;
INSERT OVERWRITE TABLE dim_store
SELECT store_id, store_name, country, region, 'Online (derived from country)' FROM stg_stores;

DROP TABLE IF EXISTS dim_product;
CREATE TABLE dim_product (
  product_id     INT,
  stock_code     STRING,
  description    STRING,
  category       STRING,
  list_price     DECIMAL(10,2),
  is_merchandise BOOLEAN
) STORED AS ORC;
INSERT OVERWRITE TABLE dim_product
SELECT product_id, stock_code, description, category, list_price, is_merchandise FROM stg_products;

DROP TABLE IF EXISTS dim_date;
CREATE TABLE dim_date (
  date_key     INT,
  full_date    DATE,
  year         INT,
  quarter      INT,
  month        INT,
  month_name   STRING,
  day_of_month INT,
  day_of_week  INT,
  day_name     STRING,
  week_of_year INT,
  is_weekend   BOOLEAN
) STORED AS ORC;
INSERT OVERWRITE TABLE dim_date
SELECT date_key, CAST(full_date AS DATE), year, quarter, month, month_name, day_of_month,
       day_of_week, day_name, week_of_year, is_weekend
FROM stg_calendar;

-- Customers come from the sales lines. Their home country is the country of most of their
-- lines; lines without a Customer ID map to the "unknown / guest" member customer_id = 0.
DROP TABLE IF EXISTS dim_customer;
CREATE TABLE dim_customer (
  customer_id      INT,
  customer_type    STRING,
  country          STRING,
  region           STRING,
  first_order_date DATE,
  last_order_date  DATE
)
CLUSTERED BY (customer_id) SORTED BY (customer_id) INTO 8 BUCKETS
STORED AS ORC;
INSERT OVERWRITE TABLE dim_customer
SELECT c.customer_id, c.customer_type, c.country, COALESCE(st.region, 'Unknown'),
       c.first_order_date, c.last_order_date
FROM (
  SELECT k.customer_id, 'Registered' AS customer_type, k.country,
         k.first_order_date, k.last_order_date
  FROM (
    SELECT customer_id, country,
           ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY lines DESC, country) AS rn,
           MIN(first_ts) OVER (PARTITION BY customer_id) AS first_order_date,
           MAX(last_ts)  OVER (PARTITION BY customer_id) AS last_order_date
    FROM (
      SELECT customer_id, country, COUNT(*) AS lines,
             MIN(CAST(SUBSTR(invoice_ts, 1, 10) AS DATE)) AS first_ts,
             MAX(CAST(SUBSTR(invoice_ts, 1, 10) AS DATE)) AS last_ts
      FROM stg_sales
      WHERE customer_id IS NOT NULL
      GROUP BY customer_id, country
    ) per_country
  ) k
  WHERE k.rn = 1
  UNION ALL
  SELECT 0, 'Guest (no Customer ID)', 'Unknown', CAST(NULL AS DATE), CAST(NULL AS DATE)
  FROM stg_stores WHERE store_id = 1
) c
LEFT OUTER JOIN stg_stores st ON c.country = st.country;
