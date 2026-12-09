-- =====================================================================
-- 23 Branded Search Assist (v1) - Sponsored Ads instances
-- Question: are the shoppers who buy through branded search clicks
-- really new demand, or shoppers our generic ads found first?
-- EDIT the brand patterns in the two marked blocks (same list in both).
-- Buyer = first order in the window (conversions). Clicks = Sponsored
-- Ads clicks with a search term in the 30 days before that order.
-- Levels: journey   buyers by click journey (brand only / generic only /
--                   generic then brand / brand then generic / no search click)
--         journey_ntb   same, split by new-to-brand (attributed NTB purchase)
-- Window: 3 months (start it 30 days early if you want full lookback).
-- =====================================================================
WITH
fo AS (
  SELECT user_id, MIN(event_dt_utc) AS order_dt, SUM(total_product_sales) AS sales
  FROM conversions
  WHERE event_subtype = 'order' AND user_id IS NOT NULL
  GROUP BY 1
),
ntb AS (
  SELECT DISTINCT user_id FROM amazon_attributed_events_by_conversion_time
  WHERE new_to_brand_purchases > 0 AND user_id IS NOT NULL
),
bs AS (
  SELECT DISTINCT user_id FROM conversions
  WHERE event_subtype = 'searchConversion' AND user_id IS NOT NULL
),
ck AS (
  SELECT s.user_id, s.event_dt_utc AS dt, s.spend / 100000000.0 AS cost,
    CASE WHEN
         {BRAND_LIKE}
    THEN 1 ELSE 0 END AS is_brand
  FROM sponsored_ads_traffic s JOIN fo ON s.user_id = fo.user_id
  WHERE s.clicks > 0
    AND s.customer_search_term IS NOT NULL
    AND s.event_dt_utc <= fo.order_dt
    AND SECONDS_BETWEEN(s.event_dt_utc, fo.order_dt) <= 86400 * 30
),
uc AS (
  SELECT user_id,
    MIN(IF(is_brand = 1, dt, NULL)) AS first_brand,
    MIN(IF(is_brand = 0, dt, NULL)) AS first_generic,
    SUM(IF(is_brand = 1, cost, 0))  AS brand_cost,
    SUM(IF(is_brand = 0, cost, 0))  AS generic_cost
  FROM ck GROUP BY 1
),
j AS (
  SELECT fo.user_id, fo.sales,
    IF(n.user_id IS NULL, 'returning', 'ntb')  AS ntb_flag,
    IF(b.user_id IS NULL, 0, 1)                AS had_branded_search,
    COALESCE(uc.brand_cost, 0)                 AS brand_cost,
    COALESCE(uc.generic_cost, 0)               AS generic_cost,
    CASE
      WHEN uc.user_id IS NULL                                   THEN '5_no_search_click'
      WHEN uc.first_brand IS NOT NULL AND uc.first_generic IS NULL THEN '1_brand_only'
      WHEN uc.first_brand IS NULL AND uc.first_generic IS NOT NULL THEN '2_generic_only'
      WHEN uc.first_generic < uc.first_brand                    THEN '3_generic_then_brand'
      ELSE                                                           '4_brand_then_generic'
    END AS journey
  FROM fo
    LEFT JOIN uc ON fo.user_id = uc.user_id
    LEFT JOIN ntb n ON fo.user_id = n.user_id
    LEFT JOIN bs b ON fo.user_id = b.user_id
)

SELECT 'journey' AS view_level, journey AS dim_1, CAST(NULL AS VARCHAR) AS dim_2,
  COUNT(DISTINCT user_id) AS buyers, SUM(had_branded_search) AS buyers_with_branded_search,
  SUM(sales) AS sales, SUM(brand_cost) AS brand_click_cost, SUM(generic_cost) AS generic_click_cost
FROM j GROUP BY journey
UNION ALL
SELECT 'journey_ntb', journey, ntb_flag,
  COUNT(DISTINCT user_id), SUM(had_branded_search), SUM(sales), SUM(brand_cost), SUM(generic_cost)
FROM j GROUP BY journey, ntb_flag
-- =====================================================================
-- NOTES
-- 1. The decision row: '3_generic_then_brand' / ('1_brand_only' + '3_...').
--    High share = generic ads feed branded search; cut generic and branded
--    conversions fall later. '1_brand_only' NTB buyers with no generic
--    click are the branded-cannibalization question: test a branded bid-down.
-- 2. Brand patterns are the fragile part. A wrong list silently moves
--    buyers between journeys. Check the term list against the NTB page.
-- 3. Costs are click costs in the 30 days before the first order, for
--    buyers only - not campaign totals.
-- 4. Not incrementality: shoppers already searching the brand also click
--    generic ads. A branded bid-down test is the proof.
-- =====================================================================
