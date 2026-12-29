# XP Strategy — Monthly Audits (internal)

Internal Monthly Account Reviews for existing XP Strategy clients, hosted on GitHub Pages.
One link per client; every month's review is added to the same link. XP team only, never sent to clients.

```
build_account_review.py   \
compute_account.py         |  the four review scripts. The xp-monthly-account-review skill
save.py                    |  downloads them from the repo ROOT by name. Never move or rename.
sql_templates.py          /
tools/publish_monthly.py   publishes one client's month into accounts/
accounts/<client>-<8 hex>/
  index.html               Home: one card per month, newest first (the link the AM opens)
  <yyyy-mm>.html           that month's review
  amc.html                 AMC Analysis (reserved: placeholder until published)
  links.json               months + links (Drive folder, consoles)
index.html                 blank landing page, lists nothing
robots.txt                 Disallow: /
```

`<client>` = the Slack channel name without `xps-` (`xps-cosmo-technologies` → `cosmo-technologies`).
The 8-hex suffix is fixed per client, so the link never changes.

## Where things live

| What | Where |
| --- | --- |
| Client folders | Google Drive: [XP Strategy - Internal Audits](https://drive.google.com/drive/folders/1dZfLdn8jovhQv2T8HOyx-WqoPHHJRgRT), one folder per `#xps-<client>` Slack channel, each with `Source` (run files by month) and `Old` |
| Channel ↔ folder ↔ MAP account map | `_Channel Map - Internal Audits` sheet in that Drive folder |
| Live pages | `https://xpstrategy.github.io/Monthly-Audits/accounts/<client>-<8 hex>/` |
| Communication | The client's own `#xps-<client>` Slack channel only. Claude drafts the post; a person approves before it sends |

## Every account already has a Home

All 29 `#xps-` channels have `accounts/<client>-<8 hex>/` with a Home page and an AMC placeholder,
even before their first review. The Drive folder holds `[LINK] <Brand> - XP Strategy - Internal Audit Page`
with the paths.

- New account: `python3 tools/publish_monthly.py init --repo . --client xps-<client> --brand "<Brand>" --drive-folder <id>`
- Extra page (AMC or any other): `python3 tools/publish_monthly.py page --repo . --client xps-<client> --brand "<Brand>" --key amc --label "AMC Analysis" --file amc.html`
- Category / Listing Review: `python3 tools/add_linkbar.py --repo . --client xps-<client> category.html listing.html`, then publish each with `page --key category-review --label "Category Review"` and `page --key listing-review --label "Listing Review"`. Both land under Category & SEO Reviews.
  The page appears under "Other Pages" on Home and in every page's Pages switcher. To reserve a new path
  for every account, add it to `RESERVED_PAGES` in the script and re-run `init`.

## T12 Overview (hub/t12.html)

Amazon's 12-day Black Friday / Cyber Monday event (Thursday a week before Thanksgiving through Cyber Monday), this year
vs the two before, across the active hub accounts. Built once per season by `tools/build_t12.py` from a folder of
aggregate JSON files (format in the script's docstring; raw pulls stay in Drive):

    python3 tools/build_t12.py --repo . --data <folder> --year 2026 --report-date 2026-12-01

Sources: Marketplace Ad Pros (day-level Seller Central sales, Amazon Ads SP+SB+SD) for the core accounts, MerchantSpring
for the remaining hub accounts and for prior-year ad spend. The narrative bullets name accounts, so review them each season.

## Performance Overview (hub/performance.html)

**By marketplace (from Dec 4, 2026).** One row per account and marketplace (US, CA, UK, DE, FR, AU), grouped by
marketplace like the Account Hubs page, each in local currency (no conversion). Non-US rows are listed in
`tools/performance_markets.json` (row id `client|MKT`, MerchantSpring stores or a MAP brand + currency); US rows keep
their ids. A new marketplace: add it there, pull its history (getSalesByPeriod per store: 25 weeks `_W`, 12 months
`_M`, and `_MTD`) and run `tools/build_performance_markets.py`; the weekly refresh then keeps it current. Each week,
non-US rows take local-currency sales (and ads, unless the PC pull covers the market) from the 3 per-store calls listed
in `--plan`; the PC Ads API pull finds the non-US ads profiles by seller id (`market_profiles` in `config_ads.json`).
MerchantSpring ad history for most non-US stores starts in late 2025; earlier periods show ads as &ndash;.
`refresh_performance.py` also corrects a MerchantSpring quirk: getSalesByPeriod interval M returns the whole prior
month's sales as the month-to-date prior, so those are scaled by the store's own ch_mtd / ch_month split.

Opens on **Month to date** (1st of the month through yesterday vs the same days of the month before); a toggle switches the
table to the last full month vs the month before. Columns: Total Sales, Ad Spend, Ad Sales, ACoS, TACoS.
The Monthly view of each account also shows the month-to-date row on top.
Click an account for its Weekly (last 24 weeks) / Monthly (last 24 months) / Annual table, with CSV downloads.
Same AM / PPC / status filters as the Account Hubs page.

Source: MerchantSpring (what clients see), US marketplace (UK for Nature Blends). Badass Moto is not in MerchantSpring and falls back to MAP.

**Targets and constraints (from Dec 8, 2026).** Each ACoS / TACoS cell shows the account target from the
XPS PPC Alerts Master Sheet (Operations owns it; the hub only reads its Targets and Config tabs) and the gap in points:
green at or under target, amber up to 30% over, red 30% or more over. The account view adds a Targets & constraints
block (targets, ASIN-level target count, spend cap, CPA target, mandate notes, pending and recent target changes).
Filter: off target, no target set. The sheet's Alerts tab is not shown (removed Dec 8 at Guilherme's request).
`tools/build_targets.py` joins the sheet's Config Channel ID (= MerchantSpring channelId) to page rows and writes
`tools/targets.json` (committed, so git keeps the target history). Each weekly refresh reads the sheet first:
Google Drive `download_file_content` with the xlsx export (the connector saves the .xlsx to a file; exact call in
the script's docstring), passed to `refresh_performance.py --sheet <file>`. No service account needed.
If the read fails, the page keeps the last snapshot and its date. Targets only, no data pull:
`python3 tools/build_targets.py --repo . --sheet <file> --rerender`. To fix a gap, set the target in the sheet;
a channel on the page under another row id goes in `ALIAS` in the script.

**Current setup (from Dec 1, 2026): weekly refresh that keeps the page's history and updates only what changed.**
`tools/refresh_performance.py` reads the data already on `hub/performance.html` and rewrites only the last two full
weeks, the last full month and the month before, and month to date (plus its prior). Everything older stays as published.

1. PC, Tuesday 5:00 (Task Scheduler "XP Performance Overview ads pull", `pc/xp_performance/run_ads.ps1`): Amazon Ads API
   daily Ad Spend / Ad Sales (SP + SB + SD, SP attribution set in `config_ads.json`, currently 7d) for every account in
   the budget bot config plus `config_ads.json` extras, merged into `C:\XP\xp_performance\history\ads_daily.json`.
   No Ads API profile: BingO1525, Sidekick/TrainedTo US, Nature Blends UK; Altun has only Zesty Snackz.
   M-D Building Products is in `skip_clients` (its ads run on the Vendor Central store; the Seller profile the PC saw
   returns $0), so it always comes from MerchantSpring per-store calls (Vendor + Seller stores).
2. Claude, Tuesday 6:40 ET (scheduled task tied to the XP PC): stages `history\ads_daily.json`, runs
   `refresh_performance.py --plan` for the date windows and the stores that need MerchantSpring per-store calls, makes
   3 `getSalesByChannels` calls (Total Sales for every store: last week, last full month, month to date, each with its
   prior) and 3 small `getSalesByPeriod` calls per store the PC does not cover (sales and ads), then
   `refresh_performance.py` builds and checks the page. Exit 0 = commit and push; exit 1 = do not publish.
3. Badass Moto stays on MAP (`--raw`, g W / M / D rows for the same windows).

`tools/perf_skip.json` lists accounts whose checks never block the refresh (for example an account whose ads access was
revoked). Their failed checks print as `NOTE: skipped check (...)` lines and the row stays on the page with the data
that is available. Remove the entry when the data is back or the row is retired.

An ad value comes from the PC only when every day of that period is in `ads_daily.json`; otherwise the page keeps
its value. Weeks and months that change source are listed as NOTE lines when PC spend differs from the page by more
than 2%. The full rebuild below (`build_performance.py` from 24 weeks / 24 months of MerchantSpring files) still works
if the page ever needs to be rebuilt from scratch.

Known limit of the PC pull: its Sponsored Brands report (Ads API v3 `sbCampaigns`) leaves out legacy single-ad-group
campaigns, so SB spend can be missing (Dec 1 to 21, 2026: Smart Cookie CA 893 on the PC, 1,486 in MerchantSpring, 1,490 in
Amazon's own reports; TrailHeads US 1.8% short). Rows outside the US also have MerchantSpring ads from the per-store calls:
when the PC total is more than 2% under MerchantSpring the refresh keeps MerchantSpring and prints a NOTE. US rows have no
second source in the refresh; a `getAdvertisingByChannels` call (all stores, one call per window) is the check to add.
Badass Moto is now connected in MerchantSpring (US 120889857, CA 49283444, UK 121025127) but its rows still come from
Marketplace Ad Pros, whose UK sales include VAT; moving the three rows needs a history re-pull.

**MerchantSpring API option (no Claude tokens for the pull).** The XP PC pulls MerchantSpring through its API every Tuesday 6:00
(`pc/xp_performance/`, installed at `C:\XP\xp_performance`, same pattern as `xp_change_audit` and `xp_budget_bot`);
the publish step only builds, checks and pushes:

1. PC: `run_performance.ps1` (Task Scheduler) writes `output\<run date>\` and `perf_bundle_<run date>.zip`:
   `ms\<channelId>_W/_M/_MTD.json`, `manifest.json` (dates, per-store status), `check_month.json` / `check_mtd.json`
   (MerchantSpring's own per-store totals for reconciliation), `pull.log`.
2. Publish: `python3 tools/publish_performance.py --repo . --bundle <run folder or zip> [--raw <Badass Moto MAP folder>]`.
   Exit 0 = commit `hub/performance.html` and `hub/index.html` and push; exit 1 = do not publish, reasons printed.
3. Badass Moto is not in MerchantSpring: until it is, its 6 small MAP queries (below) go in `--raw`, or it shows as not connected.

PC setup (once): copy `pc/xp_performance` to `C:\XP\xp_performance`; `pip install tzdata`; set the key
(`[Environment]::SetEnvironmentVariable("MS_API_KEY", "<key>", "User")`, MerchantSpring > Settings > API, Owner/Admin only);
`run_performance.ps1 -Check`; then `register_task.ps1`. Keep `performance_stores.json` there in sync with `tools/`.

Reference, what the pull does (same calls as the MerchantSpring connector; one call at a time, parallel calls time out):

1. Per store (channel list in `MS_CHANNELS` in `tools/build_performance.py`), one call at a time (parallel calls time out):
   - Seller Central: `getSalesByPeriod`, includeTax=false, interval `w` (23 weeks + previousPeriod) and `M` (12 months + same 12 a year earlier)
   - Vendor Central: `getVendorSalesByPeriod` (orderedRevenue), same windows; `getSalesByPeriod` does not return ordered revenue for vendors
   - Save `{"currency", "rows": [{startTime, endTime, sales, priorSales, adSpend, priorAdSpend, adSales, priorAdSales}]}` as `<channelId>_W.json` / `<channelId>_M.json` in a folder outside the repo
   - Month to date: same tools, interval `d`, from the 1st of the month to yesterday, custom prior = the same days of the month before
     (interval `M` returns the full prior month, so it can't be used here). Save as `<channelId>_MTD.json`, same format.
   - Badass Moto (MAP): `ads_mtd.json` / `sp_mtd.json` with `g='D'` and `k` = `cur` / `prior` for the same two windows
2. `python3 tools/build_performance.py --repo . --ms <ms folder> --raw <MAP folder> --data-end <last Saturday> --mtd-end <yesterday>`
3. New account: add its MerchantSpring channelId to `MS_CHANNELS`.

## Monthly run (10th of each month)

1. Run `xp-monthly-account-review` for the account (MAP data, no manual input).
2. Publish: `python3 tools/publish_monthly.py --repo . --client <client> --brand "<Brand>" --month <yyyy-mm> --review <html> --drive-folder <id> --commit --push`
3. Save the run files (`config.json`, `findings.json`, MAP results) in the client's Drive folder `Source/<yyyy-mm>`.
4. Draft the `#xps-<client>` post (alert counts, lead alert, Home link); send after approval.

## Visibility

GitHub Pages is public to anyone holding a link, including for this public repo. Protection: fixed
random suffix per client, `noindex` on every page, `robots.txt`, a root page that lists nothing.
The Drive link on a page still needs an XP login. Never put notes about people,
pricing or credentials in a page or `links.json`. Raw MAP data stays in Drive.

## One-time setup

Settings → Pages → Source: Deploy from a branch, `main`, `/ (root)`. Needs a repo admin (CEO).

## Account status (first tab of each account's Overview, from Dec 28, 2026)

Opens on every active account before Month to date and Last full month: target met or not, what needs attention ranked by
urgency, yesterday, products under the total (cost too high, too much stock, running out), trend, traffic.
Every trigger is a draft and not approved yet.

- `hub/account-status.js`: the tab. `hub/app.html` loads it and shows the tab only for accounts listed in `hub/status/index.json`.
- `hub/status/<account>.json`: the numbers, open like the rest of the hub. Source: MerchantSpring, by store, data through the date shown.
- Client sentiment, goals, profit, concerns and next steps are in the same files with no password (decided Dec 28, 2026), so anyone
  with the link can read them. Only lines reviewed for a public page are written: no client contact names, no unannounced launches,
  no confidential or legal matters, no call recording links. A new line stays out until someone has reviewed it.
- MerchantSpring answers 0 for days it holds no ad data for, so ads are compared with last year only on days where both years have data.
- The numbers change only when the files are rebuilt. The build runs outside this repo, because its inputs hold client notes.
- When the files are two or more days old the tab says so at the top (built date and the day the numbers stop).
- Stock is MerchantSpring's listing quantity, FBA and merchant-fulfilled (FBM) offers added together, so the tab warns that
  Too much stock can be overstated and Running out missed (Advanced Bionutritionals, Dec 28, 2026: 55,694 units in the file,
  15,148 at FBA). The warning goes away when the build counts `fulfillmentChannel == "FBA"` rows only and sets `prod.stock`
  to `"fba"` in the view.
- Two draft triggers are read more exactly in the tab (`reread` in `hub/account-status.js`) from numbers already in the file:
  "Conversion dropped" with sessions up 30% or more and orders within 15% shows as "Traffic jumped, orders did not follow";
  "Yesterday's sales broke" with the day itself within 10% of the last 4 same weekdays moves down to Weekly review.
  Drop `reread` once the build applies the same rules.
- The hub's top bar and the Overview tabs show the date each source runs to (Performance Overview and Account status are
  refreshed on different days, so their "month to date" differ).

## Weekly Changes (hub/changes.html)

Password-protected page (for Tim and Abe): every account's Sponsored Products and Sponsored Brands changes over the
last 30 days, grouped into work sessions (no gap over 30 minutes; Bulk / tool = 50+ changes at 10+ per minute,
otherwise Hand edits). Click an account for its daily chart and session list, with CSV and print/PDF downloads.
Same AM / PPC / status filters as the Account Hubs page.

Source: Amazon Ads Change History API, pulled on the XP PC by `C:\XP\xp_change_audit\change_audit.py` (read-only,
same API credentials as the budget bot). Amazon's automatic out-of-budget toggles are left out; budget rules are
counted separately. Amazon does not record which user made a change.

- Data: `hub/changes-data.json`, an AES-256-GCM blob the page decrypts in the browser. Never commit unencrypted data.
- Weekly refresh: run the script, copy `output\changes-data.json` into `hub/`, commit and push. The page does not change.
- Page shell, filters and the budget-bot-name → hub-account map: `python3 tools/build_changes.py --repo .`

## Inventory Forecast (accounts/<client>/inventory-forecast.html)

Monthly, every account with a US Seller Central connection in Marketplace Ad Pros (19 as of Dec 2026; Vendor-only
and not-in-MAP accounts are skipped). Top 10 child ASINs by sales in the last 91 days: expected units for the next
3 months, available / inbound at FBA, days of cover, run-out and ship-by dates, units to send, Amazon's minimum level
and ship-in recommendation, charts for the top 3 sellers, and a CSV of the top 100 SKUs by units sold (last 90 days).
Lead time is a fixed 30 days for every account (we do not know each client's); method is in the page footer.

1. Run the three queries in `tools/inventory_sql/` per account (`{TAG}` = client slug, `{PAD}` = filler length that
   forces the result into a saved file: ~1500 for sales, 3000-6000 for inv/invhist; small accounts need more,
   and a reply over ~0.95 MB fails, so lower it there). Scope each call with the account's US Seller Central account_id.
   Collect the saved results into `<raw>/<slug>/{sales,inv,invhist}.json` (rows only).
2. `python3 tools/inventory_assemble.py --repo . --client <slug> --raw <raw>/<slug> --run-date YYYY-MM-DD --sales-through YYYY-MM-DD`
   writes `accounts/<client>/inventory/data-YYYY-MM.json`.
3. `python3 tools/build_inventory_forecast.py accounts/<client>/inventory/data-YYYY-MM.json out.html --chrome-from accounts/advanced-bionutritionals-77c9bffa/repeat-purchase.html`
4. `python3 tools/add_linkbar.py --repo . --client <slug> out.html`, then
   `python3 tools/publish_monthly.py page --repo . --client <slug> --brand "<Brand>" --key inventory-forecast --label "Inventory Forecast" --file out.html --note "..."`

## Account goals (Objective line, Month to date and Last full month)

`hub/goals.json` holds each account's goal from the team's Slack replies, by account folder name without its suffix. `goal` is one line,
`stores` is one line per store. It is public, so internal-only goals, client contact names and unannounced plans stay out. The numbers
and colors on those two pages still use the alerts master sheet's targets, not these goals.

The Account status tab does use the goals (from Dec 29, 2026): where the team gave one, it replaces the sheet's targets for that store, for the
verdict, the ACoS and TACoS alerts and the products judged on cost. "Grow", "increase" or "push" sales is measured as sales against the same
dates last year. Monthly budgets and sales goals are counted by days passed.
"Profitably" or "without losing money" is measured as profit above zero over 30 days, only where product costs are loaded. An account with a goal per store has no goal for the total.
