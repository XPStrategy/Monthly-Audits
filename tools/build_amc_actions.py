#!/usr/bin/env python3
"""Build the AMC Actions page (amc-actions.html) for one account from actions.json (tools/amc_actions/compute.py).

Fifth page in the account's AMC section: same XP header, links bar, Pages switcher and footer as the
four AMC data pages. Unlike those, this page carries an Observation / Diagnosis / Recommendation block
per report: it is the action layer (internal, account managers only).

Usage: python3 tools/build_amc_actions.py --actions <run>/actions.json --out <run>/pages/amc-actions.html
"""
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build_account_review as R                                   # noqa: E402
from build_account_review import B, H, esc, table                  # noqa: E402

CSS = """
.aa-kpis { display:grid; grid-template-columns: repeat(4, 1fr); gap:12px; margin: 6px 0 18px; }
@media (max-width: 900px) { .aa-kpis { grid-template-columns: repeat(2, 1fr); } }
.aa-k { background:#fff; border:1px solid %(border)s; border-radius:6px; padding:12px 14px; }
.aa-k .l { font-size:11.5px; text-transform:uppercase; letter-spacing:.04em; color:%(muted)s; }
.aa-k .v { font-size:22px; font-weight:600; color:%(dark)s; margin-top:4px; }
.aa-odr { display:grid; grid-template-columns: 1fr 1fr 1fr; gap:12px; margin: 6px 0 16px; }
@media (max-width: 900px) { .aa-odr { grid-template-columns: 1fr; } }
.aa-odr > div { background:#fff; border:1px solid %(border)s; border-radius:6px; padding:12px 14px; font-size:13.5px; line-height:1.5; }
.aa-odr h4 { font-size:11.5px; text-transform:uppercase; letter-spacing:.04em; color:%(muted)s; margin-bottom:6px; }
.aa-odr .rec { border-left:4px solid %(accent)s; }
.aa-sum td:first-child { white-space:nowrap; font-weight:600; }
.aa-note { font-size:12.5px; color:%(muted)s; margin: 4px 0 12px; }
.aa-tag { display:inline-block; padding:1px 7px; border-radius:3px; font-size:11px; font-weight:600; color:#fff; }
""" % dict(border=B.BORDER, muted=B.MUTED, dark=B.DARK, accent=B.ACCENT)

TAG = {"BID DOWN": "#b4553d", "HARVEST": "#3c7a4a", "LOWER BID": "#c58b2a", "WATCH": "#8a8f98"}
INTRO = {
    "funnel": "Shoppers our ads reached, split by how far they got: product page, cart, purchase. Pools are mutually exclusive.",
    "attribution": "Each buyer's first order in the window credited across Sponsored Products, Brands and Display under four models, 14-day lookback.",
    "brand": "Each buyer's search-term clicks in the 30 days before their first order: branded only, generic only, or one before the other.",
    "terms": "Search terms with 25+ attributed buyers: buyers, new-to-brand buyers and the term's full spend. Actions follow the library rules.",
    "daypart": "Spend and click-attributed sales by 4-hour band (advertiser local time). Ratio = band ACOS / ad type ACOS.",
    "repeat": "Days between purchases of the same ASIN and one-time buyers by days since their only order (non-Subscribe & Save).",
    "events": "New-to-brand customers grouped by the day they were won; repeat compared at a horizon both cohorts reached.",
    "basket": "What buyers of one ASIN bought next, and how soon (own ASINs only).",
    "organic": "Purchases split by whether the shopper saw an ad in the 28 days before (Flexible Shopping Insights).",
    "ltv": "All Amazon store purchases of the brand (Amazon Retail Purchases), by first-purchase month.",
}
HEADS = {
    "funnel": [("Pool", 0), ("Shoppers", 1), ("Clicked an ad", 1), ("Ad spend on them", 1), ("Sales", 1)],
    "funnel_asin": [("ASIN", 0), ("Page viewers", 1), ("Carted", 1), ("Bought", 1), ("Carted, did not buy", 1), ("Cart → buy", 1)],
    "attribution": [("Ad type", 0), ("Spend", 1), ("Share", 1), ("Buyers · last click", 1), ("Buyers · first touch", 1), ("Buyers · linear", 1), ("Cost/buyer · last click", 1), ("Cost/buyer · linear", 1)],
    "brand": [("Journey", 0), ("Buyers", 1), ("New-to-brand", 1), ("Also searched brand", 1), ("Sales", 1), ("Branded click cost", 1), ("Generic click cost", 1)],
    "terms": [("Action", 0), ("Search term", 0), ("Ad", 0), ("Type", 0), ("Buyers", 1), ("NTB buyers", 1), ("NTB share", 1), ("Term spend", 1), ("Cost per NTB buyer", 1)],
    "daypart": [("Ad", 0), ("Band", 0), ("Spend", 1), ("Share of ad spend", 1), ("Sales", 1), ("ACOS", 1), ("Ratio", 1)],
    "repeat": [("ASIN", 0), ("Buyers", 1), ("Repeat share", 1), ("Median gap", 1), ("Lapsed 31–60d", 1), ("61–90d", 1), ("91–180d", 1), ("181d+", 1)],
    "events": [("Cohort", 0), ("Customers", 1), ("First order", 1), ("Horizon", 1), ("Repeat", 1), ("Baseline repeat", 1), ("vs baseline", 1)],
    "basket": [("Bought first", 0), ("Bought next", 0), ("Customers", 1), ("Attach rate", 1), ("Avg days", 1)],
    "basket_same": [("ASIN", 0), ("Bought with", 0), ("Customers", 1)],
    "organic": [("Month", 0), ("Ad spend", 1), ("Ad-exposed sales", 1), ("No-exposure sales", 1), ("No-exposure share", 1)],
    "ltv": [("Cohort", 0), ("Customers", 1), ("Bought again", 1), ("First 30 days / customer", 1), ("Days 31–365 / customer", 1)],
}
SOURCES = {
    "funnel": "AMC conversions joined to Sponsored Ads traffic", "attribution": "AMC conversions and Sponsored Ads traffic",
    "brand": "AMC conversions, attributed events and Sponsored Ads search-term clicks", "terms": "AMC attributed events joined to Sponsored Ads search-term clicks",
    "daypart": "AMC Sponsored Ads traffic and attributed events (traffic time)", "repeat": "AMC conversions (orders, Subscribe & Save)",
    "events": "AMC attributed events (new-to-brand) and conversions", "basket": "AMC conversions (orders)",
    "organic": "AMC Flexible Shopping Insights (conversions_all)", "ltv": "AMC Amazon Retail Purchases",
}


def odr(x):
    return (f'<div class="aa-odr"><div><h4>Observation</h4>{esc(x["o"])}</div><div><h4>Diagnosis</h4>{esc(x["d"])}</div>'
            f'<div class="rec"><h4>Recommendation</h4>{esc(x["r"])}</div></div>')


def tagged(rows):
    return [[f'<span class="aa-tag" style="background:{TAG.get(r[0], "#888")}">{esc(r[0])}</span>'] + [esc(c) for c in r[1:]] for r in rows]


def plain(rows):
    return [[esc(c) for c in r] for r in rows]


def section(x):
    k = x["key"]; body = odr(x)
    if k == "funnel":
        body = '<div class="aa-kpis">' + "".join(f'<div class="aa-k"><div class="l">{esc(l)}</div><div class="v">{esc(v)}</div></div>' for l, v in x["kpi"]) + "</div>" + body
        body += table(HEADS["funnel"], plain(x["pools"])) + "<h3>ASINs with the most carts left behind</h3>" + table(HEADS["funnel_asin"], plain(x["asins"]))
    elif k == "terms":
        body += table(HEADS["terms"], tagged(x["table"]))
    elif k == "basket":
        body += table(HEADS["basket"], plain(x["table"]))
        if x.get("same"):
            body += "<h3>Bought in the same order</h3>" + table(HEADS["basket_same"], plain(x["same"]))
    elif x.get("table"):
        body += table(HEADS[k], plain(x["table"]))
    R.SECTION_SOURCES["aa_" + k] = SOURCES.get(k, "Amazon Marketing Cloud")
    html = f'<section id="aa_{k}"><h2>{esc(x["title"])}</h2><p class="aa-note">{esc(INTRO.get(k, ""))}</p>{body}</section>'
    return R.add_source_captions(html, True)


def summary(F):
    rows = [[f'<a href="#aa_{x["key"]}">{esc(x["title"])}</a>', esc(x["r"])] for x in F]
    return ('<section id="aa_summary"><h2>Action summary</h2><p class="aa-note">One line per report. Details, numbers and the rule behind each '
            'recommendation are in the sections below.</p>' + table([("Report", 0), ("Recommendation", 0)], rows, cls="data compact aa-sum") + "</section>")


def build(actions, out, logo=B.LOGO_HERO):
    a = json.load(open(actions)); m = a["meta"]; F = a["findings"]
    lb = R.load_logo_b64(logo)
    nav = "".join(f'<li><a href="#aa_{x["key"]}">{esc(x["title"].split(" (")[0])}</a></li>' for x in F)
    links = {"items": [{"key": "drive_folder", "label": "Drive folder", "group": "client", "url": None},
                       {"key": "seller_central", "label": "Seller Central", "group": "client", "url": "https://sellercentral.amazon.com"},
                       {"key": "ads_console", "label": "Ads console", "group": "client", "url": "https://advertising.amazon.com"}],
             "client_files": [], "pages": []}
    dates = "".join(f"<div><b>{esc(k)}:</b> {esc(v)}</div>" for k, v in m["windows_footer"])
    notes = "".join(f"<li>{esc(n)}</li>" for n in m.get("notes", []))
    body = (f'<p class="aa-note">Amazon Marketing Cloud · {esc(m["brand"])} · action layer on top of the AMC data pages. '
            "Recommendations follow fixed rules; none of these reports proves incrementality, which needs a holdout test.</p>"
            + summary(F) + "".join(section(x) for x in F)
            + (f'<h3>Data notes</h3><ul class="aa-note" style="margin-left:18px">{notes}</ul>' if notes else ""))
    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{esc(m['brand'])} — AMC Actions</title>
<style>{R.BASE_CSS}{R.EXTRA_CSS}{CSS}{H.HEADER_CSS}</style></head><body>
{H.head_block(links, m["brand"], lb, m['marketplace'], m['pulled'], extra_bar=f'<nav class="tabs"><ul><li><a href="#aa_summary">Summary</a></li>{nav}</ul></nav>', period=m['period'])}
<main>{body}</main>
<footer><div class="foot-dates">{dates}</div><div class="disclaimer">{B.DISCLAIMER}</div>
<div style="margin-top:10px;opacity:0.6;">{B.BRAND_NAME} &middot; {esc(m['brand'])} &middot; AMC Actions &middot; {m['pulled']}</div></footer>
{H.scripts_block(links)}
</body></html>"""
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    open(out, "w").write(doc)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--actions", required=True); ap.add_argument("--out", required=True)
    x = ap.parse_args()
    print("[done]", build(x.actions, x.out))
