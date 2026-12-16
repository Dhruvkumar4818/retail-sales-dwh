-- Q3 Store (country web store) and region performance, with each store's share of its region.
SELECT year, region, store_name, country, category, revenue, units, order_lines, invoices,
       avg_discount_pct,
       ROUND(revenue / SUM(revenue) OVER (PARTITION BY year, region, category), 4) AS share_of_region
FROM (
  SELECT year, region, store_name, country, category,
         ROUND(SUM(net_amount), 2)        AS revenue,
         SUM(quantity)                    AS units,
         COUNT(*)                         AS order_lines,
         COUNT(DISTINCT invoice_no)       AS invoices,
         ROUND(AVG(discount_pct), 4)      AS avg_discount_pct
  FROM mart_sales
  GROUP BY year, region, store_name, country, category
) s
ORDER BY year, region, revenue DESC
