-- =====================================================================
-- 10 Timing Union (v2) - dayparting with sales, Sponsored Ads instances
-- Every level is grouped straight from a raw table. v1 joined two
-- pre-aggregated CTEs and AMC blanked the band / day labels (the joined
-- rows lose the shopper count AMC needs for its privacy check). Spend and
-- sales therefore come out as separate rows; join them on export by
-- (ad type, band) or (ad type, day).
-- Levels: band_spend / band_sales   4-hour bands, advertiser local time
--         dow_spend  / dow_sales    day of week (1 = Sunday)
--         hour_spend                spend by single hour
--         ttc                       click-to-purchase time buckets
-- Sales are click-attributed and booked to the hour of the CLICK.
-- Window: 60-90 days, ending 14+ days before today.
-- =====================================================================
SELECT 'band_spend' AS view_level, ad_product_type AS dim_1,
  CASE WHEN event_hour < 4 THEN '1_00_03' WHEN event_hour < 8 THEN '2_04_07' WHEN event_hour < 12 THEN '3_08_11'
       WHEN event_hour < 16 THEN '4_12_15' WHEN event_hour < 20 THEN '5_16_19' ELSE '6_20_23' END AS dim_2,
  COUNT(DISTINCT user_id) AS users, SUM(impressions) AS impressions, SUM(clicks) AS clicks,
  SUM(spend) / 100000000.0 AS spend,
  CAST(NULL AS BIGINT) AS orders, CAST(NULL AS BIGINT) AS ntb_orders, CAST(NULL AS DOUBLE) AS sales
FROM sponsored_ads_traffic
WHERE ad_product_type IS NOT NULL
GROUP BY ad_product_type,
  CASE WHEN event_hour < 4 THEN '1_00_03' WHEN event_hour < 8 THEN '2_04_07' WHEN event_hour < 12 THEN '3_08_11'
       WHEN event_hour < 16 THEN '4_12_15' WHEN event_hour < 20 THEN '5_16_19' ELSE '6_20_23' END
UNION ALL
SELECT 'band_sales', ad_product_type,
  CASE WHEN EXTRACT(HOUR FROM traffic_event_dt) < 4 THEN '1_00_03' WHEN EXTRACT(HOUR FROM traffic_event_dt) < 8 THEN '2_04_07'
       WHEN EXTRACT(HOUR FROM traffic_event_dt) < 12 THEN '3_08_11' WHEN EXTRACT(HOUR FROM traffic_event_dt) < 16 THEN '4_12_15'
       WHEN EXTRACT(HOUR FROM traffic_event_dt) < 20 THEN '5_16_19' ELSE '6_20_23' END,
  COUNT(DISTINCT user_id), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE),
  SUM(total_purchases), SUM(new_to_brand_purchases), SUM(total_product_sales)
FROM amazon_attributed_events_by_traffic_time
WHERE clicks > 0 AND total_purchases > 0
GROUP BY ad_product_type,
  CASE WHEN EXTRACT(HOUR FROM traffic_event_dt) < 4 THEN '1_00_03' WHEN EXTRACT(HOUR FROM traffic_event_dt) < 8 THEN '2_04_07'
       WHEN EXTRACT(HOUR FROM traffic_event_dt) < 12 THEN '3_08_11' WHEN EXTRACT(HOUR FROM traffic_event_dt) < 16 THEN '4_12_15'
       WHEN EXTRACT(HOUR FROM traffic_event_dt) < 20 THEN '5_16_19' ELSE '6_20_23' END
UNION ALL
SELECT 'dow_spend', ad_product_type, CAST(DAYOFWEEK(event_dt) AS VARCHAR),
  COUNT(DISTINCT user_id), SUM(impressions), SUM(clicks), SUM(spend) / 100000000.0,
  CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE)
FROM sponsored_ads_traffic
WHERE ad_product_type IS NOT NULL
GROUP BY ad_product_type, CAST(DAYOFWEEK(event_dt) AS VARCHAR)
UNION ALL
SELECT 'dow_sales', ad_product_type, CAST(DAYOFWEEK(traffic_event_dt) AS VARCHAR),
  COUNT(DISTINCT user_id), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE),
  SUM(total_purchases), SUM(new_to_brand_purchases), SUM(total_product_sales)
FROM amazon_attributed_events_by_traffic_time
WHERE clicks > 0 AND total_purchases > 0
GROUP BY ad_product_type, CAST(DAYOFWEEK(traffic_event_dt) AS VARCHAR)
UNION ALL
SELECT 'hour_spend', ad_product_type, CAST(event_hour AS VARCHAR),
  COUNT(DISTINCT user_id), SUM(impressions), SUM(clicks), SUM(spend) / 100000000.0,
  CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE)
FROM sponsored_ads_traffic
WHERE ad_product_type IS NOT NULL
GROUP BY ad_product_type, CAST(event_hour AS VARCHAR)
UNION ALL
SELECT 'ttc', ad_product_type,
  CASE WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 3600 THEN '1_within_1h'
       WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 86400 THEN '2_1h_to_1d'
       WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 86400 * 3 THEN '3_1d_to_3d'
       WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 86400 * 7 THEN '4_3d_to_7d'
       ELSE '5_8d_to_14d' END,
  COUNT(DISTINCT user_id), CAST(NULL AS BIGINT), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE),
  SUM(total_purchases), SUM(new_to_brand_purchases), SUM(total_product_sales)
FROM amazon_attributed_events_by_conversion_time
WHERE clicks > 0 AND total_purchases > 0
GROUP BY ad_product_type,
  CASE WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 3600 THEN '1_within_1h'
       WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 86400 THEN '2_1h_to_1d'
       WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 86400 * 3 THEN '3_1d_to_3d'
       WHEN SECONDS_BETWEEN(traffic_event_dt_utc, conversion_event_dt_utc) <= 86400 * 7 THEN '4_3d_to_7d'
       ELSE '5_8d_to_14d' END
-- =====================================================================
-- NOTES
-- 1. ACOS per band = band_spend.spend / band_sales.sales (same ad type).
-- 2. A sales row with a blank label is under the privacy floor (usually
--    SD on smaller accounts). Keep it in totals, do not act on it.
-- 3. Act only on bands where ACOS sits 1.5x+ the account level for 2
--    windows in a row; a single 60-day read moves with promotions.
-- =====================================================================
