#!/usr/bin/env python3
"""Config + adapter for one MerchantSpring market. Usage: run_market.py <slug>"""
import json, sys, os
sys.path.insert(0, os.path.expanduser("~/mar_M1/scripts")); import sql_templates as S
M = {
 "trailheads-apparel-uk": dict(mk="UK (GBP)", cur="GBP", sp="1249b192-2485-4df5-ab94-04bca5063fe3", ch="101316755", site="Amazon.co.uk",
   comp=["north face","salomon","nike","odlo","buff","heat holders","under armour","adidas","columbia","headsweats","brooks","asics","puma","new balance","rab","sealskinz","ronhill","karrimor","decathlon","kalenji","on running","saucony","inov8","montane"]),
 "trailheads-apparel-au": dict(mk="AU (AUD)", cur="AUD", sp="0a6a3bdd-fd0c-4dbc-ab4c-7888dd224e14", ch="101316996", site="Amazon.com.au", comp=["hello hanson"]),
}
slug = sys.argv[1]; m = M[slug]; acct = os.path.join("/home/claude/runs/2026-12-markets", slug)
brand = ["trailheads", "trail heads", "trailhead"]
notes = [f"Marketplace: {m['site']} ({m['mk'].split()[0]}); all money figures in {m['cur']}.",
         "Ads data: MerchantSpring (Amazon Ads reports); total sales: Seller Central Business Reports.",
         "This marketplace has no Amazon Ads profile in the usual reporting connection, so ad metrics come from the campaign, keyword, search term and advertised product reports as aggregated window totals.",
         "Not available for this marketplace: daily and weekly ad granularity (13-week charts and table), Sponsored Products placement split, Amazon budget recommendations (time in budget), Sponsored Brands Video split (Sponsored Brands is shown as one row), search-term counts by campaign, and auto-campaign target rows (zero-order targets cover manual keywords and product targets only).",
         "Ad-type gap check runs on 30-day windows (no daily data): an ad type is flagged only when it had no spend in the whole last 30 days.",
         "Sponsored Brands keyword rows cover only part of Sponsored Brands spend in this source; the strategy mix is Sponsored Products targets plus those Sponsored Brands keyword rows.",
         "Bulk files were checked against report data only (no live campaign list for this marketplace)."]
cfg = S.init_config(os.path.join(acct, "config.json"), "2026-12-03", slug=slug, display_brand="TrailHeads", marketplace=m["mk"],
                    ads_account_id=f"merchantspring:{m['ch']}", sp_account_id=m["sp"], brand_terms=brand, competitor_terms=m["comp"],
                    product_terms=["adrenaline series"], notes=notes)
json.dump(m, open(os.path.join(acct, "market.json"), "w"))
print(json.dumps({k: cfg[k] for k in ("l30", "p30", "ly", "lag", "marketplace")}))
