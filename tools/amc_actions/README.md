# AMC action pack (AMC Actions page)

The action layer on top of the four AMC data pages. Ten reports from the AMC Query Library, merged into
three queries per account, turned into one hub page (`amc-actions.html`, AMC section) with an
Observation / Diagnosis / Recommendation block per report.

| Query | Window (run call) | Reports |
|---|---|---|
| A | 90 days, ending the 1st of the month | 09 funnel, 10 dayparting, 15 credit by ad type, 23 branded assist |
| A24 | same as A | 24 NTB term actions (own query: in the pack AMC withholds most ad-type labels) |
| B | 12.5 months (Nov 15 → 1st of month) | 18 event cohorts |
| B11 | same as B | 11 next purchase (own query: in a pack only 3 of ~300 pairs keep labels) |
| B17 | same as B | 17 repurchase timing (own query: labels 100 → 441 rows standalone) |
| C | 24 months (paid datasets only) | 13 organic vs ad-exposed (FSI), 14 lifetime value (ARP) |

Flow per account (instances, entities and brand patterns are in `accounts.json`):

1. `python3 pack.py A --brand-terms "<patterns>"`, `pack.py B`, `pack.py C` → SQL (wrap with `compact()` for API calls).
2. Run through the Amazon Ads API (`amc-execute_query`, timeWindowType EXPLICIT, America/New_York). MAP caps windows at
   400 days and 5 queries per brand per day; the API ran 24-month ARP windows and 5+ queries in flight.
3. Download each CSV (S3 link, 10-minute expiry); add `meta.json`, `names.json` to the run folder.
4. `python3 assemble.py <client> A=<csv> A24=<csv> B=<csv> B11=<csv> B17=<csv> [C=<csv>]` merges the parts into
   packA/B/C.csv, runs `compute.py` (→ `actions.json`) and `tools/build_amc_actions.py` (→ `pages/amc-actions.html`).
6. `python3 tools/publish_monthly.py page --repo . --client xps-<client> --brand "<Brand>" --key amc-actions --label "AMC Actions" --file ... --note ...`.

Notes
- Pack A runs ~10 minutes, B ~2 minutes. Never join two pre-aggregated CTEs in a final SELECT (AMC blanks labels).
- Merged packs withhold labels much more than single queries (AMC blanks label columns right to left on rows under the
  floor). Reports whose rule reads a second label (11 pairs, 17 gap buckets, 24 ad type) run on their own. Report 23 stays
  in pack A: its journey label survives; only the NTB split is withheld, and compute says so instead of showing 0.
- Southern Dental's instance returns 403 on the Amazon Ads API; it runs through MAP (`run_amc_query`, 5 per brand per day:
  A, A24, B, B11, B17 fit exactly).
- Brand patterns: what shoppers type (e.g. "jrtrack"), not the seller name. Check against the account's NTB page.
- Audiences built from these reports: cart-no-purchase (09) and lapsed one-time buyers (17), via MAP `create_amc_audience`.
