WITH d AS (SELECT childAsin AS asin, SUM(orderedProductSales_amount) AS s FROM sp_sales_traffic WHERE date >= DATE '2026-09-01' AND date <= DATE '2026-11-30' GROUP BY 1 ORDER BY s DESC LIMIT 10),
x AS (SELECT asin, sku, CAST("_loaded_at" AS DATE) AS d, TRY_CAST(available AS INTEGER) AS av, ROW_NUMBER() OVER (PARTITION BY sku, CAST("_loaded_at" AS DATE) ORDER BY "_loaded_at" DESC) AS rn FROM sp_fba_inventory_planning WHERE CAST("_loaded_at" AS DATE) >= DATE '2026-08-31' AND CAST("_loaded_at" AS DATE) <= DATE '2026-12-02'),
y AS (SELECT asin, d, SUM(av) AS av FROM x WHERE rn=1 AND asin IN (SELECT asin FROM d) GROUP BY 1,2)
SELECT '{TAG}' AS tag, asin, CAST(date_trunc('week', d) AS VARCHAR) AS wk, ROUND(AVG(av),0) AS avg_av, COUNT(*) AS n, repeat('x', {PAD}) AS pad FROM y GROUP BY 1,2,3
