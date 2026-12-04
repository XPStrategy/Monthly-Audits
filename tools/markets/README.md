# Non-US market reviews

How the December 2026 non-US Monthly Account Reviews were built, and which route each market takes. Pages are published per account as `accounts/<slug>/<yyyy-mm>-<mkt>.html` (key `2026-12-ca`, `2026-12-uk`, ...) with `tools/publish_monthly.py page`; the hub links them from the account's market row (`tools/markets.json`).

## Currency and local links (root scripts)

`compute_account.py`, `build_account_review.py`, `bulk_actions.py` and `bulk_render.py` read `currency` from `config.json` (USD, CAD, GBP, EUR, AUD, MXN → $, C$, £, €, A$, MX$). Leave it out for US accounts: output is identical to before (checked by rebuilding a US and a CA review, 0 changed lines). `sales_source: "orders"` in config switches the source captions to Amazon order data when total sales come from outside Seller Central reports. The Seller Central link follows the marketplace (US, CA, MX, UK, DE, FR, AU).

Rule thresholds ($100+ no-order campaigns, $1,000 product push, etc.) apply as the same number in local currency.

## Routes by market (source check of 2026-12-04)

| Route | Markets | Ads data | Total sales / inventory | Folder |
|---|---|---|---|---|
| MAP, standard skill | Badass Moto CA, Badass Moto UK, TrailHeads CA | MAP | MAP Seller Central | root scripts |
| MAP ads + MerchantSpring sales | Smart Cookie CA, Ultimate Washer CA | MAP | MerchantSpring `getSalesByPeriod` (native currency) | `helpers/ms_to_sc.py` |
| MerchantSpring ads + MAP sales | TrailHeads UK, TrailHeads AU | MerchantSpring | MAP Seller Central | `ms_ads/` |
| MerchantSpring only | Nature Blends UK, Smart Cookie UK | MerchantSpring | MerchantSpring | `ms_full/` |
| Partial (no search terms) | Displate DE, Displate FR, TrailHeads DE | MerchantSpring (campaigns, keywords, products) | MerchantSpring; TrailHeads DE inventory from MAP | `ms_partial/` |
| No review | Sidekick CA | none (MAP brand TrainedTo off, no ads in MerchantSpring) | MerchantSpring | — |

What each source cannot give (2026-12-04):

- **MAP**: no EU/AU ads profiles for Displate, TrailHeads, Smart Cookie; no Seller Central for Displate DE/FR, Smart Cookie, Sidekick, Ultimate Washer; Nature Blends (Fs-ecomm) and TrainedTo brands are turned off; TrailHeads CA ads end 2026-11-18.
- **MerchantSpring**: `getAdvertisingSearchTerms` returns HTTP 500 for EUR channels (Displate DE, Displate FR, TrailHeads DE); no placement, budget-recommendation, daily ad or FBA inventory data; search terms come without campaign/ad group, so negatives files cannot be built and harvest rows cannot be assigned to an ASIN; no Badass Moto UK store; Sidekick CA has no ad data.
- **Amazon Ads MCP**: entity queries reach North America profiles only (UK, DE, AU return "Profile not found"); global-account reports can be requested but the download link is blocked from the cloud workspace and creation throttles after about two requests.

## Notes on the adapter folders

These are the working versions from the December run. They read MerchantSpring results saved to disk (`ms_raw/`) and write the same JSON files `compute_account.py` expects; each script's docstring lists its inputs. Some still carry December paths (`/home/claude/runs/2026-12-markets`, run date 2026-12-03) and read Claude tool-result files from `/tmp/claude-tool-results/`: change those at the top of the script before the next run.

- `ms_ads/ms_adapter.py convert | postcompute | postbulk` and `ms_build.py` (adds "not available" cards and the currency symbol around the standard builder).
- `ms_full/ms_adapter.py` plus `run_market.py` (seller files from MerchantSpring as well; the merge/grab scripts collect paged results).
- `ms_partial/ms_adapter.py`, `partial.py`, `build_partial.py` (orders and ad-type split from campaign reports, "not available" blocks, EU links).
- `helpers/ms_to_sc.py` writes `sc_monthly` / `sc_windows` from MerchantSpring daily sales.

Next step that removes most of this: connect the EU/AU ads profiles and Seller Central accounts in MAP (Displate, TrailHeads, Smart Cookie, Nature Blends), so every market runs through the standard skill.
