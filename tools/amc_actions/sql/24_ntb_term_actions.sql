-- =====================================================================
-- 24 NTB Term Actions (v1) - Sponsored Ads instances
-- Question: which search terms buy new customers, at what cost, and
-- which ones mostly re-buy existing customers.
-- Each click-attributed buyer is matched to the search terms they clicked
-- on the same campaign in the 14 days before purchase (a buyer can count
-- under several terms). Terms under 25 buyers go to 'zz_long_tail'.
-- One row per search term x ad type, with the term's full spend.
-- Window: 3 months (same as the monthly review lookback).
-- =====================================================================
WITH
b AS (
  SELECT user_id, campaign_id,
         MIN(conversion_event_dt_utc)     AS conv_dt,
         SUM(total_purchases)             AS orders,
         SUM(total_product_sales)         AS sales,
         SUM(new_to_brand_purchases)      AS ntb_orders,
         SUM(new_to_brand_product_sales)  AS ntb_sales,
         MAX(IF(new_to_brand_purchases > 0, 1, 0)) AS is_ntb
  FROM amazon_attributed_events_by_conversion_time
  WHERE total_purchases > 0 AND clicks > 0 AND user_id IS NOT NULL
  GROUP BY 1, 2
),
clicked AS (
  SELECT DISTINCT b.user_id, b.campaign_id, t.ad_product_type, LOWER(t.customer_search_term) AS term,
         b.orders, b.sales, b.ntb_orders, b.ntb_sales, b.is_ntb
  FROM b JOIN sponsored_ads_traffic t ON b.user_id = t.user_id AND b.campaign_id = t.campaign_id
  WHERE t.clicks > 0 AND t.customer_search_term IS NOT NULL
    AND t.event_dt_utc <= b.conv_dt
    AND SECONDS_BETWEEN(t.event_dt_utc, b.conv_dt) <= 86400 * 14
),
tb AS (SELECT term, COUNT(DISTINCT user_id) AS n FROM clicked GROUP BY 1),
named AS (
  SELECT c.user_id, c.ad_product_type, c.orders, c.sales, c.ntb_orders, c.ntb_sales, c.is_ntb,
         CASE WHEN tb.n >= 25 THEN c.term ELSE 'zz_long_tail' END AS term
  FROM clicked c JOIN tb ON c.term = tb.term
),
cost AS (
  SELECT LOWER(customer_search_term) AS term, ad_product_type,
         SUM(clicks) AS clicks, SUM(spend) / 100000000.0 AS spend
  FROM sponsored_ads_traffic
  WHERE customer_search_term IS NOT NULL AND ad_product_type IS NOT NULL
  GROUP BY 1, 2
),
agg AS (
  SELECT term, ad_product_type,
         COUNT(DISTINCT user_id)                                AS buyers,
         COUNT(DISTINCT CASE WHEN is_ntb = 1 THEN user_id END)  AS ntb_buyers,
         SUM(orders) AS orders, SUM(sales) AS sales, SUM(ntb_orders) AS ntb_orders, SUM(ntb_sales) AS ntb_sales
  FROM named GROUP BY 1, 2
)

SELECT 'term' AS view_level, a.term AS dim_1, a.ad_product_type AS dim_2,
  a.buyers, a.ntb_buyers, a.orders, a.ntb_orders, a.sales, a.ntb_sales,
  c.clicks, c.spend
FROM agg a LEFT JOIN cost c ON a.term = c.term AND a.ad_product_type = c.ad_product_type
-- =====================================================================
-- NOTES
-- 1. zz_long_tail rows carry no spend (no single term to join). Spend on
--    named terms is the term's total spend in the window, all campaigns.
-- 2. Action rules are applied on export (notebook): HARVEST generic terms
--    with cost per NTB buyer below the account median and 25+ buyers;
--    BID DOWN branded terms where NTB buyers < 20% of buyers and spend is
--    in the top quartile; WATCH everything else.
-- 3. Attribution is a matching heuristic (same campaign, 14 days). Use it
--    to rank terms, not as the console's attributed sales.
-- =====================================================================
