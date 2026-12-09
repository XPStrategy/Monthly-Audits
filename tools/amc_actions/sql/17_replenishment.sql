-- =====================================================================
-- 17 Replenishment Timing + Lapsed Buyer Pools (v1) - Sponsored Ads instances
-- Question: how many days pass between purchases of the same ASIN, and
-- how many one-time buyers are now past that gap (the win-back pool).
-- Levels: gap      purchase-to-next-purchase gap buckets, by ASIN and segment
--         asin     buyers, repeat buyers, avg gap, by segment
--         lapsed   one-time buyers by days since their only purchase
-- Segment: sns = shopper has an SnS subscription event in the window
-- (scheduled replenishment), non_sns = chosen repurchase. Never mix them.
-- Window: 12 months.
-- =====================================================================
WITH
pd AS (
  SELECT DISTINCT user_id, tracked_asin AS asin, DATE_TRUNC('day', event_dt_utc) AS d
  FROM conversions
  WHERE event_subtype = 'order' AND user_id IS NOT NULL AND tracked_asin IS NOT NULL
),
sns AS (
  SELECT DISTINCT user_id FROM conversions
  WHERE event_subtype = 'snsSubscription' AND user_id IS NOT NULL
),
asin_size AS (SELECT asin, COUNT(DISTINCT user_id) AS n FROM pd GROUP BY 1),
pdx AS (
  SELECT pd.user_id, CASE WHEN z.n >= 100 THEN pd.asin ELSE 'zz_other_asins' END AS asin, pd.d,
         IF(s.user_id IS NULL, 'non_sns', 'sns') AS segment
  FROM pd JOIN asin_size z ON pd.asin = z.asin
          LEFT JOIN sns s ON pd.user_id = s.user_id
),
nxt AS (
  SELECT a.user_id, a.asin, a.segment, a.d, MIN(b.d) AS next_d
  FROM pdx a JOIN pdx b ON a.user_id = b.user_id AND a.asin = b.asin AND b.d > a.d
  GROUP BY 1, 2, 3, 4
),
gaps AS (
  SELECT user_id, asin, segment, SECONDS_BETWEEN(d, next_d) / 86400 AS gap_days FROM nxt
),
ubuy AS (
  SELECT user_id, asin, segment, COUNT(DISTINCT d) AS purchase_days, MAX(d) AS last_d
  FROM pdx GROUP BY 1, 2, 3
),
win_end AS (SELECT MAX(d) AS end_d FROM pd)

SELECT 'gap' AS view_level, asin AS dim_1,
  CONCAT(segment, ' | ',
    CASE WHEN gap_days <= 20 THEN '1_00_20d' WHEN gap_days <= 30 THEN '2_21_30d'
         WHEN gap_days <= 45 THEN '3_31_45d' WHEN gap_days <= 60 THEN '4_46_60d'
         WHEN gap_days <= 90 THEN '5_61_90d' WHEN gap_days <= 180 THEN '6_91_180d'
         ELSE '7_181d_plus' END) AS dim_2,
  COUNT(DISTINCT user_id) AS customers, COUNT(*) AS repurchases, AVG(gap_days) AS avg_gap_days
FROM gaps
GROUP BY asin, CONCAT(segment, ' | ',
    CASE WHEN gap_days <= 20 THEN '1_00_20d' WHEN gap_days <= 30 THEN '2_21_30d'
         WHEN gap_days <= 45 THEN '3_31_45d' WHEN gap_days <= 60 THEN '4_46_60d'
         WHEN gap_days <= 90 THEN '5_61_90d' WHEN gap_days <= 180 THEN '6_91_180d'
         ELSE '7_181d_plus' END)

UNION ALL
SELECT 'asin', asin, segment,
  COUNT(DISTINCT user_id),
  COUNT(DISTINCT CASE WHEN purchase_days >= 2 THEN user_id END),
  CAST(NULL AS DOUBLE)
FROM ubuy GROUP BY asin, segment

UNION ALL
SELECT 'lapsed', u.asin,
  CONCAT(u.segment, ' | ',
    CASE WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 30 THEN '1_00_30d'
         WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 60 THEN '2_31_60d'
         WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 90 THEN '3_61_90d'
         WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 180 THEN '4_91_180d'
         ELSE '5_181d_plus' END),
  COUNT(DISTINCT u.user_id), CAST(NULL AS BIGINT), CAST(NULL AS DOUBLE)
FROM ubuy u CROSS JOIN win_end w
WHERE u.purchase_days = 1
GROUP BY u.asin, CONCAT(u.segment, ' | ',
    CASE WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 30 THEN '1_00_30d'
         WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 60 THEN '2_31_60d'
         WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 90 THEN '3_61_90d'
         WHEN SECONDS_BETWEEN(u.last_d, w.end_d) / 86400 <= 180 THEN '4_91_180d'
         ELSE '5_181d_plus' END)
-- =====================================================================
-- NOTES
-- 1. Median gap = the bucket where cumulative repurchases cross 50%
--    (computed on export). Report it with share_repurchasing = asin
--    repeat buyers / asin customers, or the timing reads too optimistic:
--    shoppers who have not come back yet are invisible to the gap level.
-- 2. 'order' includes SnS replenishment orders - that is why sns is split.
-- 3. lapsed = shoppers with exactly one purchase day of that ASIN in the
--    window, bucketed by days since it. The bucket past the median gap is
--    the win-back audience; the audience SQL is in the notebook.
-- 4. Window must be the same 12 months for every account so gaps compare.
-- =====================================================================
