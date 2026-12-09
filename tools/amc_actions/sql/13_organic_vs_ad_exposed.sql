-- =====================================================================
-- 13 Organic vs Ad-Exposed Share (v1) - PAID: Flexible Shopping Insights
-- Needs conversions_all (instance subscribed). Exposure = shopper had an
-- ad event in the 28 days before the conversion.
-- Levels: month   buyers / orders / sales by exposure + window spend per month
--         asin    same by ASIN (ASINs under 100 buyers grouped)
--         funnel  detail page / cart / branded search users by exposure
--         ntb     purchases split by new_to_brand x exposure
-- Window: 12 months.
-- =====================================================================
WITH
o AS (
  SELECT user_id, tracked_asin AS asin, exposure_type, new_to_brand,
         EXTRACT(YEAR FROM event_dt_utc) * 100 + EXTRACT(MONTH FROM event_dt_utc) AS ym,
         conversions, total_product_sales AS sales
  FROM conversions_all
  WHERE event_subtype = 'order'
),
asz AS (SELECT asin, COUNT(DISTINCT user_id) AS n FROM o GROUP BY 1),
sp AS (
  SELECT EXTRACT(YEAR FROM event_dt) * 100 + EXTRACT(MONTH FROM event_dt) AS ym,
         SUM(spend) / 100000000.0 AS spend
  FROM sponsored_ads_traffic GROUP BY 1
),
m AS (
  SELECT ym, exposure_type, COUNT(DISTINCT user_id) AS buyers, SUM(conversions) AS orders, SUM(sales) AS sales
  FROM o GROUP BY 1, 2
)

SELECT 'month' AS view_level, CAST(m.ym AS VARCHAR) AS dim_1, m.exposure_type AS dim_2,
  m.buyers, m.orders, m.sales, sp.spend AS ad_spend
FROM m LEFT JOIN sp ON m.ym = sp.ym
UNION ALL
SELECT 'asin', CASE WHEN z.n >= 100 THEN o.asin ELSE 'zz_other_asins' END, o.exposure_type,
  COUNT(DISTINCT o.user_id), SUM(o.conversions), SUM(o.sales), CAST(NULL AS DOUBLE)
FROM o JOIN asz z ON o.asin = z.asin
GROUP BY CASE WHEN z.n >= 100 THEN o.asin ELSE 'zz_other_asins' END, o.exposure_type
UNION ALL
SELECT 'ntb', IF(new_to_brand, 'ntb', 'returning'), exposure_type,
  COUNT(DISTINCT user_id), SUM(conversions), SUM(sales), CAST(NULL AS DOUBLE)
FROM o GROUP BY IF(new_to_brand, 'ntb', 'returning'), exposure_type
UNION ALL
SELECT 'funnel', event_subtype, exposure_type,
  COUNT(DISTINCT user_id), SUM(conversions), CAST(NULL AS DOUBLE), CAST(NULL AS DOUBLE)
FROM conversions_all
WHERE event_subtype IN ('detailPageView', 'shoppingCart', 'searchConversion')
GROUP BY event_subtype, exposure_type
-- =====================================================================
-- NOTES
-- 1. ad_share = ad-exposed sales / all sales, per month and per ASIN.
--    Read it against spend by month: if spend rises and the share does
--    not move, the extra spend is reaching shoppers who were coming anyway.
-- 2. conversions_all covers ASINs tracked to campaigns, not the whole
--    store. Reconcile monthly sales to Seller Central before quoting.
-- 3. Exposure is not causation: in-market shoppers are more likely to
--    see ads. This sizes the question; a holdout answers it.
-- =====================================================================
