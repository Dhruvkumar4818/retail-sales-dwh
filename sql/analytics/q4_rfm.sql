-- Q4 RFM segmentation of registered customers with NTILE(5) scores.
-- Recency is measured against the day after the last invoice in the data (2011-12-10).
SELECT customer_id, customer_country AS country, customer_region AS region,
       last_year, recency_days, frequency, monetary,
       r_score, f_score, m_score,
       CONCAT(CAST(r_score AS STRING), CAST(f_score AS STRING), CAST(m_score AS STRING)) AS rfm_code,
       CASE WHEN r_score >= 4 AND f_score >= 4 AND m_score >= 4 THEN 'Champions'
            WHEN r_score >= 3 AND f_score >= 3                  THEN 'Loyal'
            WHEN r_score >= 4 AND f_score <= 2                  THEN 'New / Promising'
            WHEN r_score <= 2 AND f_score >= 3                  THEN 'At Risk'
            WHEN r_score <= 2 AND f_score <= 2                  THEN 'Hibernating'
            ELSE 'Needs Attention' END AS rfm_segment
FROM (
  SELECT customer_id, customer_country, customer_region, last_year, recency_days,
         frequency, monetary,
         NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
         NTILE(5) OVER (ORDER BY frequency ASC)     AS f_score,
         NTILE(5) OVER (ORDER BY monetary ASC)      AS m_score
  FROM (
    SELECT customer_id, customer_country, customer_region,
           YEAR(MAX(full_date))                              AS last_year,
           DATEDIFF('2011-12-10', MAX(full_date))            AS recency_days,
           COUNT(DISTINCT invoice_no)                        AS frequency,
           ROUND(SUM(net_amount), 2)                         AS monetary
    FROM mart_sales
    WHERE customer_id <> 0
    GROUP BY customer_id, customer_country, customer_region
  ) base
) scored
ORDER BY monetary DESC
