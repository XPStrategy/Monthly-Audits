#!/usr/bin/env python3
"""Build the Monthly Account Review page for a MerchantSpring-sourced market with the unchanged
build_account_review.py, adding only: 'not available' cards for sections the ads source cannot fill
(placements, weekly ad detail, Amazon budget recommendations) and the marketplace currency symbol.

Usage: python3 ms_build.py --findings <acct>/findings.json --out <acct>/<slug>.html --currency GBP
"""
import argparse, os, re, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
import build_account_review as BA          # noqa: E402

SYM = {"GBP": "£", "AUD": "A$", "USD": "$", "CAD": "C$", "EUR": "€"}
NA = '<div class="card"><h3>{t}</h3><p class="sub">Not available for this marketplace: {why}</p></div>'

_alloc = BA.alloc_block
_trends = BA.tab_trends
_budgets = BA.tab_budgets


def alloc_block(title, items, note=""):
    if "Placement" in title and not any((x["l30"]["spend"] or x["p30"]["spend"]) for x in items):
        return NA.format(t=title, why="the ads source has no placement report (Top of Search, Rest of Search, Product Pages).")
    return _alloc(title, items, note)


def tab_trends(f):
    if f.get("weekly"):
        return _trends(f)
    e = f["meta"]["l30"][1]
    dummy = {"week_start": e, "week_end": e, **{k: None for k in ("spend", "sales", "acos", "clicks", "cpc", "ctr", "cvr")}}
    h = _trends(dict(f, weekly=[dummy]))           # rendered with a placeholder week, then replaced below
    h = re.sub(r'<div class="card chart-card"><h3>Last 13 Weeks: Spend, Ad Sales, ACoS</h3>.*?<!--chart-end--></div>\s*'
               r'<div class="card chart-card"><h3>Last 13 Weeks: Clicks, CTR, CVR</h3>.*?<!--chart-end--></div>\s*'
               r'<div class="card"><h3>Weekly Detail — Last 13 Weeks</h3>.*?</div>\s*(?=</section>)',
               NA.format(t="Weekly Detail — Last 13 Weeks", why="ad data arrives as 30-day and monthly totals, not days, so 13-week charts and the weekly table cannot be built.") + "\n",
               h, flags=re.S)
    return h


def tab_budgets(f):
    h = _budgets(f)
    if f["budgets"].get("checked"):
        return h
    return re.sub(r'<div class="card"><h3>Budget-constrained campaigns.*?</div>',
                  NA.format(t="Budget-constrained campaigns", why="Amazon budget recommendations (time in budget, suggested budget, missed sales) are not in the ads source."),
                  h, count=1, flags=re.S)


def currency(html, sym):
    """Swap the dollar sign before amounts for the marketplace symbol, outside <script> and <style>."""
    parts = re.split(r"(<script\b.*?</script>|<style\b.*?</style>)", html, flags=re.S | re.I)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"\$(?=[\d\-−])", sym, parts[i])
    return "".join(parts)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--findings", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--currency", default="USD"); ap.add_argument("--logo", default=BA.B.LOGO_HERO)
    a = ap.parse_args()
    BA.alloc_block, BA.tab_trends, BA.tab_budgets = alloc_block, tab_trends, tab_budgets
    BA.SECTION_SOURCES.update({"ad_spend": "Amazon Ads campaign, keyword and search term reports",
                               "campaigns": "Amazon Ads campaign and keyword reports",
                               "budgets": "Seller Central Business Reports"})
    out = BA.build(a.findings, a.out, a.logo)
    html = open(out).read()
    for label in ("Negative keywords", "Budget updates"):      # files the ads source cannot support
        html = re.sub(rf'(<td[^>]*>{label}</td>(?:(?!</tr>).)*?)No rows this month', r'\1Not available for this marketplace', html, count=1, flags=re.S)
    html = html.replace("; Amazon Ads budget recommendations;", ";")
    open(out, "w").write(currency(html, SYM.get(a.currency, a.currency + " ")))
    print("[done]", out)
