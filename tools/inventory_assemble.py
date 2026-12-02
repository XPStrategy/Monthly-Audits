#!/usr/bin/env python3
"""Turn the three Marketplace Ad Pros pulls for one account into the data JSON that
tools/build_inventory_forecast.py reads.

Usage: python3 tools/inventory_assemble.py --repo . --client <slug> --raw <dir with sales.json inv.json invhist.json>
                                           --run-date 2026-12-02 --sales-through 2026-11-30 [--out <data.json>]

Inputs (rows as returned by run_report_sql, see tools/inventory_sql/*.sql):
  sales.json   kind=top (10 ASINs, last-91-day units/sales), kind=m (monthly, 24 months), kind=w (weekly, 13 weeks)
  inv.json     latest FBA Inventory Planning row per SKU, top 100 by units shipped last 90 days
  invhist.json weekly average units available per top-10 ASIN, 14 weeks
"""
import argparse, datetime as dt, glob, json, os, re

ap = argparse.ArgumentParser()
ap.add_argument("--repo", default="."); ap.add_argument("--client", required=True); ap.add_argument("--raw", required=True)
ap.add_argument("--run-date", required=True); ap.add_argument("--sales-through", required=True); ap.add_argument("--out")
ap.add_argument("--lead-time", type=int, default=30); ap.add_argument("--target-cover", type=int, default=60)
A = ap.parse_args()

folder = next(p for p in glob.glob(os.path.join(A.repo, "accounts", "*")) if re.fullmatch(re.escape(A.client.replace("xps-", "")) + r"-[0-9a-f]{8}", os.path.basename(p)))
links = json.load(open(os.path.join(folder, "links.json")))
load = lambda k: json.load(open(os.path.join(A.raw, k + ".json")))["rows"]
sales, inv, hist = load("sales"), load("inv"), load("invhist")

end = dt.date.fromisoformat(A.sales_through)
def add_months(d, k):
    m = d.month - 1 + k
    return dt.date(d.year + m // 12, m % 12 + 1, 1)
months = [add_months(end.replace(day=1), -23 + i).strftime("%Y-%m") for i in range(24)]
last_monday = end - dt.timedelta(days=end.weekday())          # week containing sales_through
if (end - last_monday).days < 6: last_monday -= dt.timedelta(days=7)   # keep full weeks only
week_starts = [(last_monday - dt.timedelta(days=7 * (12 - i))).isoformat() for i in range(13)]
run = dt.date.fromisoformat(A.run_date)
run_monday = run - dt.timedelta(days=run.weekday())
inv_week_starts = [(run_monday - dt.timedelta(days=7 * (13 - i))).isoformat() for i in range(14)]


def short_name(s, asin):
    if not s: return asin
    s = re.sub(r"\s+", " ", s).strip()
    parts = re.split(r"\s[|–—]\s|\s-\s|, ", s)
    name = parts[0]
    for p in parts[1:]:
        if len(name) >= 28: break
        name += " " + p
    return name if len(name) <= 70 else name[:67].rsplit(" ", 1)[0] + "..."


tops = sorted([r for r in sales if r["kind"] == "top" and (r["units"] or 0) > 0], key=lambda r: -(r["sales"] or 0))
by_sku_asin = {}
for r in inv:
    by_sku_asin.setdefault(r["asin"], []).append(r)
mdays = {m: (add_months(dt.date.fromisoformat(m + "-01"), 1) - dt.date.fromisoformat(m + "-01")).days for m in months}

asins = []
for t in tops:
    a = t["asin"]
    mon = {r["period"]: r for r in sales if r["kind"] == "m" and r["asin"] == a}
    wk = {r["period"][:10]: r["units"] for r in sales if r["kind"] == "w" and r["asin"] == a}
    hv = {r["wk"][:10]: r["avg_av"] for r in hist if r["asin"] == a}
    skus = by_sku_asin.get(a, [])
    prim = max(skus, key=lambda r: ((r["u90"] or 0), (r["available"] or 0))) if skus else None
    ly_flag = [m for m in months[:12] if m in mon and ((mon[m]["bb"] is not None and mon[m]["bb"] < 90) or mon[m]["days"] < 0.9 * mdays[m])]
    entry = {
        "asin": a,
        "name": short_name(prim["pname"] if prim else "", a),
        "price": round(t["sales"] / t["units"], 2) if t["units"] else 0,
        "sales_90d": t["sales"], "units_90d": t["units"],
        "monthly": [mon[m]["units"] if m in mon else None for m in months],
        "weekly": [wk.get(w, 0) or 0 for w in week_starts],
        "ly_flag": ly_flag,
        "fba": bool(skus),
        # share of last-30-day units that FBA shipped (the rest was merchant-fulfilled)
        "fba_share_30d": round(min(1.0, sum(r["u30"] or 0 for r in skus) / (mon[months[-1]]["units"] or 1)), 2) if months[-1] in mon else None,
    }
    if skus:
        entry["inv"] = {
            "available": sum(r["available"] or 0 for r in skus), "inbound": sum(r["inbound"] or 0 for r in skus),
            "reserved": sum(r["reserved"] or 0 for r in skus), "min_level": prim["min_lvl"] or 0, "health": prim["health"] or "",
            "amz_rec_qty": prim["rec_qty"] or 0, "amz_rec_date": prim["rec_date"] or "", "primary_sku": prim["sku"]}
        entry["inv_weeks"] = [int(hv.get(w) or 0) for w in inv_week_starts]
    else:
        entry["inv"] = {"available": 0, "inbound": 0, "reserved": 0, "min_level": 0, "health": "", "amz_rec_qty": 0, "amz_rec_date": "", "primary_sku": ""}
        entry["inv_weeks"] = [0] * 14
    asins.append(entry)

all_skus = [{"sku": r["sku"], "asin": r["asin"], "name": short_name(r["pname"], r["asin"]), "available": r["available"], "inbound": r["inbound"],
             "reserved": r["reserved"], "u7": r["u7"], "u30": r["u30"], "u90": r["u90"], "min_level": r["min_lvl"], "health": r["health"] or "",
             "amz_rec_qty": r["rec_qty"], "amz_rec_date": r["rec_date"] or "", "price": r["price"]} for r in inv]

data = {"brand": links["brand"], "client": links.get("client") or A.client, "marketplace": links.get("marketplace") or "US",
        "run_date": A.run_date, "sales_through": A.sales_through, "inventory_snapshot": A.run_date,
        "lead_time_days": A.lead_time, "target_cover_days": A.target_cover,
        "months": months, "week_starts": week_starts, "inv_week_starts": inv_week_starts, "asins": asins, "all_skus": all_skus}
out = A.out or os.path.join(folder, "inventory", f"data-{A.run_date[:7]}.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
json.dump(data, open(out, "w"), indent=1)
print(out, len(asins), "asins,", sum(1 for x in asins if not x["fba"]), "without FBA rows,", len(all_skus), "skus")
