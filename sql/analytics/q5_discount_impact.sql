-- Q5 Discount impact: how the price paid vs the product's list price relates to basket size.
-- discount_band: 'None' = paid list price or more; '01-04' .. '25+' = % below list price.
SELECT year, region, category, discount_band,
       COUNT(*)                         AS order_lines,
       SUM(quantity)                    AS units,
       ROUND(AVG(quantity), 2)          AS avg_units_per_line,
       ROUND(SUM(net_amount), 2)        AS revenue,
       ROUND(SUM(discount_amount), 2)   AS discount_amount,
       ROUND(AVG(discount_pct), 4)      AS avg_discount_pct
FROM mart_sales
GROUP BY year, region, category, discount_band
ORDER BY year, region, category, discount_band
