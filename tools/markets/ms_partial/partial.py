#!/usr/bin/env python3
"""Post-process findings.json for the partial EU reviews (MerchantSpring sources).

Usage: python3 partial.py <account_dir>
Runs after scripts/compute_account.py. Replaces the parts the MerchantSpring feeds
cannot supply through the standard inputs, using only figures in ms_extra.json and
the account's input files:
  - ad orders / CVR (campaign pulls for L30 and P30; channel summary for LY, months, weeks)
  - ad-type split (campaign pulls)
  - wasted spend, harvest, placements, budgets -> marked not available, with the reason
  - product names / spend shares (shares over total SP spend, not over the pulled rows)
  - currency in alert texts, data notes
"""
import json, os, re, sys, datetime as dt, calendar

acct = sys.argv[1]
F = json.load(open(os.path.join(acct, "findings.json")))
X = json.load(open(os.path.join(acct, "ms_extra.json")))
cfg = json.load(open(os.path.join(acct, "config.json")))
rd = lambda n: (lambda d: d["data"] if isinstance(d, dict) and "data" in d else d)(json.load(open(os.path.join(acct, n + ".json"))))
div = lambda a, b: a / b if (a is not None and b) else None
chg = lambda n, o: (n - o) / o if (o not in (None, 0) and n is not None) else None
m = F["meta"]; notes = []

# ------------------------------------------------------------------ orders and CVR
at = X["ad_type"]
ordL = sum(v["orders"] for v in at.get("l30", {}).values()); ordP = sum(v["orders"] for v in at.get("p30", {}).values())
clkL = sum(v["clicks"] for v in at.get("l30", {}).values()); clkP = sum(v["clicks"] for v in at.get("p30", {}).values())
R = {r["key"]: r for r in F["period"]["rows"]}
ly_m = X["monthly_bychannel"].get(F["meta"]["ly"][0][:7])
ordY = ly_m["orders"] if (ly_m and R["orders"]["ly"] is not None) else None
cvrY = div(ly_m["orders"], ly_m["clicks"]) if (ly_m and R["cvr"]["ly"] is not None) else None
R["orders"].update({"l30": ordL, "p30": ordP, "ly": ordY, "mom": chg(ordL, ordP), "yoy": chg(ordL, ordY) if ordY is not None else None})
cvrL, cvrP = div(ordL, clkL), div(ordP, clkP)
R["cvr"].update({"l30": cvrL, "p30": cvrP, "ly": cvrY, "mom": chg(cvrL, cvrP), "yoy": chg(cvrL, cvrY) if cvrY is not None else None})
for mo in F["months"]:
    b = X["monthly_bychannel"].get(mo["month"])
    if "spend" in mo:
        mo["cvr"] = div(b["orders"], b["clicks"]) if b else None
for w in F["weekly"]:
    b = X["weekly_bychannel"].get(w["week_start"])
    w["orders"] = b["orders"] if b else None
    w["cvr"] = div(b["orders"], b["clicks"]) if b else None
notes.append(f"Ad orders and Ad CVR for the last 30 and prior 30 days come from the campaign reports ({ordL:,.0f} and {ordP:,.0f} orders). "
             "Monthly and weekly CVR use the channel advertising summary (its orders over its clicks), because the daily advertising feed carries no order counts.")
lc = clkL - R["clicks"]["l30"]
if abs(lc) > 0.5:
    notes.append(f"Campaign-report clicks for the last 30 days differ from the daily advertising feed by {lc:+,.0f}; the period table shows the daily feed.")

# ------------------------------------------------------------------ ad type split (campaign reports)
def blk(v):
    v = v or {}
    s, sl, o, c, i = (v.get(k, 0.0) for k in ("spend", "sales", "orders", "clicks", "impressions"))
    return {"spend": s, "sales": sl, "orders": o, "clicks": c, "impressions": i, "acos": div(s, sl), "cvr": div(o, c), "cpc": div(s, c), "ctr": div(c, i)}
items = []
for code, nm in (("SP", "Sponsored Products"), ("SB", "Sponsored Brands"), ("SBV", "Sponsored Brands Video"), ("SD", "Sponsored Display")):
    items.append({"name": nm, "l30": blk(at.get("l30", {}).get(code)), "p30": blk(at.get("p30", {}).get(code)), "na": code == "SBV"})
tl = sum(x["l30"]["spend"] for x in items) or 1; tp = sum(x["p30"]["spend"] for x in items) or 1; sl = sum(x["l30"]["sales"] for x in items) or 1
for x in items:
    x["share_l30"] = x["l30"]["spend"] / tl; x["share_p30"] = x["p30"]["spend"] / tp; x["sales_share_l30"] = x["l30"]["sales"] / sl
F["allocation"]["ad_type"] = items
F["allocation"]["placements"] = None
kc = X["kw_coverage"]
notes.append(f"Match type and strategy views use the top keywords and product targets by spend: {kc['l30']['share']*100:.1f}% of manual Sponsored Products spend in the last 30 days "
             f"({kc['p30']['share']*100:.1f}% in the prior 30). Auto campaigns are counted at campaign level. Sponsored Brands keywords cover "
             f"{div(X['sb_kw_coverage']['keyword_spend'], X['sb_kw_coverage']['sb_spend'])*100 if X['sb_kw_coverage']['sb_spend'] else 0:.1f}% of Sponsored Brands spend in the strategy view.")

# ------------------------------------------------------------------ not available sections
NA_ST = ("the Amazon Ads search term report for this marketplace is not available this month "
         "(the MerchantSpring search-term endpoint returns an error for this channel, retried 2026-12-04, and the marketplace has no Amazon Ads profile in Marketplace Ad Pros)")
F["waste"] = {"available": False, "reason": NA_ST}
F["harvest"] = {"available": False, "reason": NA_ST, "sqp": F["harvest"].get("sqp")}
F["budgets"] = {"available": False, "window": None, "checked": 0, "constrained": [], "missed_sales_lo": 0, "missed_sales_hi": 0,
                "reason": "Amazon budget recommendations need Amazon Ads API access to the profile, which is not connected for this marketplace"}
F["alerts"] = [a for a in F["alerts"] if a["tab"] not in ("wasted", "harvest", "budgets")]

# ------------------------------------------------------------------ products
prods = {p["asin"]: p for p in rd("products")}
sp = X["products_pulled"]["sp_spend_l30"]
for p in F["products"]:
    p["share"] = div(p["spend_l30"], sp)
    if not p["name"]:
        p["name"] = (prods.get(p["asin"], {}).get("title") or "")[:60]
pl = sorted(prods.values(), key=lambda x: -x["spd_l30"])
F["product_summary"] = {"advertised_asins": sum(1 for p in pl if p["spd_l30"] > 0), "top5_share": div(sum(p["spd_l30"] for p in pl[:5]), sp),
                        "rows_pulled_spend_share": div(X["products_pulled"]["l30_spend"], sp)}
notes.append(f"Advertised-product views use the top advertised products by spend across the pulled pages ({F['product_summary']['rows_pulled_spend_share']*100:.1f}% of Sponsored Products spend); "
             "spend shares are over total Sponsored Products spend.")

# ------------------------------------------------------------------ total sales source notes
if X["sales_source"] == "ms":
    notes.append("Total sales, units and sessions come from the MerchantSpring Seller Central feed, which reports sales in weekly batches. "
                 "Monthly values are its monthly totals; the Prior 30 Days column for total sales, units and sessions is the October calendar month (Oct 1–31), "
                 "one day longer than the ad window (Oct 2–31). Last-year Q4 is shown by week only; single-day sales are not in this feed.")
    zero = [mo["month"] for mo in F["months"] if mo.get("total_sales") == 0]
    if zero:
        notes.append("No total sales in the feed for " + ", ".join(zero) + "; TACoS is blank for those months.")
    notes.append("FBA inventory, per-ASIN total sales and Search Query Performance are not in the MerchantSpring data pulled for this marketplace.")
else:
    scm = rd("sc_monthly")
    short = []
    for r in scm:
        y, mo_ = map(int, r["mon"].split("-")); dim = calendar.monthrange(y, mo_)[1]
        if r["mon"] >= F["months"][0]["month"] and r.get("days") is not None and r["days"] < dim:
            short.append(f"{r['mon']} ({r['days']} of {dim} days)")
    if short:
        notes.append("Seller Central sales data has missing days in " + ", ".join(short) + "; those months are understated.")
first_ad = min((d["date"] for d in rd("daily") if (d["cost"] or 0) > 0), default=None)
if first_ad:
    notes.append(f"Advertising history for this marketplace in the data source starts {first_ad}.")
m["first_by_type"] = {"All ad types": first_ad} if first_ad else {}
m["partial"] = True; m["currency"] = "EUR"; m["currency_symbol"] = "€"
m["notes"] = [n for n in m["notes"] if "Unclassified" not in n and "Keyword coverage checks use the top" not in n] + notes
m["stale"] = []

# ------------------------------------------------------------------ currency in alert text
for a in F["alerts"]:
    a["text"] = re.sub(r"\$(?=[\d-])", "€", a["text"]).replace("$100+", "€100+")
F["reconciliation"]["kw_coverage"] = kc
json.dump(F, open(os.path.join(acct, "findings.json"), "w"), indent=1, default=float)
lv = {k: sum(1 for a in F["alerts"] if a["level"] == k) for k in ("high", "watch", "info")}
print(os.path.basename(acct), lv, [a["text"] for a in F["alerts"]][:3])

# ------------------------------------------------------------------ SQP keyword coverage (keyword reports, not search terms)
sq = F["harvest"].get("sqp")
if sq:
    import glob as _g
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from msload import load as _load
    kws = [r for p in sorted(_g.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "raw", "kw_L30_p*.json")))
           for r in _load(p)["data"] if r["channel_id"] == cfg["channel_id"] and r["ad_type"] == "SP" and (r.get("keyword_status") or "").lower() == "enabled"]
    ex = {(r["keyword_text"] or "").lower().strip() for r in kws if r["match_type"] == "EXACT"}
    ph = [(r["keyword_text"] or "").lower().strip() for r in kws if r["match_type"] == "PHRASE"]
    br = [set((r["keyword_text"] or "").lower().replace("+", "").split()) for r in kws if r["match_type"] == "BROAD"]
    for x in sq["top_generic"]:
        q = x["query"]
        qt = q.split()
        inseq = lambda k: (lambda kt: any(qt[i:i + len(kt)] == kt for i in range(len(qt) - len(kt) + 1)))(k.split())
        x["keyword_coverage"] = "Exact" if q in ex else ("Phrase" if any(k and inseq(k) for k in ph) else ("Broad" if any(k and k.issubset(set(q.split())) for k in br) else "None"))
        x.pop("paid_spend_l30", None); x.pop("paid_orders_l30", None)
    sq["coverage_counts"] = {k: sum(1 for x in sq["top_generic"] if x["keyword_coverage"] == k) for k in ("Exact", "Phrase", "Broad", "None")}
    sq["uncovered_generic_purchases"] = sum(x["market_purchases"] or 0 for x in sq["top_generic"] if x["keyword_coverage"] == "None")
    sq["checked_keywords"] = len(kws)
    json.dump(F, open(os.path.join(acct, "findings.json"), "w"), indent=1, default=float)
    print("sqp coverage", sq["coverage_counts"], "keywords checked", len(kws))
