-- Q2 Top 20 products per year, region and category, ranked by revenue (RANK window).
SELECT year, region, category, stock_code, description, revenue, units, order_lines,
       revenue_rank
FROM (
  SELECT year, region, category, stock_code, description,
         ROUND(SUM(net_amount), 2) AS revenue,
         SUM(quantity)             AS units,
         COUNT(*)                  AS order_lines,
         RANK() OVER (PARTITION BY year, region, category
                      ORDER BY SUM(net_amount) DESC) AS revenue_rank
  FROM mart_sales
  GROUP BY year, region, category, stock_code, description
) ranked
WHERE revenue_rank <= 20
ORDER BY year, region, category, revenue_rank
