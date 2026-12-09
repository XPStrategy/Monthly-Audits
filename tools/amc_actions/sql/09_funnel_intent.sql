-- =====================================================================
-- 09 Funnel & Intent Union (v1) - Sponsored Ads instances
-- Question: where shoppers drop between detail page, cart and purchase,
-- and how big each retargeting pool is (with the ad spend already sunk
-- into it).
-- Levels:  pool  (mutually exclusive, sums to the account)
--          stage (non-exclusive funnel counts)
--          asin  (per-ASIN detail page -> cart -> purchase)
-- Window: set in the run call. Pilot: 90 days.
-- =====================================================================
WITH
u AS (
  SELECT
    user_id,
    MAX(IF(event_subtype = 'detailPageView', 1, 0))                    AS dpv,
    MAX(IF(event_subtype IN ('shoppingCart', 'moveToCart'), 1, 0))     AS atc,
    MAX(IF(event_subtype IN ('wishList', 'saveForLater'), 1, 0))       AS saved,
    MAX(IF(event_subtype = 'searchConversion', 1, 0))                  AS bsearch,
    MAX(IF(event_subtype = 'order', 1, 0))                             AS buyer,
    SUM(IF(event_subtype = 'order', total_product_sales, 0))           AS sales
  FROM conversions
  WHERE user_id IS NOT NULL
  GROUP BY user_id
),
s AS (
  SELECT user_id,
         SUM(spend) / 100000000.0 AS ad_spend,
         SUM(clicks)              AS clicks
  FROM sponsored_ads_traffic
  WHERE user_id IS NOT NULL
  GROUP BY user_id
),
ub AS (
  SELECT
    u.user_id, u.dpv, u.atc, u.saved, u.bsearch, u.buyer, u.sales,
    COALESCE(s.ad_spend, 0)                     AS ad_spend,
    IF(COALESCE(s.clicks, 0) > 0, 1, 0)         AS clicked,
    CASE
      WHEN u.buyer = 1                           THEN '1_buyer'
      WHEN u.atc = 1                             THEN '2_cart_no_purchase'
      WHEN u.saved = 1                           THEN '3_saved_no_purchase'
      WHEN u.dpv = 1                             THEN '4_viewed_only'
      WHEN u.bsearch = 1                         THEN '5_branded_search_only'
      ELSE                                            '6_other'
    END AS pool
  FROM u LEFT JOIN s ON u.user_id = s.user_id
),
ua AS (
  SELECT
    user_id,
    tracked_item AS asin,
    MAX(IF(event_subtype = 'detailPageView', 1, 0))                    AS dpv,
    MAX(IF(event_subtype IN ('shoppingCart', 'moveToCart'), 1, 0))     AS atc,
    MAX(IF(event_subtype = 'order', 1, 0))                             AS buyer
  FROM conversions
  WHERE user_id IS NOT NULL
    AND tracked_item IS NOT NULL
    AND event_subtype IN ('detailPageView', 'shoppingCart', 'moveToCart', 'order')
  GROUP BY user_id, tracked_item
),
asin_size AS (
  SELECT asin, COUNT(DISTINCT user_id) AS n FROM ua GROUP BY asin
)

SELECT 'pool' AS view_level, pool AS dim_1, CAST(NULL AS VARCHAR) AS dim_2,
  COUNT(DISTINCT user_id)                         AS users,
  SUM(clicked)                                    AS users_clicked_ad,
  SUM(dpv) AS dpv_users, SUM(atc) AS atc_users, SUM(buyer) AS buyers,
  SUM(ad_spend)                                   AS ad_spend,
  SUM(sales)                                      AS sales
FROM ub GROUP BY pool

UNION ALL
SELECT 'stage', '1_detail_page_view', CAST(NULL AS VARCHAR),
  COUNT(DISTINCT user_id), SUM(clicked), SUM(dpv), SUM(atc), SUM(buyer), SUM(ad_spend), SUM(sales)
FROM ub WHERE dpv = 1
UNION ALL
SELECT 'stage', '2_add_to_cart', CAST(NULL AS VARCHAR),
  COUNT(DISTINCT user_id), SUM(clicked), SUM(dpv), SUM(atc), SUM(buyer), SUM(ad_spend), SUM(sales)
FROM ub WHERE atc = 1
UNION ALL
SELECT 'stage', '3_purchase', CAST(NULL AS VARCHAR),
  COUNT(DISTINCT user_id), SUM(clicked), SUM(dpv), SUM(atc), SUM(buyer), SUM(ad_spend), SUM(sales)
FROM ub WHERE buyer = 1

UNION ALL
SELECT 'asin',
  CASE WHEN z.n >= 100 THEN ua.asin ELSE 'zz_other_asins' END, CAST(NULL AS VARCHAR),
  COUNT(DISTINCT ua.user_id), CAST(NULL AS BIGINT),
  SUM(ua.dpv), SUM(ua.atc), SUM(ua.buyer),
  CAST(NULL AS DOUBLE),
  CAST(SUM(IF(ua.atc = 1 AND ua.buyer = 0, 1, 0)) AS DOUBLE)   -- carted, did not buy this ASIN
FROM ua JOIN asin_size z ON ua.asin = z.asin
GROUP BY CASE WHEN z.n >= 100 THEN ua.asin ELSE 'zz_other_asins' END

-- =====================================================================
-- NOTES
-- 1. On the 'asin' level the last column (sales) carries the count of
--    shoppers who carted the ASIN and did not buy it. Rename on export.
-- 2. 'conversions' covers shoppers our ads reached in the 28 days before
--    the event. Shoppers never reached by ads are not in it (FSI is).
-- 3. ad_spend on the pool level is spend already sunk into that pool in
--    the window - it is not a forecast of retargeting cost.
-- 4. Pool sizes are the audience test: a rule-based AMC audience needs
--    ~2,000 shoppers. The audience SQL is in the notebook.
-- =====================================================================
