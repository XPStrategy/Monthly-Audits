# XP Monthly Account Review: scheduled run on the PC (one-time setup)

The monthly reviews run on the XP PC (C:\XP\xp_monthly_review), like the budget bot and the Performance Overview pull. No Claude session or tokens are used.

| Day of month (6:10 AM) | Batch | Accounts (markets stay together) |
|---|---|---|
| 5th | 1 | Advanced Bionutritionals, Boroux, Inglesina, Leading Choice, Nutrivein, Sidekick, Spring Mount, TrailHeads (US, CA, UK, DE, AU), Ultimate Footwear |
| 10th | 2 | Badass Moto (US, CA, UK), Cosmo, Joe's Trends, M-D Building (Reliable Home), SavonGoods, SkySail, Smart Cookie (US, CA, UK), Steam Clip, VersaGroup |
| 15th | 3 | BingO1525, Displate (US, DE, FR), DZG, Kensington, Nature Blends UK, ShineWater, Southern Dental, Turmskin, Ultimate Washer (US, CA) |

All three batches cover the same window: L30 is the 30 days ending 3 days before the 3rd of the month (the last full month), the same as the Claude runs. Batches only spread the processing load.

Each account: MerchantSpring (Seller Central data) + Amazon Ads API (ad reports) -> review scripts from the hub repo -> account data sheet (Google Sheet) -> page trimmed and linked to the sheet -> published to the hub (one commit per batch) -> XP Performance Bot posts in the client alert channel, plus one batch summary in #xps-alerts.

## 1. Python packages (PowerShell)

```
cd C:\XP\xp_monthly_review
py -3 -m pip install -r requirements.txt
py -3 -m playwright install chromium
```
Playwright renders the page PDFs at publish time.

## 2. Hub repo clone (the run owns this folder; never edit files in it)

```
cd C:\XP
git clone https://github.com/XPStrategy/Monthly-Audits.git
```
The run resets this clone to origin/main before it builds and before it publishes, so the review scripts are always the latest ones in the repo.

## 3. GitHub token (push to the hub)

1. GitHub > Settings > Developer settings > Personal access tokens > Fine-grained tokens > Generate new token.
2. Resource owner: XPStrategy. Repository access: Only select repositories > Monthly-Audits.
3. Permissions > Repository permissions > Contents: Read and write. Expiration: up to the org's maximum (set a reminder to renew).
4. Save the token in `C:\XP\secrets\github_token.txt` (one line, nothing else). Keep C:\XP\secrets out of any shared or synced folder.

## 4. Google service account (writes the account data sheets)

1. console.cloud.google.com > create or pick a project (e.g. "XP Strategy automation").
2. APIs & Services > Library: enable **Google Drive API** and **Google Sheets API**.
3. IAM & Admin > Service accounts > Create: name `xp-monthly-review`. No roles needed.
4. Open it > Keys > Add key > JSON. Save the file as `C:\XP\secrets\xp-monthly-review-sa.json`.
5. In Google Drive, share the **XP Strategy - Internal Audits** folder with the service account's email (`xp-monthly-review@<project>.iam.gserviceaccount.com`) as **Editor**.

The service account replaces the content of each existing sheet (same file, same link). It cannot create files, so every account x market needs its "[DATA] <Account> <Market> - XP Strategy" sheet to exist, with its id in `sheet_id` in review_config.json. Accounts without one still get their review; the page keeps its full tables and the Slack summary says "no data sheet".

## 5. Slack

The posts come from the XP Performance Bot (token already in C:\XP\xp_tacos_bot\config.json). Client channels come from `channels` in C:\XP\xp_budget_bot\config.json (fallback `fallback_channels`). The bot joins public channels by itself; **invite it to any private client channel** (`/invite @XP Performance Bot`).

## 6. Check before the first scheduled run

```
cd C:\XP\xp_monthly_review
run_review.bat --windows
run_review.bat --only "Advanced Bionutritionals" --no-publish --dry-slack
type logs\last_run.log
```
The second command pulls MerchantSpring and the Ads API, builds the page and the data-sheet workbook (runs\<month>\advanced-bionutritionals\), and writes the Slack text to the log without posting or publishing. Then one live account:
```
run_review.bat --only "Advanced Bionutritionals"
```

## 7. Register the three monthly tasks

```
powershell -ExecutionPolicy Bypass -File C:\XP\xp_monthly_review\register_tasks.ps1
```
Tasks: "XP Monthly Review batch 1/2/3" on the 5th/10th/15th at 6:10 AM, with wake-to-run and run-as-soon-as-possible if the PC was off. Re-run a failed account by hand: `run_review.bat --only "<account key>"` (markets: `"Badass Moto|CA"`, or `"Badass Moto*"` for every market).

## 8. Review once per account in review_config.json

- `brand_terms`, `competitor_terms`, `product_terms`: they decide the Strategy split (Brand Defense, Competitor Conquest, Generic). Brands from MerchantSpring are added to brand_terms on each run (`auto_brand_terms`). Competitor lists are empty except where set: add the main competitor brands.
- `profile_id`: set for markets the run cannot resolve. UK, DE, FR and AU are looked up by `profile_name` in the Ads API profile list; if the login has no access there, the market is skipped and listed in the #xps-alerts summary.
- VersaGroup uses profile 886650556744187 (Seller Central side). Check it is the profile the December review used.

## Data notes (also shown on each page)

MerchantSpring has no sessions by ASIN, no inbound or reserved stock, no FBA health or ship-in recommendations, and SQP is monthly (last full month; the harvest list uses the last two months). Those fields are blank on the page and in the sheet. Vendor accounts (Inglesina, M-D Building) get total sales and units only.
The 24-month ad trend: Amazon keeps about 95 days, so each run adds to history\<account>\daily.json. The first run seeds months older than that from the monthly totals of the December 2026 page (history_seed\).
