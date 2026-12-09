-- =====================================================================
-- 11 ASIN Affinity / Next Basket (v1) - Sponsored Ads instances
-- Question: after a shopper buys ASIN A, what do they buy next and when.
-- Levels: asin         buyers per ASIN (the base for every rate)
--         entry_asin   first ASIN bought in the window
--         same_basket  A and B first bought within 1 hour (bought together)
--         next_asin    B first bought more than 1 hour after A (ordered A -> B)
-- Window: 12 months (AMC caps runs at ~400 days).
-- =====================================================================
WITH
ua AS (
  SELECT user_id, tracked_asin AS asin,
         MIN(event_dt_utc)        AS first_dt,
         SUM(conversions)         AS orders,
         SUM(total_product_sales) AS sales
  FROM conversions
  WHERE event_subtype = 'order' AND user_id IS NOT NULL AND tracked_asin IS NOT NULL
  GROUP BY 1, 2
),
uf AS (SELECT user_id, MIN(first_dt) AS entry_dt FROM ua GROUP BY 1),
entry AS (
  SELECT ua.user_id, ua.asin AS entry_asin
  FROM ua JOIN uf ON ua.user_id = uf.user_id AND ua.first_dt = uf.entry_dt
),
pairs AS (
  SELECT a.user_id, a.asin AS asin_a, b.asin AS asin_b,
         SECONDS_BETWEEN(a.first_dt, b.first_dt) AS gap_s,
         b.sales AS sales_b
  FROM ua a JOIN ua b
    ON a.user_id = b.user_id AND a.asin <> b.asin AND a.first_dt <= b.first_dt
)

SELECT 'asin' AS view_level, asin AS dim_1, CAST(NULL AS VARCHAR) AS dim_2,
  COUNT(DISTINCT user_id) AS customers,
  COUNT(DISTINCT CASE WHEN orders >= 2 THEN user_id END) AS repeat_same_asin,
  SUM(sales) AS sales,
  CAST(NULL AS DOUBLE) AS avg_days_to_next,
  CAST(NULL AS BIGINT) AS within_30d, CAST(NULL AS BIGINT) AS d31_90, CAST(NULL AS BIGINT) AS over_90d
FROM ua GROUP BY asin

UNION ALL
SELECT 'entry_asin', entry_asin, CAST(NULL AS VARCHAR),
  COUNT(DISTINCT user_id), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE),
  CAST(NULL AS DOUBLE), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT)
FROM entry GROUP BY entry_asin

UNION ALL
SELECT 'same_basket', asin_a, asin_b,
  COUNT(DISTINCT user_id), CAST(NULL AS BIGINT), SUM(sales_b),
  CAST(NULL AS DOUBLE), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT)
FROM pairs WHERE gap_s <= 3600
GROUP BY asin_a, asin_b

UNION ALL
SELECT 'next_asin', asin_a, asin_b,
  COUNT(DISTINCT user_id), CAST(NULL AS BIGINT), SUM(sales_b),
  AVG(gap_s / 86400.0),
  COUNT(DISTINCT CASE WHEN gap_s <= 86400 * 30 THEN user_id END),
  COUNT(DISTINCT CASE WHEN gap_s > 86400 * 30 AND gap_s <= 86400 * 90 THEN user_id END),
  COUNT(DISTINCT CASE WHEN gap_s > 86400 * 90 THEN user_id END)
FROM pairs WHERE gap_s > 3600
GROUP BY asin_a, asin_b
-- =====================================================================
-- NOTES
-- 1. Rates: pair customers / 'asin' customers of A = attach rate.
--    Lift = attach rate / (B customers / all customers). Compute on export.
-- 2. 'conversions' = shoppers our ads reached within 28 days of the order.
--    Shoppers who bought B without any ad exposure are missing; ARP fixes this.
-- 3. A shopper who bought A before the window opened enters on B. Expect
--    entry_asin to overweight the long-running hero ASIN.
-- 4. Pair rows under ~100 shoppers come back with blank dims. Sum them as
--    'other pairs', never attribute them.
-- =====================================================================
