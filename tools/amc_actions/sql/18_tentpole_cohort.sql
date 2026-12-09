-- =====================================================================
-- 18 Tentpole Cohort (v1) - Sponsored Ads instances
-- Question: do shoppers won new-to-brand during an event come back like
-- shoppers won on a normal day?
-- Cohort = date of the shopper's first ad-attributed NTB purchase.
-- EDIT the event dates in ev_dates (US 2025-26 below).
-- Levels: cohort        customers, first-order value, repeat within 30/60/90/180 days
--         cohort_month  same, by calendar month of acquisition (baseline curve)
-- Window: 12-13 months, so the oldest cohorts have follow-up time.
-- =====================================================================
WITH
ntb AS (
  SELECT user_id, MIN(conversion_event_dt_utc) AS acq_dt
  FROM amazon_attributed_events_by_conversion_time
  WHERE new_to_brand_purchases > 0 AND user_id IS NOT NULL
  GROUP BY 1
),
orders AS (
  SELECT user_id, event_dt_utc AS dt, total_product_sales AS sales
  FROM conversions
  WHERE event_subtype = 'order' AND user_id IS NOT NULL
),
win_end AS (SELECT MAX(dt) AS end_dt FROM orders),
coh AS (
  SELECT n.user_id, n.acq_dt,
    CASE
      WHEN n.acq_dt >= CAST('2025-11-28' AS TIMESTAMP) AND n.acq_dt < CAST('2025-12-02' AS TIMESTAMP) THEN 'bfcm_2025'
      WHEN n.acq_dt >= CAST('2026-06-23' AS TIMESTAMP) AND n.acq_dt < CAST('2026-06-27' AS TIMESTAMP) THEN 'prime_day_2026'
      WHEN n.acq_dt >= CAST('2026-10-06' AS TIMESTAMP) AND n.acq_dt < CAST('2026-10-08' AS TIMESTAMP) THEN 'pbdd_2026'
      WHEN n.acq_dt >= CAST('2026-11-27' AS TIMESTAMP) AND n.acq_dt < CAST('2026-12-01' AS TIMESTAMP) THEN 'bfcm_2026'
      ELSE 'baseline'
    END AS cohort,
    EXTRACT(YEAR FROM n.acq_dt) * 100 + EXTRACT(MONTH FROM n.acq_dt) AS acq_month,
    SECONDS_BETWEEN(n.acq_dt, w.end_dt) / 86400 AS days_observed
  FROM ntb n CROSS JOIN win_end w
),
uo AS (
  SELECT c.user_id, c.cohort, c.acq_month, c.days_observed,
    SUM(IF(SECONDS_BETWEEN(c.acq_dt, o.dt) < 3600, o.sales, 0))                          AS first_sales,
    MAX(IF(SECONDS_BETWEEN(c.acq_dt, o.dt) >= 86400 AND SECONDS_BETWEEN(c.acq_dt, o.dt) <= 86400 * 30, 1, 0))  AS r30,
    MAX(IF(SECONDS_BETWEEN(c.acq_dt, o.dt) >= 86400 AND SECONDS_BETWEEN(c.acq_dt, o.dt) <= 86400 * 60, 1, 0))  AS r60,
    MAX(IF(SECONDS_BETWEEN(c.acq_dt, o.dt) >= 86400 AND SECONDS_BETWEEN(c.acq_dt, o.dt) <= 86400 * 90, 1, 0))  AS r90,
    MAX(IF(SECONDS_BETWEEN(c.acq_dt, o.dt) >= 86400 AND SECONDS_BETWEEN(c.acq_dt, o.dt) <= 86400 * 180, 1, 0)) AS r180,
    SUM(IF(SECONDS_BETWEEN(c.acq_dt, o.dt) >= 86400 AND SECONDS_BETWEEN(c.acq_dt, o.dt) <= 86400 * 90, o.sales, 0)) AS sales_d1_90
  FROM coh c LEFT JOIN orders o ON c.user_id = o.user_id AND o.dt >= c.acq_dt
  GROUP BY 1, 2, 3, 4
)

SELECT 'cohort' AS view_level, cohort AS dim_1, CAST(NULL AS VARCHAR) AS dim_2,
  COUNT(DISTINCT user_id) AS customers,
  MIN(days_observed) AS min_days_observed,
  AVG(first_sales) AS avg_first_order_sales,
  SUM(r30) AS repeat_30d, SUM(r60) AS repeat_60d, SUM(r90) AS repeat_90d, SUM(r180) AS repeat_180d,
  SUM(sales_d1_90) AS repeat_sales_90d
FROM uo GROUP BY cohort
UNION ALL
SELECT 'cohort_month', CAST(acq_month AS VARCHAR), cohort,
  COUNT(DISTINCT user_id), MIN(days_observed), AVG(first_sales),
  SUM(r30), SUM(r60), SUM(r90), SUM(r180), SUM(sales_d1_90)
FROM uo GROUP BY acq_month, cohort
-- =====================================================================
-- NOTES
-- 1. Compare cohorts only at a horizon every one of them has reached:
--    min_days_observed tells you which repeat_Nd columns are complete.
--    bfcm_2026 has days, not months - it is the audience to build, not a
--    cohort to judge yet.
-- 2. 'conversions' sees repeat orders only from shoppers our ads reached
--    in the 28 days before that order. Repeat rates are a floor.
-- 3. Event cohorts buy on discount, so first-order value is lower by
--    design. Judge them on repeat rate and repeat sales, not first order.
-- =====================================================================
