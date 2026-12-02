WITH d AS (SELECT childAsin AS asin, date, MAX(unitsOrdered) AS u, MAX(orderedProductSales_amount) AS s, MAX(buyBoxPercentage) AS bb FROM sp_sales_traffic WHERE date >= DATE '2024-12-01' AND date <= DATE '2026-11-30' AND childAsin IS NOT NULL GROUP BY 1,2),
top AS (SELECT asin, SUM(s) AS s90, SUM(u) AS u90 FROM d WHERE date >= DATE '2026-09-01' GROUP BY 1 ORDER BY s90 DESC LIMIT 10)
SELECT '{TAG}' AS tag, 'top' AS kind, asin, CAST(NULL AS VARCHAR) AS period, u90 AS units, ROUND(s90,2) AS sales, NULL AS days, NULL AS bb, repeat('x', {PAD}) AS pad FROM top
UNION ALL
SELECT '{TAG}', 'm', d.asin, strftime(date,'%Y-%m'), SUM(u), ROUND(SUM(s),2), COUNT(*), ROUND(AVG(bb),1), repeat('x', {PAD}) FROM d JOIN top USING (asin) GROUP BY d.asin, strftime(date,'%Y-%m')
UNION ALL
SELECT '{TAG}', 'w', d.asin, CAST(date_trunc('week', date) AS VARCHAR), SUM(u), ROUND(SUM(s),2), COUNT(*), NULL, repeat('x', {PAD}) FROM d JOIN top USING (asin) WHERE date >= DATE '2026-08-31' AND date <= DATE '2026-11-29' GROUP BY d.asin, date_trunc('week', date)
