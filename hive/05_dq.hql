-- 05 Data quality report.
--   severity INFO: issues found in the raw staging data and removed by the cleaning rules
--   severity GATE: warehouse checks that must be 0 (status FAIL otherwise; `make test` asserts)
USE retail_dw;

DROP TABLE IF EXISTS dq_report;
CREATE TABLE dq_report (
  check_id    INT,
  check_name  STRING,
  layer       STRING,
  table_name  STRING,
  severity    STRING,
  issue_count BIGINT,
  status      STRING,
  checked_at  TIMESTAMP
) STORED AS ORC;

INSERT OVERWRITE TABLE dq_report
SELECT check_id, check_name, layer, table_name, severity, issue_count,
       CASE WHEN severity = 'INFO' THEN 'INFO'
            WHEN issue_count = 0 THEN 'PASS' ELSE 'FAIL' END,
       CURRENT_TIMESTAMP
FROM (
  -- ---------------------------------------------------------------- staging (INFO)
  SELECT 1 AS check_id, 'null customer_id (guest lines -> customer 0)' AS check_name,
         'staging' AS layer, 'stg_sales' AS table_name, 'INFO' AS severity,
         SUM(CASE WHEN customer_id IS NULL THEN 1 ELSE 0 END) AS issue_count
  FROM stg_sales
  UNION ALL
  SELECT 2, 'negative quantity (returns / cancellations)', 'staging', 'stg_sales', 'INFO',
         SUM(CASE WHEN quantity < 0 THEN 1 ELSE 0 END) FROM stg_sales
  UNION ALL
  SELECT 3, 'cancelled invoices (invoice starts with C)', 'staging', 'stg_sales', 'INFO',
         SUM(CASE WHEN invoice LIKE 'C%' THEN 1 ELSE 0 END) FROM stg_sales
  UNION ALL
  SELECT 4, 'zero or negative price', 'staging', 'stg_sales', 'INFO',
         SUM(CASE WHEN price <= 0 THEN 1 ELSE 0 END) FROM stg_sales
  UNION ALL
  -- GROUP BY (not COUNT DISTINCT) because COUNT DISTINCT skips rows with a NULL customer_id
  SELECT 5, 'exact duplicate source lines', 'staging', 'stg_sales', 'INFO', SUM(cnt - 1)
  FROM (SELECT COUNT(*) AS cnt FROM stg_sales
        GROUP BY invoice, stock_code, description, quantity, invoice_ts, price, customer_id,
                 country) g
  UNION ALL
  SELECT 6, 'non-merchandise lines (postage, fees, adjustments)', 'staging', 'stg_sales', 'INFO',
         COUNT(*) FROM stg_sales s JOIN dim_product p ON s.stock_code = p.stock_code
         WHERE p.is_merchandise = false
  UNION ALL
  SELECT 7, 'duplicate row_id', 'staging', 'stg_sales', 'GATE',
         COUNT(*) - COUNT(DISTINCT row_id) FROM stg_sales
  -- ---------------------------------------------------------------- warehouse (GATE)
  UNION ALL
  SELECT 10, 'null keys or measures', 'warehouse', 'fact_sales', 'GATE',
         SUM(CASE WHEN sales_id IS NULL OR date_key IS NULL OR customer_id IS NULL
                    OR product_id IS NULL OR store_id IS NULL OR net_amount IS NULL
                  THEN 1 ELSE 0 END)
  FROM fact_sales
  UNION ALL
  SELECT 11, 'negative or zero quantity', 'warehouse', 'fact_sales', 'GATE',
         SUM(CASE WHEN quantity <= 0 THEN 1 ELSE 0 END) FROM fact_sales
  UNION ALL
  SELECT 12, 'zero or negative unit price', 'warehouse', 'fact_sales', 'GATE',
         SUM(CASE WHEN unit_price <= 0 THEN 1 ELSE 0 END) FROM fact_sales
  UNION ALL
  SELECT 13, 'duplicate sales_id', 'warehouse', 'fact_sales', 'GATE',
         COUNT(*) - COUNT(DISTINCT sales_id) FROM fact_sales
  UNION ALL
  SELECT 14, 'duplicate customer_id', 'warehouse', 'dim_customer', 'GATE',
         COUNT(*) - COUNT(DISTINCT customer_id) FROM dim_customer
  UNION ALL
  SELECT 15, 'duplicate product_id', 'warehouse', 'dim_product', 'GATE',
         COUNT(*) - COUNT(DISTINCT product_id) FROM dim_product
  UNION ALL
  SELECT 16, 'duplicate store_id', 'warehouse', 'dim_store', 'GATE',
         COUNT(*) - COUNT(DISTINCT store_id) FROM dim_store
  UNION ALL
  SELECT 17, 'duplicate date_key', 'warehouse', 'dim_date', 'GATE',
         COUNT(*) - COUNT(DISTINCT date_key) FROM dim_date
  UNION ALL
  SELECT 20, 'orphan customer_id', 'warehouse', 'fact_sales', 'GATE', COUNT(*)
  FROM fact_sales f LEFT OUTER JOIN dim_customer d ON f.customer_id = d.customer_id
  WHERE d.customer_id IS NULL
  UNION ALL
  SELECT 21, 'orphan product_id', 'warehouse', 'fact_sales', 'GATE', COUNT(*)
  FROM fact_sales f LEFT OUTER JOIN dim_product d ON f.product_id = d.product_id
  WHERE d.product_id IS NULL
  UNION ALL
  SELECT 22, 'orphan store_id', 'warehouse', 'fact_sales', 'GATE', COUNT(*)
  FROM fact_sales f LEFT OUTER JOIN dim_store d ON f.store_id = d.store_id
  WHERE d.store_id IS NULL
  UNION ALL
  SELECT 23, 'orphan date_key', 'warehouse', 'fact_sales', 'GATE', COUNT(*)
  FROM fact_sales f LEFT OUTER JOIN dim_date d ON f.date_key = d.date_key
  WHERE d.date_key IS NULL
  UNION ALL
  SELECT 30, 'row count difference fact_sales vs fact_sales_flat', 'warehouse',
         'fact_sales_flat', 'GATE', ABS(a.n - b.n)
  FROM (SELECT COUNT(*) AS n FROM fact_sales) a
  CROSS JOIN (SELECT COUNT(*) AS n FROM fact_sales_flat) b
) checks;
