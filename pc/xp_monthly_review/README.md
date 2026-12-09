# XP Monthly Account Review: scheduled local run (v4)

Runs on the XP PC from C:\XP\xp_monthly_review. Batches on the 5th, 10th and 15th (Task Scheduler), no Claude tokens.
Setup and checks: SETUP.md. Account list, batches, sheets and terms: review_config.json.

| File | Role |
|---|---|
| monthly_review.py | Runner: per account x market, pulls, builds, sheet, publish, Slack |
| ms_sc.py | MerchantSpring -> Seller Central files (same shapes as the MAP run) |
| sheet/data_sheet.py, sheet/build_account_sheet.py | Account data sheet workbook and push to Google Sheets |
| publish.py | Page trim + sheet links, hub publish (one commit per batch) |
| notify.py | XP Performance Bot posts: client alert channels + #xps-alerts summary |
| history_seed/ | Monthly ad totals from the Dec 2026 pages, used once to seed the 24-month trend |
| register_tasks.ps1 | Registers the three monthly tasks |

The review scripts themselves (compute_account.py, bulk_actions.py, build_account_review.py, sql_templates.py) are read from the hub repo clone (C:\XP\Monthly-Audits), so a change pushed to the repo is used by the next run. The PC copy of this folder is the deployed one; keep it in step with pc/xp_monthly_review in the repo.
