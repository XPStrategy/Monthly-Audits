-- =====================================================================
-- 14 True LTV + Payback on Amazon Retail Purchases (v1) - PAID: ARP
-- All Amazon store purchases of the brand's ASINs, ad-exposed or not.
-- Levels: account       customers, orders, sales, repeat rate, ad spend,
--                       attributed NTB customers (CAC inputs)
--         cohort        first-purchase month: customers + sales at
--                       0-30 / 31-90 / 91-180 / 181-365 days after first purchase
--         entry_asin    first ASIN bought: customers + 180-day value
-- Window: as long as the instance allows (ARP keeps multi-year history;
-- the run window still applies). Pilot: 13 months.
-- =====================================================================
WITH
p AS (
  SELECT user_id, asin, purchase_dt_utc AS dt,
         unit_price * purchase_units_sold AS sales
  FROM amazon_retail_purchases
),
uf AS (SELECT user_id, MIN(dt) AS first_dt FROM p GROUP BY 1),
ue AS (
  SELECT p.user_id, MIN(p.asin) AS entry_asin
  FROM p JOIN uf ON p.user_id = uf.user_id AND p.dt = uf.first_dt
  GROUP BY 1
),
win_end AS (SELECT MAX(dt) AS end_dt FROM p),
uv AS (
  SELECT p.user_id,
    EXTRACT(YEAR FROM uf.first_dt) * 100 + EXTRACT(MONTH FROM uf.first_dt) AS cohort,
    SECONDS_BETWEEN(uf.first_dt, w.end_dt) / 86400 AS days_observed,
    COUNT(DISTINCT DATE_TRUNC('day', p.dt)) AS purchase_days,
    SUM(p.sales) AS sales,
    SUM(IF(SECONDS_BETWEEN(uf.first_dt, p.dt) <= 86400 * 30, p.sales, 0))  AS s_0_30,
    SUM(IF(SECONDS_BETWEEN(uf.first_dt, p.dt) >  86400 * 30  AND SECONDS_BETWEEN(uf.first_dt, p.dt) <= 86400 * 90,  p.sales, 0)) AS s_31_90,
    SUM(IF(SECONDS_BETWEEN(uf.first_dt, p.dt) >  86400 * 90  AND SECONDS_BETWEEN(uf.first_dt, p.dt) <= 86400 * 180, p.sales, 0)) AS s_91_180,
    SUM(IF(SECONDS_BETWEEN(uf.first_dt, p.dt) >  86400 * 180 AND SECONDS_BETWEEN(uf.first_dt, p.dt) <= 86400 * 365, p.sales, 0)) AS s_181_365
  FROM p JOIN uf ON p.user_id = uf.user_id CROSS JOIN win_end w
  GROUP BY 1, 2, 3
),
spend_total AS (SELECT SUM(spend) / 100000000.0 AS ad_spend FROM sponsored_ads_traffic),
ntb AS (
  SELECT COUNT(DISTINCT user_id) AS ntb_customers
  FROM amazon_attributed_events_by_conversion_time
  WHERE new_to_brand_purchases > 0 AND user_id IS NOT NULL
)

SELECT 'account' AS view_level, 'ALL' AS dim_1, CAST(NULL AS VARCHAR) AS dim_2,
  COUNT(DISTINCT uv.user_id) AS customers,
  COUNT(DISTINCT CASE WHEN uv.purchase_days >= 2 THEN uv.user_id END) AS repeat_customers,
  MIN(uv.days_observed) AS min_days_observed,
  SUM(uv.sales) AS sales, SUM(uv.s_0_30) AS s_0_30, SUM(uv.s_31_90) AS s_31_90,
  SUM(uv.s_91_180) AS s_91_180, SUM(uv.s_181_365) AS s_181_365,
  MAX(sp.ad_spend) AS ad_spend, MAX(n.ntb_customers) AS ntb_customers_attributed
FROM uv CROSS JOIN spend_total sp CROSS JOIN ntb n

UNION ALL
SELECT 'cohort', CAST(cohort AS VARCHAR), CAST(NULL AS VARCHAR),
  COUNT(DISTINCT user_id), COUNT(DISTINCT CASE WHEN purchase_days >= 2 THEN user_id END),
  MIN(days_observed), SUM(sales), SUM(s_0_30), SUM(s_31_90), SUM(s_91_180), SUM(s_181_365),
  CAST(NULL AS DOUBLE), CAST(NULL AS BIGINT)
FROM uv GROUP BY cohort

UNION ALL
SELECT 'entry_asin', ue.entry_asin, CAST(NULL AS VARCHAR),
  COUNT(DISTINCT uv.user_id), COUNT(DISTINCT CASE WHEN uv.purchase_days >= 2 THEN uv.user_id END),
  MIN(uv.days_observed), SUM(uv.sales), SUM(uv.s_0_30), SUM(uv.s_31_90), SUM(uv.s_91_180), SUM(uv.s_181_365),
  CAST(NULL AS DOUBLE), CAST(NULL AS BIGINT)
FROM uv JOIN ue ON uv.user_id = ue.user_id
GROUP BY ue.entry_asin
-- =====================================================================
-- NOTES
-- 1. 'first purchase' = first in the WINDOW, not ever. With a 13-month
--    window, early cohorts include returning customers. Widen the window
--    as far as the run allows, and read cohorts from the second half.
-- 2. LTV at horizon H = (s_0_30 + ... up to H) / customers, only for
--    cohorts whose min_days_observed >= H.
-- 3. CAC = ad_spend / ntb_customers_attributed (Sponsored Ads only,
--    blended). Payback = first horizon where cumulative LTV >= CAC.
--    Use gross margin from the client, or call the result directional.
-- 4. Sales = unit_price x units (before coupons and point-of-sale
--    discounts; net_unit_price is available if needed).
-- =====================================================================
