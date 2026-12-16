-- Q1 Monthly sales trend by region and category (dashboard: Sales Overview).
SELECT year,
       month,
       CONCAT(CAST(year AS STRING), '-', LPAD(CAST(month AS STRING), 2, '0')) AS year_month,
       region,
       category,
       ROUND(SUM(net_amount), 2)      AS revenue,
       ROUND(SUM(discount_amount), 2) AS discount_amount,
       SUM(quantity)                  AS units,
       COUNT(*)                       AS order_lines,
       COUNT(DISTINCT invoice_no)     AS invoices
FROM mart_sales
GROUP BY year, month, region, category
ORDER BY year, month, region, category
