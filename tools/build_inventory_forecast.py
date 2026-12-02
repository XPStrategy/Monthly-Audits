#!/usr/bin/env python3
"""XP Strategy - Inventory Forecast page (top 10 ASINs) for the account hub.

Usage: python3 build_inventory_forecast.py data.json out.html --chrome-from accounts/<slug>/<any page>.html [--csv all_skus.csv] [--calc calc.json]

data.json also carries "all_skus" (latest FBA Inventory Planning row per SKU) for the CSV download, capped at the top 100 SKUs
by units sold in the last 90 days (--max-skus). Pull it ordered by units-shipped-t90 DESC with LIMIT 100.
Lead time is a fixed 30 days for every account (data.json lead_time_days), since it differs by client and is not known.

data.json comes from three Marketplace Ad Pros queries (no Seller Central downloads):
  1. sp_sales_traffic  - top 10 child ASINs by last-90-day sales, 24 months of monthly units, 13 weeks of weekly units
  2. sp_fba_inventory_planning - latest row per SKU (available, inbound, reserved, Amazon min level, Amazon ship-in rec)
  3. sp_fba_inventory_planning - weekly average units available (14 weeks) for the on-hand trend
Forecast (transparent, rerunnable each month):
  base daily rate = 0.6 x last-4-week rate + 0.4 x 13-week rate, skipping weeks the ASIN was stock-constrained
  seasonality     = last year's Dec/Jan/Feb vs last year's Sep-Nov, half-weighted, capped 0.85-1.20; 1.0 without clean history
  high case       = base x (1 + 1.28 x weekly coefficient of variation)  ~ a 90th-percentile demand week, held for the month
  cover           = (available + inbound) run down day by day against base and high demand
"""
import json, math, sys, datetime as dt, html

import argparse
_ap = argparse.ArgumentParser()
_ap.add_argument("data"); _ap.add_argument("out")
_ap.add_argument("--chrome-from", required=True, help="an existing hub page of the account (header logo and styles are copied from it)")
_ap.add_argument("--calc"); _ap.add_argument("--csv")
_ap.add_argument("--max-skus", type=int, default=100, help="CSV cap: top N SKUs by units sold, last 90 days (default 100)")
_A = _ap.parse_args()
D = json.load(open(_A.data))
OUT, CHROME_FROM, CSV_OUT = _A.out, _A.chrome_from, _A.csv
LEAD, TARGET = D["lead_time_days"], D["target_cover_days"]
CV_CAP = 0.4   # high case is at most ~1.5x expected demand
RUN = dt.date.fromisoformat(D["inventory_snapshot"])
FC_MONTHS = [("2026-12", 31), ("2027-01", 31), ("2027-02", 28)]
LY_FOR = {"2026-12": "2025-12", "2027-01": "2026-01", "2027-02": "2026-02"}
LY_REF = ["2025-09", "2025-10", "2025-11"]
MONTHS = D["months"]


def mlabel(ym):
    y, m = ym.split("-"); return dt.date(int(y), int(m), 1).strftime("%b '%y")


def seasonal(a):
    mon = dict(zip(MONTHS, a["monthly"]))
    bad = set(a.get("ly_flag", []))
    ref = [mon.get(m) for m in LY_REF]
    out = {}
    for fm, days in FC_MONTHS:
        ly = LY_FOR[fm]
        if None in ref or mon.get(ly) is None or bad & set(LY_REF + [ly]) or sum(ref) < 150:
            out[fm] = (1.0, False); continue
        raw = (mon[ly] / days) / (sum(ref) / 91)
        r = max(0.85, min(1.20, 1 + 0.5 * (raw - 1)))
        out[fm] = (round(r, 3), True)
    return out


rows = []
for a in D["asins"]:
    w = a["weekly"]; inv = a["inv_weeks"][:len(w)]
    # constrained week: average units available below half that week's sales (under ~3 days of stock on hand)
    ok = [x for x, i in zip(w, inv) if i >= 0.5 * x]
    constrained = len(w) - len(ok)
    last4 = [x for x, i in list(zip(w, inv))[-4:] if i >= 0.5 * x] or w[-4:]
    r4, r13 = sum(last4) / len(last4) / 7, sum(ok or w) / len(ok or w) / 7
    base = 0.6 * r4 + 0.4 * r13
    mean, sd = sum(w) / len(w), math.sqrt(sum((x - sum(w) / len(w)) ** 2 for x in w) / (len(w) - 1))
    cv = min(CV_CAP, sd / mean) if mean else 0   # capped: launches and event spikes inflate weekly swings
    seas = seasonal(a)
    onhand = a["inv"]["available"] + a["inv"]["inbound"]
    # day-by-day run-down for 120 days
    def rate_on(d, hi):
        ym = d.strftime("%Y-%m"); r = seas.get(ym, (1.0, False))[0]
        return base * r * ((1 + 1.28 * cv) if hi else 1)
    def run(hi):
        stock, d, out_day, eom = onhand, RUN, None, {}
        for k in range(400):
            stock -= rate_on(d, hi)
            if stock <= 0 and out_day is None: out_day = d
            nd = d + dt.timedelta(days=1)
            if nd.month != d.month: eom[d.strftime("%Y-%m")] = max(0, round(stock))
            d = nd
        return out_day, eom
    out_b, eom_b = run(False); out_h, eom_h = run(True)
    cover_b = (out_b - RUN).days if out_b else 400
    cover_h = (out_h - RUN).days if out_h else 400
    need_hi = sum(rate_on(RUN + dt.timedelta(days=k), True) for k in range(LEAD + TARGET))
    send = max(0, math.ceil((need_hi - onhand) / 10) * 10)
    ship_by = (out_b - dt.timedelta(days=LEAD)) if out_b else None
    if cover_b <= LEAD: status, rank = "Critical", 0
    elif cover_b <= LEAD + 30: status, rank = "Ship this month", 1
    elif cover_b <= 90: status, rank = "Plan reorder", 2
    elif cover_b > 180: status, rank = "Overstock watch", 4
    else: status, rank = "Healthy", 3
    if not a.get("fba", True):   # no FBA Inventory Planning rows: merchant-fulfilled or stored outside FBA
        status, rank, send, ship_by, out_b, out_h, cover_b, cover_h = "No FBA data", 5, 0, None, None, None, 0, 0
    elif onhand == 0 and (a.get("fba_share_30d") if a.get("fba_share_30d") is not None else 1) < 0.25:
        # FBA is empty and most recent orders were merchant-fulfilled: not an FBA stockout
        status, rank, send, ship_by, out_b, out_h, cover_b, cover_h = "Selling FBM", 5, 0, None, None, None, 0, 0
    fc = []
    for fm, days in FC_MONTHS:
        r = seas[fm][0]
        fc.append({"month": fm, "base": round(base * r * days), "high": round(base * r * days * (1 + 1.28 * cv)),
                   "season": r, "season_used": seas[fm][1]})
    # revenue at risk: base demand days with no stock in the next 90 days if nothing is sent
    gap = max(0, 90 - cover_b) if rank != 5 else 0
    at_risk = sum(rate_on(RUN + dt.timedelta(days=k), False) for k in range(cover_b, 90)) * a["price"] if gap else 0
    db = [rate_on(RUN + dt.timedelta(days=k), False) for k in range(98)]
    dh = [rate_on(RUN + dt.timedelta(days=k), True) for k in range(98)]
    proj = [[(RUN + dt.timedelta(days=7*k)).strftime("%b %-d"), max(0, round(onhand - sum(db[:7*k]))), max(0, round(onhand - sum(dh[:7*k])))] for k in range(14)]
    rows.append({**a, "proj": proj, "base_daily": round(base, 1), "rate4": round(r4, 1), "rate13": round(r13, 1), "cv": round(cv, 2),
                 "constrained_weeks": constrained, "onhand": onhand, "cover_base": cover_b, "cover_high": cover_h,
                 "stockout_base": out_b.isoformat() if out_b else None, "stockout_high": out_h.isoformat() if out_h else None,
                 "eom_base": eom_b, "eom_high": eom_h, "send_units": send, "ship_by": ship_by.isoformat() if ship_by else None,
                 "status": status, "rank": rank, "forecast": fc, "rev_at_risk_90d": round(at_risk),
                 "below_min": onhand < a["inv"]["min_level"],
                 "l30_units": a["monthly"][-1] or 0, "l30_sales": round((a["monthly"][-1] or 0) * a["price"])})

if _A.calc:
    json.dump(rows, open(_A.calc, "w"), indent=1)

# ---------- all-SKU CSV ----------
top_by_asin = {r["asin"]: r for r in rows}
csv_rows = [["SKU", "ASIN", "Product", "Top seller", "Status", "Units sold last 30 days", "Units sold last 90 days", "Expected units next 30 days",
             "Available", "Inbound", "Reserved", "Amazon min level", "Days of cover", "Runs out", "Ship by", "Units to send",
             "Amazon rec ship-in qty", "Amazon rec ship-in date", "Amazon health status"]]
all_skus = sorted(D.get("all_skus", []), key=lambda k: -(k["u90"] or 0))
n_total_skus = len(all_skus)
for k in all_skus[:_A.max_skus]:
    u30, u90 = k["u30"] or 0, k["u90"] or 0
    on = (k["available"] or 0) + (k["inbound"] or 0)
    t = top_by_asin.get(k["asin"])
    if t and t["inv"]["primary_sku"] == k["sku"]:
        exp30, cover, out_d, ship, send, st = t["forecast"][0]["base"], t["cover_base"], t["stockout_base"], t["ship_by"], t["send_units"], t["status"]
    else:
        base = 0.6 * u30 / 30 + 0.4 * u90 / 90
        exp30 = round(base * 30)
        if base <= 0:
            cover, out_d, ship, send = "", "", "", 0
            st = "No sales" if on == 0 else "No recent sales"
        else:
            cover = min(400, int(on / base)); od = RUN + dt.timedelta(days=cover)
            out_d = od.isoformat() if cover < 400 else ""
            ship = (od - dt.timedelta(days=LEAD)).isoformat() if cover < 400 else ""
            send = max(0, math.ceil((base * 1.25 * (LEAD + TARGET) - on) / 10) * 10)
            st = ("Critical" if cover <= LEAD else "Ship this month" if cover <= LEAD + 30 else "Plan reorder" if cover <= 90
                  else "Overstock watch" if cover > 180 else "Healthy")
    csv_rows.append([k["sku"], k["asin"], k["name"], "Yes" if t else "", st, u30, u90, exp30, k["available"], k["inbound"], k["reserved"],
                     "" if k["min_level"] is None else k["min_level"], cover, out_d or "", ship or "", send,
                     "" if k["amz_rec_qty"] is None else k["amz_rec_qty"], k["amz_rec_date"], k["health"]])
csv = "\n".join(",".join('"' + str(c).replace('"', '""') + '"' for c in row) for row in csv_rows)
n_skus = len(csv_rows) - 1

# ---------- page ----------
esc = html.escape
def fd(s): return dt.date.fromisoformat(s).strftime("%b %-d") if s else "&mdash;"
def n(x): return f"{x:,.0f}"
def cov(x): return str(x) if x < 365 else "365+"

crit = [r for r in rows if r["rank"] <= 1]
plan = [r for r in rows if r["rank"] == 2]
risk_total = sum(r["rev_at_risk_90d"] for r in rows)
units_send = sum(r["send_units"] for r in rows if r["rank"] <= 2)
status_cls = {"Selling FBM": "st-none", "No FBA data": "st-none", "Critical": "st-crit", "Ship this month": "st-warn", "Plan reorder": "st-plan", "Healthy": "st-good", "Overstock watch": "st-over"}
status_icon = {"Selling FBM": "&#8211;", "No FBA data": "&#8211;", "Critical": "&#9888;", "Ship this month": "&#9650;", "Plan reorder": "&#9679;", "Healthy": "&#10003;", "Overstock watch": "&#9660;"}
def badge(s): return f'<span class="st {status_cls[s]}">{status_icon[s]} {s}</span>'
today = D["inventory_snapshot"]

def out_cell(r):
    if r["rank"] == 5: return "&mdash;"
    if not r["stockout_base"]: return "after 12 months"
    days = r["cover_base"]
    if days == 0: return '<span class="red">&#9888; Out of stock</span>'
    return f'<span class="red">&#9888; {fd(r["stockout_base"])}</span>' if days < 30 else fd(r["stockout_base"])
def ship_cell(r):
    if not r["ship_by"] or r["rank"] >= 3 and r["cover_base"] > 120: return "&mdash;"
    if r["cover_base"] == 0: return '<span class="red">Now</span>'
    if r["ship_by"] < today: return f'<span class="red">{fd(r["ship_by"])} &middot; late</span>'
    return fd(r["ship_by"])

summary_rows = "".join(
    f'<tr><td><b>{esc(r["name"])}</b><div class="sub">{r["asin"]}</div></td><td>{badge(r["status"])}</td>'
    f'<td class="num">{n(r["forecast"][0]["base"])}</td><td class="num">{n(r["inv"]["available"]) if r["rank"] != 5 else "&mdash;"}</td><td class="num">{n(r["inv"]["inbound"]) if r["inv"]["inbound"] else "&mdash;"}</td>'
    f'<td class="num">{n(r["inv"]["min_level"]) if r["rank"] != 5 else "&mdash;"}</td>'
    f'<td class="num{" red" if r["cover_base"] < 30 and r["rank"] != 5 else ""}"><b>{cov(r["cover_base"]) if r["rank"] != 5 else "&mdash;"}</b></td>'
    f'<td>{out_cell(r)}</td><td>{ship_cell(r)}</td>'
    f'<td class="num">{n(r["send_units"]) if r["send_units"] else "&mdash;"}</td>'
    f'<td class="num">{(n(r["inv"]["amz_rec_qty"]) + "<div class=sub>by " + fd(r["inv"]["amz_rec_date"]) + "</div>") if r["inv"]["amz_rec_qty"] else "&mdash;"}</td></tr>'
    for r in rows)

fm = [f["month"] for f in rows[0]["forecast"]]
month_rows = "".join(
    f'<tr><td><b>{esc(r["name"])}</b></td>' + "".join(f'<td class="num">{n(f["base"])}<div class="sub">high {n(f["high"])}</div></td>' for f in r["forecast"]) +
    f'<td class="num"><b>{n(sum(f["base"] for f in r["forecast"]))}</b><div class="sub">high {n(sum(f["high"] for f in r["forecast"]))}</div></td></tr>'
    for r in rows)
tot = [sum(r["forecast"][j]["base"] for r in rows) for j in range(3)]
toth = [sum(r["forecast"][j]["high"] for r in rows) for j in range(3)]
month_rows += (f'<tr class="tot"><td><b>Top {len(rows)} total</b></td>' + "".join(f'<td class="num"><b>{n(a)}</b><div class="sub">high {n(b)}</div></td>' for a, b in zip(tot, toth)) +
               f'<td class="num"><b>{n(sum(tot))}</b><div class="sub">high {n(sum(toth))}</div></td></tr>')

def detail(i, r):
    fc_rows = "".join(f'<tr><td>{mlabel(f["month"])}</td><td class="num">{n(f["base"])}</td><td class="num">{n(f["high"])}</td>'
                      f'<td class="num">{n(r["eom_base"].get(f["month"], 0))}</td><td class="num">{f["season"]:.2f}{"" if f["season_used"] else "*"}</td></tr>' for f in r["forecast"])
    notes = []
    if r["constrained_weeks"]:
        notes.append(f'{r["constrained_weeks"]} of the last 13 weeks averaged less stock on hand than half that week\'s sales; those weeks are left out of the demand rate.')
    if r["inv"]["available"] + r["inv"]["inbound"] < r["inv"]["min_level"]:
        notes.append(f'Available + inbound is below Amazon\'s minimum inventory level ({n(r["inv"]["min_level"])}): low-inventory-level fee risk.')
    if r["inv"]["amz_rec_qty"]:
        notes.append(f'Amazon recommends sending {n(r["inv"]["amz_rec_qty"])} units by {fd(r["inv"]["amz_rec_date"])}.')
    if r["inv"]["reserved"] > 0.2 * max(1, r["inv"]["available"]):
        notes.append(f'{n(r["inv"]["reserved"])} units are reserved (FC transfer, processing or open orders) and not counted as available.')
    if not all(f["season_used"] for f in r["forecast"]):
        notes.append('* No clean history for last year: season factor held at 1.00.')
    dec_ly = r["monthly"][12]
    notes.insert(0, f'Last December sold {n(dec_ly) if dec_ly else "n/a"} units.')
    return f'''
<section class="card" id="p{i}">
 <div class="card-head"><div><div class="eyebrow">Top seller #{i} &middot; {r["asin"]}</div><h2>{esc(r["name"])}</h2></div>{badge(r["status"])}</div>
 <div class="kpi-grid k5">
  <div class="kpi"><div class="kl">Expected units, next 30 days</div><div class="kv">{n(r["forecast"][0]["base"])}</div><div class="ks">high case {n(r["forecast"][0]["high"])}</div></div>
  <div class="kpi"><div class="kl">Available</div><div class="kv">{n(r["inv"]["available"])}</div><div class="ks">Amazon min level {n(r["inv"]["min_level"])}</div></div>
  <div class="kpi"><div class="kl">Inbound</div><div class="kv">{n(r["inv"]["inbound"])}</div><div class="ks">{n(r["inv"]["reserved"])} reserved, not counted</div></div>
  <div class="kpi"><div class="kl">Days of cover</div><div class="kv{" red" if r["cover_base"] < 30 else ""}">{cov(r["cover_base"])}</div><div class="ks">{"out of stock now" if r["cover_base"] == 0 else ("runs out " + (fd(r["stockout_base"]) if r["stockout_base"] else "after 12 months"))}</div></div>
  <div class="kpi"><div class="kl">Units to send</div><div class="kv">{n(r["send_units"])}</div><div class="ks">{("ship by " + fd(r["ship_by"])) if r["send_units"] and r["ship_by"] else "no shipment needed"}</div></div>
 </div>
 <div class="charts">
  <div class="chart-card"><h4>Monthly units sold, last 24 months, and the next 3 months</h4><div class="chart" data-kind="demand" data-i="{i-1}"></div>
   <div class="legend"><span><i class="sw sw-act"></i>Units sold</span><span><i class="sw sw-fc"></i>Expected</span><span><i class="sw sw-hi"></i>High case</span></div></div>
  <div class="chart-card"><h4>Units available at FBA: last 14 weeks and projection</h4><div class="chart" data-kind="stock" data-i="{i-1}"></div>
   <div class="legend"><span><i class="sw sw-act"></i>Available (weekly avg)</span><span><i class="sw sw-fc"></i>Expected run-down</span><span><i class="sw sw-hil"></i>High-case run-down</span><span><i class="sw sw-min"></i>Amazon min level</span></div></div>
 </div>
 <h4>Forecast table</h4>
 <table class="data"><thead><tr><th>Month</th><th class="num">Expected units</th><th class="num">High case</th><th class="num">End-of-month stock if nothing is sent</th><th class="num">Season factor</th></tr></thead><tbody>{fc_rows}</tbody></table>
 <p class="sub notes">{" ".join(notes)}</p>
</section>'''

TOP_N_DETAIL = 3
det = [(i, r) for i, r in enumerate(rows, start=1) if r["rank"] != 5][:TOP_N_DETAIL]
details = "".join(detail(i, r).replace(f'data-i="{i-1}"', f'data-i="{k}"') for k, (i, r) in enumerate(det))
run_lbl = RUN.strftime("%b %-d, %Y")
chart_data = json.dumps([{"months": [mlabel(m) for m in MONTHS], "monthly": r["monthly"],
    "fc": [[mlabel(f["month"]), f["base"], f["high"]] for f in r["forecast"]],
    "inv_weeks": r["inv_weeks"], "inv_labels": [dt.date.fromisoformat(s).strftime("%b %-d") for s in D["inv_week_starts"]],
    "proj": r["proj"], "min": r["inv"]["min_level"]} for _, r in det])

# header / footer chrome copied from an existing hub page of the account (logo + xph styles)
import re
ref = open(CHROME_FROM, encoding="utf-8").read()
ref_css = " ".join(re.findall(r"<style>(.*?)</style>", ref, re.S))
def _blocks(css):
    """split CSS into (prelude, body) blocks, keeping @media bodies whole"""
    out, k = [], 0
    while True:
        a = css.find("{", k)
        if a < 0: break
        d, b = 1, a + 1
        while d and b < len(css):
            d += (css[b] == "{") - (css[b] == "}"); b += 1
        out.append((css[k:a].strip(), css[a+1:b-1])); k = b
    return out
xph_css = ""
for pre, body in _blocks(ref_css):
    if pre.startswith("@media"):
        inner = "".join(f"{a}{{{b}}}" for a, b in _blocks(body) if "xph" in a)
        if inner: xph_css += f"{pre}{{{inner}}}\n"
    elif "xph" in pre:
        xph_css += f"{pre}{{{body}}}\n"
logo = re.search(r'<header class="xph-hero">.*?(<img [^>]*>)', ref, re.S).group(1)
hero = (f'<header class="xph-hero"><div class="xph-in"><div class="xph-brand">{logo}<div class="xph-title"><strong>Inventory Forecast</strong> &middot; '
        f'{esc(D["brand"])} &middot; Top {len(rows)} Sellers</div></div><div class="xph-meta"><div>Marketplace: {D["marketplace"]}</div>'
        f'<div>Report Created: {D["run_date"]}</div></div></div></header>')
sales_from = dt.date.fromisoformat(MONTHS[0] + "-01").strftime("%b %-d, %Y")
footer = f'''<footer class="xph-foot"><div class="foot-dates">
<div><b>Sales data:</b> {sales_from} &ndash; {dt.date.fromisoformat(D["sales_through"]).strftime("%b %-d, %Y")} (units ordered by child ASIN, Seller Central Sales &amp; Traffic) &middot; <b>FBA inventory snapshot:</b> {run_lbl} (FBA Inventory Planning report)</div>
<div><b>Expected demand:</b> 60% last 4 weeks + 40% last 13 weeks, leaving out weeks with less than half a week's sales in stock on average. <b>Season factor:</b> last year's Dec/Jan/Feb vs last year's Sep&ndash;Nov, half-weighted, capped 0.85&ndash;1.20 (1.00 without a clean year of history).
<b>High case:</b> expected + 1.28 standard deviations of the last 13 weekly totals (about a 90th-percentile week), capped at 1.5&times; expected.</div>
<div><b>Days of cover:</b> available + inbound at FBA drawn down day by day; reserved units and stock outside FBA (AWD, client warehouse) are not counted.
<b>Ship by / units to send:</b> assumes {LEAD} days from warehouse to FBA check-in and sends enough for that trip plus {TARGET} days at the high case.
<b>Sales at risk:</b> expected units with no stock in the next 90 days &times; current price, if nothing is sent. Amazon's minimum level and ship-in recommendations shown for comparison.</div>
</div><div class="disclaimer" style="margin-top:10px">This analysis is XP Strategy proprietary methodology. Figures reflect the account state at report creation.</div>
<div class="xph-window">XP Strategy &middot; {esc(D["brand"])} &middot; Inventory Forecast &middot; {D["run_date"]}</div></footer>'''

page = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{esc(D["brand"])} — Inventory Forecast</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: 'Helvetica Neue', Arial, sans-serif; color: #1a1d24; background: #fafaf7; line-height: 1.5; }}
{xph_css}
.foot-dates {{ max-width: 1000px; margin: 0 auto; text-align: left; }} .foot-dates div {{ margin-bottom: 6px; }} .foot-dates b {{ color: #fff; }}
.btn {{ display: inline-block; font-size: 12px; font-weight: 700; color: #111318; background: #FF9900; border: 0; border-radius: 14px; padding: 6px 14px; cursor: pointer; text-decoration: none; }}
main {{ max-width: 1180px; margin: 0 auto; padding: 26px 40px 20px; }}
h2 {{ font-size: 22px; font-weight: 600; color: #111318; }}
h4 {{ font-size: 12px; font-weight: 600; margin: 4px 0 8px; color: #666; text-transform: uppercase; letter-spacing: .4px; }}
.sub {{ color: #777; font-size: 11.5px; }}
.eyebrow {{ font-size: 11px; text-transform: uppercase; letter-spacing: .8px; color: #b36b00; font-weight: 700; margin-bottom: 4px; }}
.card {{ background: #fff; border: 1px solid #e6e4de; border-radius: 8px; padding: 24px 26px; margin-bottom: 26px; }}
.card-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 16px; }}
.toolbar {{ display: flex; gap: 10px; align-items: center; margin-bottom: 18px; flex-wrap: wrap; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 20px; }}
.kpi-grid.k5 {{ grid-template-columns: repeat(5, 1fr); }}
.kpi {{ background: #fafaf7; border: 1px solid #e6e4de; border-radius: 6px; padding: 12px 14px; }}
.kl {{ font-size: 11px; color: #666; text-transform: uppercase; letter-spacing: .4px; }}
.kv {{ font-size: 26px; font-weight: 600; color: #111318; margin: 2px 0; }}
.ks {{ font-size: 12px; color: #666; }}
.red, .kv.red {{ color: #b3261e; font-weight: 700; }}
td.red b {{ color: #b3261e; }}
.charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }}
.chart-card {{ border: 1px solid #e6e4de; border-radius: 6px; padding: 12px 14px; position: relative; }}
.chart svg {{ width: 100%; height: 220px; display: block; overflow: visible; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 11.5px; color: #444; margin-top: 6px; }}
.sw {{ display: inline-block; width: 12px; height: 10px; border-radius: 2px; margin-right: 5px; vertical-align: -1px; }}
.sw-act {{ background: #5b6373; }} .sw-fc {{ background: #FF9900; }}
.sw-hi {{ background: repeating-linear-gradient(45deg,#FF9900 0 2px,#ffe2b3 2px 5px); }}
.sw-hil {{ background: none; border-top: 2px dashed #FF9900; height: 0; width: 14px; vertical-align: 3px; border-radius: 0; }}
.sw-min {{ background: none; border-top: 2px dashed #c0392b; height: 0; width: 14px; vertical-align: 3px; border-radius: 0; }}
table.data {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
table.data th {{ text-align: left; font-size: 10.5px; text-transform: uppercase; letter-spacing: .4px; color: #666; border-bottom: 2px solid #e6e4de; padding: 7px 8px; font-weight: 600; vertical-align: bottom; }}
table.data td {{ border-bottom: 1px solid #eee; padding: 8px; vertical-align: top; }}
table.data tr.tot td {{ border-top: 2px solid #e6e4de; background: #fafaf7; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.notes {{ margin-top: 10px; }}
.st {{ display: inline-block; font-size: 11.5px; font-weight: 700; border-radius: 10px; padding: 2px 9px; white-space: nowrap; border: 1px solid; }}
.st-crit {{ color: #a3261b; background: #fdecea; border-color: #e5a29b; }}
.st-warn {{ color: #8a4b00; background: #fff1dc; border-color: #f0b86a; }}
.st-plan {{ color: #5c5200; background: #fbf7d9; border-color: #d9cd6b; }}
.st-good {{ color: #1d6b3a; background: #e8f5ec; border-color: #9fd2b0; }}
.st-none {{ color: #555; background: #f1f1f1; border-color: #ccc; }}
.st-over {{ color: #34508a; background: #eaf0fb; border-color: #a9bde6; }}
.tip {{ position: absolute; pointer-events: none; background: #111318; color: #fff; font-size: 12px; padding: 6px 9px; border-radius: 4px; display: none; white-space: nowrap; z-index: 5; }}
@media (max-width: 900px) {{ .kpi-grid, .kpi-grid.k5 {{ grid-template-columns: repeat(2, 1fr); }} .charts {{ grid-template-columns: 1fr; }} }}
@media (max-width: 720px) {{ main {{ padding: 18px 12px 20px; }} .card {{ padding: 18px 14px; }} table.data {{ display: block; overflow-x: auto; white-space: nowrap; }} }}
@media print {{ .toolbar {{ display: none; }} .card {{ break-inside: avoid; }} }}
</style></head>
<body>
{hero}
<main>
 <div class="toolbar"><a class="btn" id="csv" download="{D["client"]}-inventory-forecast-all-skus-{D["inventory_snapshot"]}.csv">Download CSV &middot; {("all " + str(n_skus)) if n_skus == n_total_skus else ("top " + str(n_skus))} SKUs</a>
  <span class="sub">{"Every FBA SKU on the account" if n_skus == n_total_skus else f"Top {n_skus} of {n_total_skus} FBA SKUs by units sold, last 90 days"}, with the same columns as the table below.</span></div>

 <section class="card">
  <div class="card-head"><div><div class="eyebrow">Summary &middot; next 90 days</div><h2>Which top sellers need stock, and when</h2></div></div>
  <div class="kpi-grid">
   <div class="kpi"><div class="kl">Critical or ship this month</div><div class="kv">{len(crit)}</div><div class="ks">run out within {LEAD+30} days</div></div>
   <div class="kpi"><div class="kl">Plan a shipment this month</div><div class="kv">{len(plan)}</div><div class="ks">{LEAD+30}&ndash;90 days of cover</div></div>
   <div class="kpi"><div class="kl">Units to send</div><div class="kv">{n(units_send)}</div><div class="ks">across flagged ASINs</div></div>
   <div class="kpi"><div class="kl">Sales at risk, next 90 days</div><div class="kv">${n(risk_total)}</div><div class="ks">if nothing is sent</div></div>
  </div>
  <table class="data"><thead><tr><th>Product</th><th>Status</th><th class="num">Expected units<br>next 30 days</th><th class="num">Available</th><th class="num">Inbound</th><th class="num">Amazon min</th>
   <th class="num">Days of<br>cover</th><th>Runs out</th><th>Ship by</th><th class="num">Units to send</th><th class="num">Amazon rec qty</th></tr></thead>
   <tbody>{summary_rows}</tbody></table>
  <p class="sub" style="margin-top:8px">Top {len(rows)} by sales, last 90 days. Red: runs out within 30 days, or the ship-by date has passed.{" No FBA data: the ASIN has no rows in the FBA Inventory Planning report, so cover cannot be calculated." if any(r["status"] == "No FBA data" for r in rows) else ""}{" Selling FBM: FBA stock is at zero and under a quarter of last month's orders shipped from FBA, so the listing is selling merchant-fulfilled; FBA cover is not calculated." if any(r["status"] == "Selling FBM" for r in rows) else ""}</p>
 </section>

 <section class="card">
  <div class="card-head"><div><div class="eyebrow">Demand forecast</div><h2>Units needed each month</h2></div></div>
  <table class="data"><thead><tr><th>Product</th>{"".join(f'<th class="num">{mlabel(m)}</th>' for m in fm)}<th class="num">3-month total</th></tr></thead><tbody>{month_rows}</tbody></table>
  <p class="sub" style="margin-top:8px">Expected units, with the high case below each figure.</p>
 </section>

 {details}
</main>
{footer}
<script>
var CD = {chart_data};
var CSV = {json.dumps(csv)};
document.getElementById('csv').href = 'data:text/csv;charset=utf-8,' + encodeURIComponent(CSV);
function el(t,a){{var e=document.createElementNS('http://www.w3.org/2000/svg',t);for(var k in a)e.setAttribute(k,a[k]);return e;}}
function fmt(v){{return Math.round(v).toLocaleString('en-US');}}
function nice(m){{var p=Math.pow(10,Math.floor(Math.log10(m||1)));var s=[1,1.2,1.5,2,2.5,3,4,5,6,8,10];for(var i=0;i<s.length;i++)if(s[i]*p>=m)return s[i]*p;return 10*p;}}
function frame(box,ymax,W,H,L,B){{var svg=el('svg',{{viewBox:'0 0 '+W+' '+H,preserveAspectRatio:'none'}});var top=nice(ymax*1.05);
 for(var g=0;g<=4;g++){{var y=H-B-(H-B-10)*g/4;svg.appendChild(el('line',{{x1:L,x2:W,y1:y,y2:y,stroke:'#ecebe6','stroke-width':1}}));
  var t=el('text',{{x:L-6,y:y+4,'text-anchor':'end','font-size':10,fill:'#888'}});t.textContent=fmt(top*g/4);svg.appendChild(t);}}
 box.appendChild(svg);return {{svg:svg,top:top}};}}
function tipOn(box){{var t=document.createElement('div');t.className='tip';box.parentNode.appendChild(t);return t;}}
function show(t,box,evt,html){{t.innerHTML=html;t.style.display='block';var r=box.parentNode.getBoundingClientRect();
 var x=evt.clientX-r.left+12,y=evt.clientY-r.top-34;if(x>r.width-170)x=evt.clientX-r.left-170;t.style.left=x+'px';t.style.top=y+'px';}}
function demand(box,d){{var W=560,H=220,L=40,B=26;var n=d.monthly.length+d.fc.length;var mx=0;d.monthly.forEach(function(v){{if(v>mx)mx=v;}});d.fc.forEach(function(f){{if(f[2]>mx)mx=f[2];}});
 var f=frame(box,mx,W,H,L,B),svg=f.svg,top=f.top,bw=(W-L)/n,tip=tipOn(box);
 function Y(v){{return H-B-(H-B-10)*v/top;}}
 var defs=el('defs',{{}});var pat=el('pattern',{{id:'h'+box.dataset.i,width:5,height:5,patternUnits:'userSpaceOnUse',patternTransform:'rotate(45)'}});
 pat.appendChild(el('rect',{{width:5,height:5,fill:'#ffe2b3'}}));pat.appendChild(el('rect',{{width:2,height:5,fill:'#FF9900'}}));defs.appendChild(pat);svg.appendChild(defs);
 function bar(i,v,fill,lab,html){{if(v==null)return;var x=L+i*bw+1,w=Math.max(2,bw-2),y=Y(v);var r=el('path',{{d:'M'+x+','+(H-B)+'V'+(y+3)+'q0,-3 3,-3h'+(w-6)+'q3,0 3,3V'+(H-B)+'Z',fill:fill}});svg.appendChild(r);
  var hit=el('rect',{{x:L+i*bw,y:10,width:bw,height:H-B-10,fill:'transparent'}});hit.addEventListener('mousemove',function(e){{show(tip,box,e,html);}});hit.addEventListener('mouseleave',function(){{tip.style.display='none';}});svg.appendChild(hit);
  if(lab){{var t=el('text',{{x:L+i*bw+bw/2,y:H-B+14,'text-anchor':'middle','font-size':9.5,fill:'#888'}});t.textContent=lab;svg.appendChild(t);}}}}
 d.monthly.forEach(function(v,i){{bar(i,v,'#5b6373',(i%3==0)?d.months[i]:'', '<b>'+d.months[i]+'</b><br>'+(v==null?'no sales':fmt(v)+' units sold'));}});
 d.fc.forEach(function(fc,j){{var i=d.monthly.length+j;bar(i,fc[2],'url(#h'+box.dataset.i+')',null,'');bar(i,fc[1],'#FF9900',j==0?'Next 3':null,'<b>'+fc[0]+' forecast</b><br>Expected '+fmt(fc[1])+'<br>High case '+fmt(fc[2]));}});
 var xs=L+d.monthly.length*bw;svg.appendChild(el('line',{{x1:xs,x2:xs,y1:10,y2:H-B,stroke:'#111318','stroke-dasharray':'3 3','stroke-width':1}}));
 svg.appendChild(el('line',{{x1:L,x2:W,y1:H-B,y2:H-B,stroke:'#bbb','stroke-width':1}}));}}
function stock(box,d){{var W=560,H=220,L=44,B=26;var hist=d.inv_weeks,pr=d.proj,n=hist.length+pr.length-1;var mx=d.min;hist.forEach(function(v){{if(v>mx)mx=v;}});pr.forEach(function(p){{if(p[1]>mx)mx=p[1];}});
 var f=frame(box,mx,W,H,L,B),svg=f.svg,top=f.top,dx=(W-L-8)/(n-1),tip=tipOn(box);function Y(v){{return H-B-(H-B-10)*v/top;}}function X(i){{return L+4+i*dx;}}
 var y0=Y(d.min);svg.appendChild(el('line',{{x1:L,x2:W,y1:y0,y2:y0,stroke:'#c0392b','stroke-dasharray':'5 4','stroke-width':1.5}}));
 function line(pts,col,dash){{svg.appendChild(el('path',{{d:pts.map(function(p,k){{return (k?'L':'M')+p[0]+','+p[1];}}).join(''),fill:'none',stroke:col,'stroke-width':2,'stroke-dasharray':dash||'','stroke-linejoin':'round'}}));}}
 var h=hist.map(function(v,i){{return [X(i),Y(v)];}});line(h,'#5b6373');
 var o=hist.length-1;line(pr.map(function(p,k){{return [X(o+k),Y(p[2])];}}),'#FF9900','4 3');line(pr.map(function(p,k){{return [X(o+k),Y(p[1])];}}),'#FF9900');
 svg.appendChild(el('line',{{x1:X(o),x2:X(o),y1:10,y2:H-B,stroke:'#111318','stroke-dasharray':'3 3','stroke-width':1}}));
 var labs=d.inv_labels.concat(pr.slice(1).map(function(p){{return p[0];}}));
 labs.forEach(function(lb,i){{if(i%3==0){{var t=el('text',{{x:X(i),y:H-B+14,'text-anchor':'middle','font-size':9.5,fill:'#888'}});t.textContent=lb;svg.appendChild(t);}}
  var html=i<=o?'<b>Week of '+lb+'</b><br>'+fmt(hist[i])+' available'+(i==o?'<br><i>today</i>':''):'<b>'+lb+' (projected)</b><br>Expected '+fmt(pr[i-o][1])+'<br>High case '+fmt(pr[i-o][2]);
  var hit=el('rect',{{x:X(i)-dx/2,y:10,width:dx,height:H-B-10,fill:'transparent'}});hit.addEventListener('mousemove',function(e){{show(tip,box,e,html+'<br>Amazon min '+fmt(d.min));}});hit.addEventListener('mouseleave',function(){{tip.style.display='none';}});svg.appendChild(hit);}});
 svg.appendChild(el('line',{{x1:L,x2:W,y1:H-B,y2:H-B,stroke:'#bbb','stroke-width':1}}));}}
document.querySelectorAll('.chart').forEach(function(b){{var d=CD[+b.dataset.i];(b.dataset.kind=='demand'?demand:stock)(b,d);}});
</script>
</body></html>'''
open(OUT, "w", encoding="utf-8").write(page)
open(CSV_OUT, "w", encoding="utf-8").write(csv) if CSV_OUT else None
print("wrote", OUT, n_skus, "skus")
