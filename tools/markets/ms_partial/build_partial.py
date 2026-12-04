#!/usr/bin/env python3
"""Build a partial Monthly Account Review (EU marketplaces, EUR) with the standard builder.

Usage: python3 build_partial.py <account_dir> <out.html>
Uses scripts/build_account_review.py unchanged for layout, tabs, CSS, charts and captions,
and overrides only what a partial review needs: EUR formatting, a partial-review data note
at the top of Overview, and "not available" blocks (with the reason) for Wasted Spend,
Harvest search terms, placements, budgets and any Seller Central part missing.
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "scripts"))
import build_account_review as B           # noqa: E402

acct, out = sys.argv[1], sys.argv[2]
F = json.load(open(os.path.join(acct, "findings.json")))
cfg = json.load(open(os.path.join(acct, "config.json")))
X = json.load(open(os.path.join(acct, "ms_extra.json")))
esc = B.esc
TLD = "de" if "Amazon.de" in cfg["marketplace"] else "fr"


def money(v, d=0):
    return "—" if v is None else (f"-€{abs(v):,.{d}f}" if v < 0 else f"€{v:,.{d}f}")
B.money = money
B.SECTION_SOURCES.update({
    "ad_spend": "Amazon Ads campaign, keyword and product target reports",
    "strategy": "Amazon Ads keyword, product target, campaign and advertised product reports",
    "campaigns": "Amazon Ads campaign and keyword reports",
    "harvest": "Brand Analytics Search Query Performance; Amazon Ads keyword reports",
    "budgets": "Seller Central Business Reports",
    "products": "Amazon Ads advertised product reports; Seller Central Business Reports and FBA inventory planning report" if X["sales_source"] == "map" else "Amazon Ads advertised product reports",
})

PARTIAL = ("Partial review: search-term data not available for this marketplace this month; "
           "Wasted Spend and Harvest are not included.")


def na_card(title, why):
    return f'<div class="card"><h3>{esc(title)}</h3><p class="sub">Not available: {esc(why)}.</p></div>'


_ov = B.tab_overview
def tab_overview(f):
    h = _ov(f)
    h = re.sub(r" Wasted spend and harvest use the conversion-complete window \([^)]*\)\.", " Wasted spend and harvest are not part of this partial review.", h)
    return h.replace("<h2>Overview</h2>", f'<h2>Overview</h2>\n  <div class="card"><h3>Data note</h3><p class="sub" style="margin:0">{esc(PARTIAL)}</p></div>', 1)
B.tab_overview = tab_overview


def tab_ad_spend(f):
    a = f["allocation"]
    pl = na_card("Sponsored Products by Placement", "placement reports are not in the MerchantSpring data for this marketplace")
    return f"""
<section id="ad_spend">
  <h2>Ad Spend Allocation</h2>
  <p class="note">Last 30 days vs prior 30 days. Every ad type and match type is listed, including those with no spend.</p>
  {B.alloc_block("By Ad Type", a["ad_type"], '<p class="sub">Sponsored Brands Video is not split out in this data source: video campaigns are included in Sponsored Brands, and the Sponsored Brands Video row shows no spend for that reason.</p>')}
  {B.alloc_block("Sponsored Products by Match Type", a["targeting"], '<p class="sub">Product Targeting covers ASIN and category targets. Auto is counted at campaign level; manual match types come from keyword and target reports (coverage in the Overview data notes).</p>')}
  {pl}
</section>"""
B.tab_ad_spend = tab_ad_spend


def tab_wasted(f):
    return f"""
<section id="wasted">
  <h2>Wasted Spend</h2>
  {na_card("Wasted Spend", f["waste"]["reason"])}
  <div class="card"><h3>Bulk upload file</h3><p class="sub">Not available: negative keywords and negative product targets are built from search terms, so no negatives file was produced.</p></div>
</section>"""
B.tab_wasted = tab_wasted


def tab_harvest(f):
    h = f["harvest"]; sq = h.get("sqp")
    sqp_html = na_card("Search Query Performance", "Brand Analytics Search Query Performance is not in the data pulled for this marketplace")
    if sq:
        cov_cls = {"Exact": "pill-ok", "Phrase": "pill-STRONG", "Broad": "pill-STRONG", "None": "pill-flag"}
        rows = [[esc(x["query"]), B.num(x["volume"]), B.num(x["market_purchases"]), B.num(x["brand_purchases"]), B.pct(x["purchase_share"], 2),
                 B.pct(x["click_share"], 2), B.pct(x["impr_share"], 2), f'<span class="pill {cov_cls[x["keyword_coverage"]]}">{x["keyword_coverage"]}</span>']
                for x in sq["top_generic"]]
        t = B.table([("Search Query", 0), ("Search Volume", 1), ("Market Purchases", 1), ("Brand Purchases", 1), ("Purchase Share", 1),
                     ("Click Share", 1), ("Impr. Share", 1), ("Keyword Coverage", 0)], rows)
        cc = sq["coverage_counts"]; n = len(sq["top_generic"])
        wk = "week" if sq["window"][0] == sq["window"][1] else f"weeks {sq['window'][0]} to {sq['window'][1]}, last week"
        sqp_html = f"""<div class="card"><h3>Search Query Performance: top non-branded queries by market purchases</h3>
  <p class="note" style="margin:0 0 10px">Brand Analytics, {wk} ending {sq['window'][1]}. Of the top {n} non-branded queries: {cc['Exact']} on Exact, {cc['Phrase']} reached by Phrase, {cc['Broad']} by Broad, {cc['None']} with no keyword coverage ({B.num(sq['uncovered_generic_purchases'])} market purchases).</p>
  {t}
  <p class="sub">Keyword coverage checks the {sq.get('checked_keywords', 0):,} enabled Sponsored Products keywords in the last-30-day keyword report. Ad spend per query needs the search term report, which is not available for this marketplace.</p></div>"""
    return f"""
<section id="harvest">
  <h2>Harvest</h2>
  {na_card("Converting search terms not yet on Exact keywords or ASIN targets", h["reason"])}
  {sqp_html}
  <div class="card"><h3>Bulk upload files</h3><p class="sub">Not available: both harvest files (search terms and Search Query Performance) are checked against search-term data and live Amazon Ads state, neither of which is available for this marketplace.</p></div>
</section>"""
B.tab_harvest = tab_harvest

_pr = B.tab_products
def tab_products(f):
    h = _pr(f)
    if not f["inventory"]:
        h = h.replace("Not available: Seller Central is not connected for this account.",
                      "Not available: FBA inventory is not in the MerchantSpring data for this marketplace.")
    h = h.replace("of Sponsored Products spend.</p>",
                  "of Sponsored Products spend." + ("" if F["meta"].get("has_sc") and any(p["total_sales_l30"] for p in f["products"]) else
                                                   " Per-ASIN total sales, price and unit session % are not in the data pulled for this marketplace.") + "</p>", 1)
    return h
B.tab_products = tab_products

_bu = B.tab_budgets
def tab_budgets(f):
    h = _bu(f)
    h = re.sub(r'<div class="card"><h3>Budget-constrained campaigns.*?</div>',
               na_card("Budget-constrained campaigns", f["budgets"]["reason"])
               + '<div class="card"><h3>Bulk upload file</h3><p class="sub">Not available: the budget file is built from Amazon budget recommendations, so no budget file was produced.</p></div>',
               h, count=1, flags=re.S)
    q = f["q4"]
    if not f["inventory"]:
        h = re.sub(r'<div class="s">All tracked SKUs, plus — inbound \(snapshot [^)]*\)</div>',
                   '<div class="s">Not available: FBA inventory is not in the data for this marketplace</div>', h)
    if q and not q["ly_top_days"]:
        h = re.sub(r'<div class="card"><h3>Last Year: top sales days in Q4</h3>.*?</div>',
                   na_card("Last Year: top sales days in Q4", "the Seller Central feed for this marketplace reports sales in weekly batches, so single days are not available"),
                   h, count=1, flags=re.S)
    return h
B.tab_budgets = tab_budgets

_hb = B.H.head_block
def head_block(links, *a, **k):
    for it in links["items"]:
        if it["key"] == "seller_central":
            it["url"] = "https://sellercentral-europe.amazon.com"
        if it["key"] == "ads_console":
            it["url"] = f"https://advertising.amazon.{TLD}"
    return _hb(links, *a, **k)
B.H.head_block = head_block

B.build(os.path.join(acct, "findings.json"), out, B.B.LOGO_HERO)

# ---- post-process: EUR on chart axes (combo_chart hard-codes $), footer windows that do not apply
doc = open(out).read()
parts = re.split(r"(<script\b.*?</script>)", doc, flags=re.S)
parts = [p if p.startswith("<script") else re.sub(r"\$(?=-?[\d])", "€", p) for p in parts]
doc = "".join(parts)
doc = re.sub(r"<div><b>Wasted spend &amp; harvest \(conversion-complete\):</b>[^<]*</div>",
             "<div><b>Wasted spend &amp; harvest:</b> not available (search term report)</div>", doc)
doc = re.sub(r"<div><b>Budget check \(Amazon, 7 days\):</b>[^<]*</div>", "<div><b>Budget check:</b> not available</div>", doc)
open(out, "w").write(doc)
print("[done]", out, "remaining $ outside scripts:", sum(p.count("$") for p in parts if not p.startswith("<script")))
