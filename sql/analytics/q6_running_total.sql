-- Q6 Running revenue total and month-over-month growth (SUM OVER / LAG window functions),
-- per region and category, restarting every year.
SELECT year, month, year_month, region, category, revenue,
       ROUND(SUM(revenue) OVER (PARTITION BY year, region, category ORDER BY month
                                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW), 2) AS running_revenue,
       ROUND(revenue - LAG(revenue) OVER (PARTITION BY region, category ORDER BY year, month), 2)
         AS mom_change,
       ROUND(AVG(revenue) OVER (PARTITION BY region, category ORDER BY year, month
                                ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 2) AS moving_avg_3m
FROM (
  SELECT year, month,
         CONCAT(CAST(year AS STRING), '-', LPAD(CAST(month AS STRING), 2, '0')) AS year_month,
         region, category, ROUND(SUM(net_amount), 2) AS revenue
  FROM mart_sales
  GROUP BY year, month, region, category
) m
ORDER BY region, category, year, month
