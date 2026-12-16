-- 04 Mart: one wide, analysis-ready view over the star schema. All 6 analytics queries
-- (sql/analytics/*.sql) read only from this view.
USE retail_dw;

DROP VIEW IF EXISTS mart_sales;
CREATE VIEW mart_sales AS
SELECT f.sales_id,
       f.invoice_no,
       d.full_date,
       f.year,
       f.month,
       d.quarter,
       d.month_name,
       d.day_name,
       d.is_weekend,
       f.customer_id,
       c.customer_type,
       c.country        AS customer_country,
       c.region         AS customer_region,
       p.stock_code,
       p.description,
       p.category,
       s.store_id,
       s.store_name,
       s.country,
       s.region,
       f.quantity,
       f.unit_price,
       f.list_price,
       f.discount_pct,
       CASE WHEN f.discount_pct < 0.005 THEN 'None'
            WHEN f.discount_pct < 0.05  THEN '01-04'
            WHEN f.discount_pct < 0.10  THEN '05-09'
            WHEN f.discount_pct < 0.25  THEN '10-24'
            ELSE '25+' END AS discount_band,
       f.gross_amount,
       f.gross_amount - f.net_amount AS discount_amount,
       f.net_amount
FROM fact_sales f
JOIN dim_date     d ON f.date_key = d.date_key
JOIN dim_customer c ON f.customer_id = c.customer_id
JOIN dim_product  p ON f.product_id = p.product_id
JOIN dim_store    s ON f.store_id = s.store_id;
