-- =====================================================================
-- 15 Ad-Type Contribution / Attribution Model Comparison (v1)
-- Sponsored Ads instances (SP, SB, SD).
-- Question: how much credit SB and SD lose under last-click, and what
-- each ad type costs per credited buyer under each model.
-- Buyer = shopper with an order in the window (conversions table).
-- Touch = any Sponsored Ads impression or click in the 14 days before
-- the shopper's FIRST order in the window.
-- Models (credit per buyer sums to 1 across ad types):
--   last_click   ad type of the last click        (closest to the console)
--   last_touch   ad type of the last impression
--   first_touch  ad type of the first impression
--   linear       1 / number of ad types touched
-- Levels: model    dim_1 = model, dim_2 = ad type
--         assist   ad type touched but not the last click
--         spend    window spend per ad type (denominator for every model)
-- Window: 3 months.
-- =====================================================================
WITH
fo AS (
  SELECT user_id, MIN(event_dt_utc) AS order_dt
  FROM conversions
  WHERE event_subtype = 'order' AND user_id IS NOT NULL
  GROUP BY 1
),
fo_sales AS (
  SELECT c.user_id, SUM(c.total_product_sales) AS sales
  FROM conversions c JOIN fo ON c.user_id = fo.user_id AND c.event_dt_utc = fo.order_dt
  WHERE c.event_subtype = 'order'
  GROUP BY 1
),
t AS (
  SELECT fo.user_id, s.ad_product_type AS ad,
         MIN(s.event_dt_utc) AS first_imp,
         MAX(s.event_dt_utc) AS last_imp,
         MAX(IF(s.clicks > 0, s.event_dt_utc, NULL)) AS last_click
  FROM fo JOIN sponsored_ads_traffic s ON fo.user_id = s.user_id
  WHERE s.ad_product_type IS NOT NULL
    AND s.event_dt_utc <= fo.order_dt
    AND SECONDS_BETWEEN(s.event_dt_utc, fo.order_dt) <= 86400 * 14
  GROUP BY 1, 2
),
ux AS (
  SELECT user_id,
         MIN(first_imp)  AS u_first,
         MAX(last_imp)   AS u_last,
         MAX(last_click) AS u_last_click,
         COUNT(DISTINCT ad) AS n_ads
  FROM t GROUP BY 1
),
flags AS (
  SELECT t.user_id, t.ad, ux.n_ads,
         IF(t.first_imp = ux.u_first, 1, 0)                                   AS is_first,
         IF(t.last_imp  = ux.u_last,  1, 0)                                   AS is_last,
         IF(ux.u_last_click IS NOT NULL AND t.last_click = ux.u_last_click, 1, 0) AS is_last_click
  FROM t JOIN ux ON t.user_id = ux.user_id
),
ties AS (
  SELECT user_id,
         SUM(is_first) AS n_first, SUM(is_last) AS n_last, SUM(is_last_click) AS n_last_click
  FROM flags GROUP BY 1
),
credit AS (
  SELECT f.user_id, f.ad, COALESCE(fs.sales, 0) AS sales,
         CAST(f.is_last_click AS DOUBLE) / NULLIF(k.n_last_click, 0) AS c_last_click,
         CAST(f.is_last       AS DOUBLE) / k.n_last                  AS c_last_touch,
         CAST(f.is_first      AS DOUBLE) / k.n_first                 AS c_first_touch,
         1.0 / f.n_ads                                               AS c_linear,
         f.is_last_click, f.n_ads
  FROM flags f
    JOIN ties k ON f.user_id = k.user_id
    LEFT JOIN fo_sales fs ON f.user_id = fs.user_id
),
ad_type_spend AS (
  SELECT ad_product_type AS ad, SUM(spend) / 100000000.0 AS ad_spend
  FROM sponsored_ads_traffic WHERE ad_product_type IS NOT NULL GROUP BY 1
)

SELECT 'model' AS view_level, 'last_click' AS dim_1, ad AS dim_2,
  COUNT(DISTINCT user_id) AS buyers_touched, SUM(c_last_click) AS credited_buyers,
  SUM(c_last_click * sales) AS credited_sales, CAST(NULL AS DOUBLE) AS ad_spend
FROM credit GROUP BY ad
UNION ALL
SELECT 'model', 'last_touch', ad, COUNT(DISTINCT user_id), SUM(c_last_touch), SUM(c_last_touch * sales), CAST(NULL AS DOUBLE)
FROM credit GROUP BY ad
UNION ALL
SELECT 'model', 'first_touch', ad, COUNT(DISTINCT user_id), SUM(c_first_touch), SUM(c_first_touch * sales), CAST(NULL AS DOUBLE)
FROM credit GROUP BY ad
UNION ALL
SELECT 'model', 'linear', ad, COUNT(DISTINCT user_id), SUM(c_linear), SUM(c_linear * sales), CAST(NULL AS DOUBLE)
FROM credit GROUP BY ad
UNION ALL
SELECT 'assist', ad, CASE WHEN n_ads > 1 THEN 'multi_ad_type' ELSE 'single_ad_type' END,
  COUNT(DISTINCT user_id), SUM(IF(is_last_click = 1, 0, 1)), SUM(IF(is_last_click = 1, 0, sales)), CAST(NULL AS DOUBLE)
FROM credit GROUP BY ad, CASE WHEN n_ads > 1 THEN 'multi_ad_type' ELSE 'single_ad_type' END
UNION ALL
SELECT 'spend', ad, CAST(NULL AS VARCHAR), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE), CAST(NULL AS DOUBLE), ad_spend
FROM ad_type_spend
-- =====================================================================
-- NOTES
-- 1. Buyers with no Sponsored Ads touch in the 14 days before ordering
--    are out of every model (they are not ad-attributable).
-- 2. last_click credits only buyers who clicked; its credited_buyers sum is
--    smaller than the other models. The gap is view-only buyers.
-- 3. Ties (two ad types at the same second) split the credit evenly.
-- 4. credited_sales uses the first order day only, so every model divides
--    the same sales. Spend is the full window spend per ad type.
-- 5. None of these models is true. Read the SPREAD between them: an ad
--    type that gains a lot under first_touch / linear is opening journeys
--    that last-click hands to another ad type.
-- =====================================================================
