# AMC action pack (AMC Actions page)

The action layer on top of the four AMC data pages. Ten reports from the AMC Query Library, merged into
three queries per account, turned into one hub page (`amc-actions.html`, AMC section) with an
Observation / Diagnosis / Recommendation block per report.

| Pack | Window (run call) | Reports |
|---|---|---|
| A | 90 days, ending the 1st of the month | 09 funnel, 10 dayparting, 15 credit by ad type, 23 branded assist, 24 NTB term actions |
| B | 12.5 months (Nov 15 → 1st of month) | 11 next purchase, 17 repurchase timing, 18 event cohorts |
| C | 24 months (paid datasets only) | 13 organic vs ad-exposed (FSI), 14 lifetime value (ARP) |

Flow per account (instances, entities and brand patterns are in `accounts.json`):

1. `python3 pack.py A --brand-terms "<patterns>"`, `pack.py B`, `pack.py C` → SQL (wrap with `compact()` for API calls).
2. Run through the Amazon Ads API (`amc-execute_query`, timeWindowType EXPLICIT, America/New_York). MAP caps windows at
   400 days and 5 queries per brand per day; the API ran 24-month ARP windows and 5+ queries in flight.
3. Download each CSV (S3 link, 10-minute expiry) to `<run>/packA.csv`, `packB.csv`, `packC.csv`; add `meta.json`, `names.json`.
4. `python3 compute.py <run>` → `actions.json`.
5. `python3 tools/build_amc_actions.py --actions <run>/actions.json --out <run>/pages/amc-actions.html`.
6. `python3 tools/publish_monthly.py page --repo . --client xps-<client> --brand "<Brand>" --key amc-actions --label "AMC Actions" --file ... --note ...`.

Notes
- Pack A runs ~10 minutes, B ~2 minutes. Never join two pre-aggregated CTEs in a final SELECT (AMC blanks labels).
- Merged packs apply the 100-shopper privacy floor per row more strictly than single queries; rows the action rules use
  (100+ shoppers) come through, small ASIN pairs do not.
- Brand patterns: what shoppers type (e.g. "jrtrack"), not the seller name. Check against the account's NTB page.
- Audiences built from these reports: cart-no-purchase (09) and lapsed one-time buyers (17), via MAP `create_amc_audience`.
