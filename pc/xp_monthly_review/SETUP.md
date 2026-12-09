# XP Monthly Account Review: scheduled run (one-time setup)

Same split as the Performance Overview: the PC pulls and builds (no Claude tokens), a scheduled Claude task publishes, the XP Performance Bot posts.

| Day of month | PC build (1:10 AM) | Claude publish (9:10 AM ET) | Slack (12:10 PM, retry 3:40 PM) |
|---|---|---|---|
| 5th | batch 1 | batch 1 | batch 1 |
| 10th | batch 2 | batch 2 | batch 2 |
| 15th | batch 3 | batch 3 | batch 3 |

Batches (markets stay together):
- 1: Advanced Bionutritionals, Boroux, Inglesina, Leading Choice, Nutrivein, Sidekick, Spring Mount, TrailHeads (US, CA, UK, DE, AU), Ultimate Footwear
- 2: Badass Moto (US, CA, UK), Cosmo, Joe's Trends, M-D Building (Reliable Home), SavonGoods, SkySail, Smart Cookie (US, CA, UK), Steam Clip, VersaGroup
- 3: BingO1525, Displate (US, DE, FR), DZG, Kensington, Nature Blends UK, ShineWater, Southern Dental, Turmskin, Ultimate Washer (US, CA)

All batches use windows from the 3rd of the month: L30 = the last full month, as in the Claude runs.

**PC build** (`run_review.bat --batch N`): MerchantSpring (Seller Central data) + Amazon Ads API -> review scripts from the hub clone -> page, bulk files, data-sheet workbook per account -> `runs\<yyyy-mm>\outbox_bN.json` (the hand-off).
**Claude publish** (scheduled task tied to this PC): reads the hand-off, creates each account's "[DATA] <Account> <Market> <yyyy-mm> - XP Strategy" Google Sheet from its workbook in the client's Drive folder, trims the page and links it to that sheet, publishes to the hub (one commit), writes `outbox_bN_published.json` back here.
**Slack** (`run_review.bat --batch N --notify`): once the batch is published, the XP Performance Bot posts each review in its client alert channel and a batch summary in #xps-alerts. It posts once; if Claude has not published yet, it waits for the next check.

## Steps

1. Python packages (done Dec 9): `py -3 -m pip install -r requirements.txt` and `py -3 -m playwright install chromium`.
2. Hub repo clone (done Dec 9): `C:\XP\Monthly-Audits`. The run resets it to origin/main before building, so never edit files there.
3. Slack: invite the XP Performance Bot to any private client channel (`/invite @XP Performance Bot`). Client channels come from `channels` in C:\XP\xp_budget_bot\config.json.
4. Test one account, build only:
   ```
   cd C:\XP\xp_monthly_review
   run_review.bat --only "Advanced Bionutritionals" --no-publish --dry-slack
   type logs\last_run.log
   ```
5. Register the Windows tasks:
   ```
   powershell -ExecutionPolicy Bypass -File C:\XP\xp_monthly_review\register_tasks.ps1
   ```
   Tasks: "XP Monthly Review batch N build" and "XP Monthly Review batch N Slack" (N = 1, 2, 3).

Re-run one account by hand: `run_review.bat --only "<account key>"` (markets: `"Badass Moto|CA"`, all markets `"Badass Moto*"`). That writes `outbox_manual.json`; ask Claude to publish the manual hand-off, then run `run_review.bat --notify` for Slack.

## Review once in review_config.json
- `brand_terms`, `competitor_terms`, `product_terms` decide the Strategy split. Brands from MerchantSpring are added to brand_terms each run. Competitor lists are mostly empty.
- `profile_id` for markets the run cannot resolve. UK, DE, FR and AU are looked up by `profile_name`; if the Ads login cannot see them, the market is skipped and listed in #xps-alerts.
- VersaGroup uses profile 886650556744187 (Seller Central side).

## Data notes
MerchantSpring has no sessions by ASIN, no inbound or reserved stock, no FBA health or ship-in recommendations, and SQP is monthly. Those fields are blank on the page and in the sheet (decision Dec 9: keep the gaps). Vendor accounts (Inglesina, M-D Building) get total sales and units only and no data sheet.
24-month ad trend: Amazon keeps about 95 days, so each run adds to history\<account>\daily.json; the first run seeds older months from the December 2026 page (history_seed\).

`publish_mode` "pc" in review_config.json is the alternative (GitHub token + Google service account on this PC, no Claude step); not set up.
