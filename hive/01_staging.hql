-- 01 Staging: external tables over the pipe-delimited files written by scripts/prepare_data.py.
-- Dropping these tables never deletes the files (EXTERNAL).
CREATE DATABASE IF NOT EXISTS retail_dw;
USE retail_dw;

DROP TABLE IF EXISTS stg_sales;
CREATE EXTERNAL TABLE stg_sales (
  row_id      BIGINT,
  invoice     STRING,
  stock_code  STRING,
  description STRING,
  quantity    INT,
  invoice_ts  STRING,
  price       DECIMAL(10,2),
  customer_id INT,
  country     STRING
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY '|'
STORED AS TEXTFILE
LOCATION '${STAGING_DIR}/sales';

DROP TABLE IF EXISTS stg_products;
CREATE EXTERNAL TABLE stg_products (
  product_id     INT,
  stock_code     STRING,
  description    STRING,
  category       STRING,
  list_price     DECIMAL(10,2),
  is_merchandise BOOLEAN
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY '|'
STORED AS TEXTFILE
LOCATION '${STAGING_DIR}/products';

DROP TABLE IF EXISTS stg_stores;
CREATE EXTERNAL TABLE stg_stores (
  store_id   INT,
  store_name STRING,
  country    STRING,
  region     STRING
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY '|'
STORED AS TEXTFILE
LOCATION '${STAGING_DIR}/stores';

DROP TABLE IF EXISTS stg_calendar;
CREATE EXTERNAL TABLE stg_calendar (
  date_key     INT,
  full_date    STRING,
  year         INT,
  quarter      INT,
  month        INT,
  month_name   STRING,
  day_of_month INT,
  day_of_week  INT,
  day_name     STRING,
  week_of_year INT,
  is_weekend   BOOLEAN
)
ROW FORMAT DELIMITED FIELDS TERMINATED BY '|'
STORED AS TEXTFILE
LOCATION '${STAGING_DIR}/calendar';
