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
    need_base = sum(rate_on(RUN + dt.timedelta(days=k), False) for k in range(LEAD + TARGET))
    send_min = max(0, math.ceil((need_base - onhand) / 10) * 10)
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
    if rank == 5: send_min = 0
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
    rows.append({**a, "daily_b": db, "daily_h": dh, "proj": proj, "base_daily": round(base, 1), "rate4": round(r4, 1), "rate13": round(r13, 1), "cv": round(cv, 2),
                 "constrained_weeks": constrained, "onhand": onhand, "cover_base": cover_b, "cover_high": cover_h,
                 "stockout_base": out_b.isoformat() if out_b else None, "stockout_high": out_h.isoformat() if out_h else None,
                 "eom_base": eom_b, "eom_high": eom_h, "send_units": send, "send_min": send_min, "ship_by": ship_by.isoformat() if ship_by else None,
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
def money(x):
    return f"${x/1e6:,.1f}M" if x >= 1e6 else (f"${x/1e3:,.0f}K" if x >= 1e4 else f"${x:,.0f}")
def cov(x): return str(x) if x < 365 else "365+"
today = D["inventory_snapshot"]
run_lbl = RUN.strftime("%b %-d, %Y")
N = len(rows)

status_cls = {"Selling FBM": "s-none", "No FBA data": "s-none", "Critical": "s-crit", "Ship this month": "s-warn",
              "Plan reorder": "s-plan", "Healthy": "s-good", "Overstock watch": "s-over"}
def chip(s, k=None): return f'<span class="chip {status_cls[s]}">{s}{"" if k is None else f" <b>{k}</b>"}</span>'

fba = [r for r in rows if r["rank"] != 5]
flag = sorted([r for r in rows if r["rank"] <= 1], key=lambda r: (r["cover_base"], -r["sales_90d"] if "sales_90d" in r else 0))
crit = [r for r in rows if r["rank"] == 0]
ship = [r for r in rows if r["rank"] == 1]
risk_total = sum(r["rev_at_risk_90d"] for r in rows)
send_safe = sum(r["send_units"] for r in flag)
send_min = sum(r["send_min"] for r in flag)
H90 = 90
dem90 = sum(sum(r["daily_b"][:H90]) for r in fba)
dem90_hi = sum(sum(r["daily_h"][:H90]) for r in fba)
served90 = sum(min(r["onhand"], sum(r["daily_b"][:H90])) for r in fba)
served_pct = round(100 * served90 / dem90) if dem90 else 100
avail = sum(r["inv"]["available"] for r in fba); inb = sum(r["inv"]["inbound"] for r in fba)

# headline
if flag:
    head = f"Stock on hand covers {served_pct}% of the next 90 days of demand on the top {N} sellers"
    parts = []
    if crit: parts.append(f"{len(crit)} {'product is' if len(crit) == 1 else 'products are'} critical (out of stock or out within {LEAD} days)")
    if ship: parts.append(f"{len(ship)} {'must ship' if crit else ('product must ship' if len(ship) == 1 else 'products must ship')} this month")
    sub = (" and ".join(parts) + f". Sending {n(send_min)} to {n(send_safe)} units protects about {money(risk_total)} of sales over 90 days.")
    sub = sub[0].upper() + sub[1:]
else:
    head = f"Stock on hand covers {served_pct}% of the next 90 days of demand on the top {N} sellers"
    sub = f"No top seller runs out within {LEAD + 30} days."

def why(r):
    out = []
    av, ib = r["inv"]["available"], r["inv"]["inbound"]
    if av == 0 and ib == 0:
        out.append("Out of stock at FBA with nothing inbound.")
    elif av == 0:
        out.append(f"Out of stock at FBA; the {n(ib)} inbound units cover about {r['cover_base']} days once they check in.")
    elif r["ship_by"] and r["ship_by"] < today:
        out.append(f"Stock lasts {r['cover_base']} days, less than the {LEAD}-day trip to FBA: a gap is already unavoidable.")
    else:
        out.append(f"{r['cover_base']} days of cover: a shipment has to leave by {fd(r['ship_by'])} to land before it runs out.")
    if 0 < r["onhand"] < r["inv"]["min_level"]:
        out.append(f"Below Amazon's minimum level ({n(r['inv']['min_level'])}), so low-inventory fees apply.")
    if r["rate13"] and r["rate4"] / r["rate13"] - 1 >= 0.25:
        out.append(f"Selling {round(100 * (r['rate4'] / r['rate13'] - 1))}% faster than its 13-week pace.")
    if r["forecast"][0]["season_used"] and r["forecast"][0]["season"] >= 1.05:
        out.append(f"Last December ran above last autumn, so December is planned {round(100 * (r['forecast'][0]['season'] - 1))}% higher.")
    if r["constrained_weeks"] >= 3:
        out.append(f"Short of stock in {r['constrained_weeks']} of the last 13 weeks, so real demand may be higher.")
    return " ".join(out[:3])

def cover_bar(r):
    d = r["cover_base"]; w = min(100, d / 90 * 100)
    cls = "b-crit" if r["rank"] == 0 else "b-warn"
    return f'<div class="cv"><b class="{"red" if d < 30 else ""}">{d}</b><span class="track"><i class="{cls}" style="width:{max(w, 2):.0f}%"></i></span></div>'

def out_txt(r):
    if r["cover_base"] == 0: return '<span class="red">Out now</span>'
    return f'<span class="{"red" if r["cover_base"] < 30 else ""}">{fd(r["stockout_base"])}</span>'
def ship_txt(r):
    if r["cover_base"] == 0 or (r["ship_by"] and r["ship_by"] < today): return '<span class="red">Now</span>'
    return fd(r["ship_by"])

flag_rows = "".join(
    f'<tr class="{status_cls[r["status"]]}"><td class="prod"><b>{esc(r["name"])}</b><span class="sub">{r["asin"]}</span>{chip(r["status"])}</td>'
    f'<td class="why">{why(r)}</td>'
    f'<td class="num">{n(r["inv"]["available"])}</td><td class="num">{n(r["inv"]["inbound"]) if r["inv"]["inbound"] else "&mdash;"}</td>'
    f'<td class="num">{n(r["forecast"][0]["base"])}</td><td>{cover_bar(r)}</td>'
    f'<td class="nw">{out_txt(r)}</td><td class="nw">{ship_txt(r)}</td>'
    f'<td class="num"><b>{n(r["send_min"])}</b> <span class="sub-i">/ {n(r["send_units"])}</span></td>'
    f'<td class="num">{(n(r["inv"]["amz_rec_qty"]) + "<span class=sub>by " + fd(r["inv"]["amz_rec_date"]) + "</span>") if r["inv"]["amz_rec_qty"] else "&mdash;"}</td></tr>'
    for r in flag)
others = [r for r in rows if r["rank"] > 1]
others_txt = ", ".join(f'{esc(r["name"])} ({r["status"]}{"" if r["rank"] == 5 else ", " + cov(r["cover_base"]) + " days"})' for r in others)

counts = {}
for r in rows: counts[r["status"]] = counts.get(r["status"], 0) + 1
chips_row = "".join(chip(s, counts[s]) for s in ["Critical", "Ship this month", "Plan reorder", "Healthy", "Overstock watch", "Selling FBM", "No FBA data"] if s in counts)

# monthly table (collapsible)
fm = [f["month"] for f in rows[0]["forecast"]]
ly_idx = {fm[0]: 12, fm[1]: 13, fm[2]: 14}
def mrow(r):
    cells = ""
    for f in r["forecast"]:
        ly = r["monthly"][ly_idx[f["month"]]]
        cells += f'<td class="num">{n(f["base"])}<span class="sub">high {n(f["high"])} &middot; LY {n(ly) if ly is not None else "&mdash;"}</span></td>'
    return (f'<tr><td><b>{esc(r["name"])}</b></td>{cells}<td class="num"><b>{n(sum(f["base"] for f in r["forecast"]))}</b>'
            f'<span class="sub">high {n(sum(f["high"] for f in r["forecast"]))}</span></td></tr>')
month_rows = "".join(mrow(r) for r in rows)
tot = [sum(r["forecast"][j]["base"] for r in rows) for j in range(3)]
toth = [sum(r["forecast"][j]["high"] for r in rows) for j in range(3)]
totly = [sum((r["monthly"][ly_idx[fm[j]]] or 0) for r in rows) for j in range(3)]
month_rows += (f'<tr class="tot"><td>Top {N} total</td>' + "".join(f'<td class="num">{n(a)}<span class="sub">high {n(b)} &middot; LY {n(c)}</span></td>' for a, b, c in zip(tot, toth, totly)) +
               f'<td class="num">{n(sum(tot))}<span class="sub">high {n(sum(toth))}</span></td></tr>')

# account chart: cumulative demand vs what stock can serve, 13 weeks
wk_labels = [(RUN + dt.timedelta(days=7 * k)).strftime("%b %-d") for k in range(14)]
cum_b = [round(sum(sum(r["daily_b"][:7 * k]) for r in fba)) for k in range(14)]
cum_h = [round(sum(sum(r["daily_h"][:7 * k]) for r in fba)) for k in range(14)]
cum_s = [round(sum(min(r["onhand"], sum(r["daily_b"][:7 * k])) for r in fba)) for k in range(14)]
gap_week = next((wk_labels[k] for k in range(1, 14) if cum_b[k] - cum_s[k] > 0.02 * max(1, cum_b[k])), None)
acct_chart = json.dumps({"labels": wk_labels, "series": [
    {"name": "Expected demand", "c": "#5b6373", "v": cum_b},
    {"name": "High-case demand", "c": "#9aa0ab", "v": cum_h, "dash": "5 4"},
    {"name": "Demand current stock can serve", "c": "#FF9900", "v": cum_s}]})

def detail(i, r):
    fc_rows = "".join(f'<tr><td>{mlabel(f["month"])}</td><td class="num">{n(f["base"])}</td><td class="num">{n(f["high"])}</td>'
                      f'<td class="num">{n(r["monthly"][ly_idx[f["month"]]]) if r["monthly"][ly_idx[f["month"]]] is not None else "&mdash;"}</td>'
                      f'<td class="num">{n(r["eom_base"].get(f["month"], 0))}</td><td class="num">{f["season"]:.2f}{"" if f["season_used"] else "*"}</td></tr>' for f in r["forecast"])
    notes = []
    if r["constrained_weeks"]:
        notes.append(f'{r["constrained_weeks"]} of the last 13 weeks averaged less stock than half that week\'s sales; those weeks are left out of the demand rate.')
    if r["inv"]["reserved"] > 0.2 * max(1, r["inv"]["available"]):
        notes.append(f'{n(r["inv"]["reserved"])} units are reserved (FC transfer, processing or open orders) and not counted.')
    if not all(f["season_used"] for f in r["forecast"]):
        notes.append('* No clean history last year: season factor held at 1.00.')
    stats = (f'<span><em>Next 30 days</em> {n(r["forecast"][0]["base"])}</span><span><em>Available</em> {n(r["inv"]["available"])}</span>'
             f'<span><em>Inbound</em> {n(r["inv"]["inbound"])}</span><span><em>Days of cover</em> <b class="{"red" if r["cover_base"] < 30 else ""}">{cov(r["cover_base"])}</b></span>'
             f'<span><em>Units to send</em> {n(r["send_min"])} / {n(r["send_units"])}</span>')
    return f'''
<article class="seller">
 <div class="seller-h"><div><span class="rank">#{i}</span><h3>{esc(r["name"])}</h3><span class="sub">{r["asin"]}</span></div>{chip(r["status"])}</div>
 <div class="stats">{stats}</div>
 <div class="charts">
  <figure><figcaption>Units sold by month, and the next 3 months</figcaption><div class="chart" data-kind="demand" data-i="{{K}}"></div>
   <div class="legend"><span><i class="sw sw-act"></i>Units sold</span><span><i class="sw sw-fc"></i>Expected</span><span><i class="sw sw-hi"></i>High case</span></div></figure>
  <figure><figcaption>Units available at FBA, last 14 weeks and projected</figcaption><div class="chart" data-kind="stock" data-i="{{K}}"></div>
   <div class="legend"><span><i class="sw sw-act"></i>Available</span><span><i class="sw sw-fc"></i>Expected run-down</span><span><i class="sw sw-hil"></i>High case</span><span><i class="sw sw-min"></i>Amazon min level</span></div></figure>
 </div>
 <details class="more"><summary>Forecast table and notes</summary>
  <table class="data"><thead><tr><th>Month</th><th class="num">Expected</th><th class="num">High case</th><th class="num">Same month last year</th><th class="num">Stock at month end, nothing sent</th><th class="num">Season factor</th></tr></thead><tbody>{fc_rows}</tbody></table>
  <p class="sub">{" ".join(notes)}</p></details>
</article>'''

TOP_N_DETAIL = 3
det = [(i, r) for i, r in enumerate(rows, start=1) if r["rank"] != 5][:TOP_N_DETAIL]
details = "".join(detail(i, r).replace("{K}", str(k)) for k, (i, r) in enumerate(det))
chart_data = json.dumps([{"months": [mlabel(m) for m in MONTHS], "monthly": r["monthly"],
    "fc": [[mlabel(f["month"]), f["base"], f["high"]] for f in r["forecast"]],
    "inv_weeks": r["inv_weeks"], "inv_labels": [dt.date.fromisoformat(s).strftime("%b %-d") for s in D["inv_week_starts"]],
    "proj": r["proj"], "min": r["inv"]["min_level"]} for _, r in det])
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
<div><b>Data:</b> units ordered by child ASIN, {sales_from} &ndash; {dt.date.fromisoformat(D["sales_through"]).strftime("%b %-d, %Y")} (Seller Central Sales &amp; Traffic) &middot; FBA inventory snapshot {run_lbl} (FBA Inventory Planning report) &middot; Amazon {D["marketplace"]}.</div>
<div><b>Expected demand:</b> 60% last 4 weeks + 40% last 13 weeks, leaving out weeks with less than half a week's sales in stock. <b>Season factor:</b> last year's Dec/Jan/Feb against last year's Sep&ndash;Nov, half-weighted, capped 0.85&ndash;1.20. <b>High case:</b> expected + 1.28 standard deviations of the last 13 weekly totals, capped at 1.5&times;.</div>
<div><b>Days of cover:</b> available + inbound at FBA drawn down day by day; reserved units and stock outside FBA (AWD, client warehouse) are not counted. <b>Units to send:</b> {LEAD} days from warehouse to FBA check-in plus {TARGET} days of selling, at expected demand (first figure) and at the high case (second). <b>Demand covered:</b> expected units in the next 90 days that each product's own stock can fill, over all expected units. <b>Sales at risk:</b> expected units with no stock in the next 90 days &times; average selling price, if nothing is sent.</div>
</div><div class="disclaimer" style="margin-top:10px">This analysis is XP Strategy proprietary methodology. Figures reflect the account state at report creation.</div>
<div class="xph-window">XP Strategy &middot; {esc(D["brand"])} &middot; Inventory Forecast &middot; {D["run_date"]}</div></footer>'''

page = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{esc(D["brand"])} — Inventory Forecast</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: 'Helvetica Neue', Arial, sans-serif; color: #1a1d24; background: #f4f3ef; line-height: 1.5; }}
{xph_css}
.foot-dates {{ max-width: 1000px; margin: 0 auto; text-align: left; }} .foot-dates div {{ margin-bottom: 6px; }} .foot-dates b {{ color: #fff; }}
.wrap {{ max-width: 1180px; margin: 0 auto; padding: 0 40px; }}
.red {{ color: #b3261e; font-weight: 700; }}
.sub {{ display: block; color: #7a7f88; font-size: 11.5px; font-weight: 400; }}
.sub-i {{ color: #7a7f88; font-size: 12px; }}
/* verdict band */
.verdict {{ background: #fff; border-bottom: 1px solid #e3e1da; }}
.verdict .wrap {{ padding-top: 30px; padding-bottom: 0; }}
.eyebrow {{ font-size: 11.5px; font-weight: 700; letter-spacing: .6px; color: #b36b00; text-transform: uppercase; }}
.verdict h1 {{ font-size: 27px; line-height: 1.25; font-weight: 600; color: #111318; margin: 6px 0 8px; max-width: 900px; }}
.verdict p.lead {{ font-size: 15.5px; color: #3d424b; max-width: 860px; }}
.kpis {{ display: grid; grid-template-columns: repeat(5, 1fr); margin-top: 24px; border-top: 1px solid #e3e1da; }}
.kpis > div {{ padding: 18px 20px 20px; border-right: 1px solid #e3e1da; }}
.kpis > div:first-child {{ padding-left: 0; }} .kpis > div:last-child {{ border-right: 0; }}
.kpis .k {{ font-size: 12px; font-weight: 600; color: #5b6068; }}
.kpis .v {{ font-size: 30px; font-weight: 700; color: #111318; font-variant-numeric: tabular-nums; margin: 2px 0 2px; }}
.kpis .v small {{ font-size: 15px; font-weight: 600; color: #7a7f88; }}
.kpis .n {{ font-size: 12px; color: #7a7f88; }}
.meter {{ height: 6px; background: #eceae4; margin-top: 8px; position: relative; }}
.meter i {{ position: absolute; left: 0; top: 0; bottom: 0; background: #FF9900; }}
.chips {{ display: flex; flex-wrap: wrap; gap: 8px; padding: 14px 0 18px; border-top: 1px solid #e3e1da; align-items: center; }}
.chips .lbl {{ font-size: 12px; color: #7a7f88; margin-right: 4px; }}
.chip {{ display: inline-block; font-size: 11.5px; font-weight: 600; padding: 3px 10px; border-radius: 3px; white-space: nowrap; }}
.chip b {{ margin-left: 4px; }}
.s-crit.chip {{ background: #b3261e; color: #fff; }}
.s-warn.chip {{ background: #FF9900; color: #111318; }}
.s-plan.chip {{ background: #fff1dc; color: #8a4b00; box-shadow: inset 0 0 0 1px #f0b86a; }}
.s-good.chip {{ background: #eceae4; color: #3d424b; }}
.s-over.chip {{ background: #eceae4; color: #3d424b; }}
.s-none.chip {{ background: #fff; color: #5b6068; box-shadow: inset 0 0 0 1px #cfd2d7; }}
.btn {{ margin-left: auto; font-size: 12px; font-weight: 700; color: #111318; background: #fff; border: 1px solid #111318; padding: 5px 12px; text-decoration: none; }}
.btn:hover {{ background: #111318; color: #fff; }}
/* sections */
main {{ padding: 28px 0 10px; }}
section.block {{ background: #fff; border: 1px solid #e3e1da; margin-bottom: 24px; }}
.block-h {{ padding: 18px 22px 12px; border-bottom: 1px solid #eceae4; display: flex; justify-content: space-between; align-items: baseline; gap: 16px; flex-wrap: wrap; }}
.block-h h2 {{ font-size: 18px; font-weight: 600; color: #111318; }}
.block-h p {{ font-size: 13px; color: #5b6068; max-width: 640px; }}
.block-b {{ padding: 6px 22px 18px; }}
table.data {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
table.data th {{ text-align: left; font-size: 11px; font-weight: 600; color: #5b6068; padding: 10px 8px 8px; border-bottom: 1px solid #d9d7d0; vertical-align: bottom; line-height: 1.3; }}
table.data td {{ padding: 11px 8px; border-bottom: 1px solid #eceae4; vertical-align: top; }}
table.data tr:last-child td {{ border-bottom: 0; }}
.nw {{ white-space: nowrap; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
table.flag td.prod {{ width: 21%; border-left: 4px solid transparent; }}
table.flag tr.s-crit td.prod {{ border-left-color: #b3261e; }}
table.flag tr.s-warn td.prod {{ border-left-color: #FF9900; }}
table.flag td.prod .chip {{ margin-top: 6px; }}
table.flag td.why {{ width: 27%; color: #3d424b; font-size: 12.5px; line-height: 1.45; }}
.cv {{ display: flex; align-items: center; gap: 8px; min-width: 92px; }}
.cv b {{ width: 26px; text-align: right; font-variant-numeric: tabular-nums; }}
.track {{ flex: 1; height: 6px; background: #eceae4; position: relative; }}
.track i {{ position: absolute; left: 0; top: 0; bottom: 0; }}
.b-crit {{ background: #b3261e; }} .b-warn {{ background: #FF9900; }}
.others {{ font-size: 12.5px; color: #5b6068; padding-top: 12px; border-top: 1px solid #eceae4; margin-top: 4px; }}
tr.tot td {{ font-weight: 700; background: #faf9f6; border-top: 1px solid #d9d7d0; }}
details.drop > summary {{ list-style: none; cursor: pointer; padding: 16px 22px; display: flex; justify-content: space-between; align-items: center; }}
details.drop > summary::-webkit-details-marker {{ display: none; }}
details.drop > summary h2 {{ font-size: 18px; font-weight: 600; color: #111318; }}
details.drop > summary .tog {{ font-size: 12px; font-weight: 700; color: #b36b00; }}
details.drop[open] > summary .tog::after {{ content: " ▲"; }} details.drop:not([open]) > summary .tog::after {{ content: " ▼"; }}
details.drop[open] > summary {{ border-bottom: 1px solid #eceae4; }}
.acct {{ position: relative; }}
.acct svg {{ width: 100%; height: 260px; display: block; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 12px; color: #3d424b; margin-top: 6px; }}
.sw {{ display: inline-block; width: 12px; height: 10px; margin-right: 6px; vertical-align: -1px; }}
.sw-act {{ background: #5b6373; }} .sw-fc {{ background: #FF9900; }}
.sw-hi {{ background: repeating-linear-gradient(45deg,#FF9900 0 2px,#ffe2b3 2px 5px); }}
.sw-hil {{ height: 0; border-top: 2px dashed #FF9900; vertical-align: 3px; }}
.sw-min {{ height: 0; border-top: 2px dashed #c0392b; vertical-align: 3px; }}
.sw-dash {{ height: 0; border-top: 2px dashed #9aa0ab; vertical-align: 3px; }}
.sw-line {{ height: 3px; vertical-align: 2px; }}
.tip {{ position: absolute; pointer-events: none; background: #111318; color: #fff; font-size: 12px; padding: 7px 10px; display: none; white-space: nowrap; z-index: 5; line-height: 1.45; }}
.tip b {{ color: #FF9900; }}
/* sellers */
article.seller {{ padding: 18px 22px 16px; border-bottom: 1px solid #eceae4; }}
article.seller:last-child {{ border-bottom: 0; }}
.seller-h {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }}
.seller-h h3 {{ display: inline; font-size: 16px; font-weight: 600; color: #111318; }}
.rank {{ font-size: 12px; font-weight: 700; color: #b36b00; margin-right: 8px; }}
.stats {{ display: flex; flex-wrap: wrap; gap: 6px 26px; margin: 10px 0 14px; font-size: 14px; font-variant-numeric: tabular-nums; }}
.stats em {{ font-style: normal; font-size: 11.5px; color: #7a7f88; margin-right: 6px; }}
.charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
figure {{ position: relative; }}
figcaption {{ font-size: 12px; font-weight: 600; color: #5b6068; margin-bottom: 4px; }}
.chart svg {{ width: 100%; height: 210px; display: block; overflow: visible; }}
details.more {{ margin-top: 12px; font-size: 13px; }}
details.more summary {{ cursor: pointer; color: #b36b00; font-weight: 600; font-size: 12.5px; }}
details.more table {{ margin: 8px 0; }}
@media (max-width: 900px) {{ .kpis {{ grid-template-columns: repeat(2, 1fr); }} .kpis > div {{ padding-left: 0; border-right: 0; border-bottom: 1px solid #e3e1da; }} .charts {{ grid-template-columns: 1fr; }} }}
@media (max-width: 720px) {{ .wrap {{ padding: 0 14px; }} .verdict h1 {{ font-size: 21px; }} .block-b, .block-h, article.seller {{ padding-left: 14px; padding-right: 14px; }} table.data {{ display: block; overflow-x: auto; }} table.flag td.why {{ min-width: 220px; }} }}
@media print {{ .btn {{ display: none; }} details {{ display: block; }} section.block, article.seller {{ break-inside: avoid; }} }}
</style></head>
<body>
{hero}
<div class="verdict"><div class="wrap">
 <div class="eyebrow">Top {N} sellers by sales, last 90 days &middot; Amazon {D["marketplace"]} &middot; FBA</div>
 <h1>{head}</h1>
 <p class="lead">{sub}</p>
 <div class="kpis">
  <div><div class="k">Demand covered, next 90 days</div><div class="v">{served_pct}%</div><div class="n">{n(dem90 - served90)} units with no stock behind them</div><div class="meter"><i style="width:{served_pct}%"></i></div></div>
  <div><div class="k">Units at FBA</div><div class="v">{n(avail + inb)}</div><div class="n">{n(avail)} available &middot; {n(inb)} inbound</div></div>
  <div><div class="k">Expected demand, 90 days</div><div class="v">{n(dem90)}</div><div class="n">{n(dem90_hi)} at the high case</div></div>
  <div><div class="k">Units to send</div><div class="v">{n(send_min)} <small>/ {n(send_safe)}</small></div><div class="n">expected / high case, flagged products</div></div>
  <div><div class="k">Sales at risk, 90 days</div><div class="v">{money(risk_total)}</div><div class="n">if nothing is sent</div></div>
 </div>
 <div class="chips"><span class="lbl">Top {N} by status</span>{chips_row}
  <a class="btn" id="csv" download="{D["client"]}-inventory-forecast-skus-{D["inventory_snapshot"]}.csv">Download CSV &middot; {("all " + str(n_skus)) if n_skus == n_total_skus else ("top " + str(n_skus))} SKUs</a></div>
</div></div>

<main><div class="wrap">
 <section class="block">
  <div class="block-h"><h2>Needs stock now</h2><p>Critical: out of stock or out within {LEAD} days. Ship this month: out within {LEAD + 30} days. Sorted by days of cover.</p></div>
  <div class="block-b">
  {f"""<table class="data flag"><thead><tr><th>Product</th><th>Why it is flagged</th><th class="num">Available</th><th class="num">Inbound</th><th class="num">Expected,<br>next 30 days</th><th>Days of cover</th><th>Runs out</th><th>Ship by</th><th class="num">Units to send<br>expected / high</th><th class="num">Amazon<br>recommends</th></tr></thead><tbody>{flag_rows}</tbody></table>""" if flag else '<p style="padding:14px 0">No top seller runs out within ' + str(LEAD + 30) + ' days.</p>'}
  {f'<p class="others"><b>Not flagged:</b> {others_txt}.</p>' if others else ""}
  </div>
 </section>

 <section class="block">
  <div class="block-h"><h2>Demand against stock, next 13 weeks</h2><p>Top {len(fba)} FBA sellers. The orange line counts each product's own stock only: stock on one product cannot fill demand for another.{(" Demand starts to outrun stock the week of " + gap_week + ".") if gap_week else ""}</p></div>
  <div class="block-b"><div class="acct" id="acct"></div>
   <div class="legend"><span><i class="sw sw-line" style="background:#5b6373"></i>Expected demand, cumulative</span><span><i class="sw sw-dash"></i>High-case demand</span><span><i class="sw sw-line" style="background:#FF9900"></i>Demand current stock can serve</span></div></div>
 </section>

 <section class="block"><details class="drop"><summary><h2>Units needed each month</h2><span class="tog">Show</span></summary>
  <div class="block-b"><table class="data"><thead><tr><th>Product</th>{"".join(f'<th class="num">{mlabel(m)}</th>' for m in fm)}<th class="num">3 months</th></tr></thead><tbody>{month_rows}</tbody></table>
  <p class="sub" style="margin-top:8px">Expected units; below each, the high case and the same month last year (LY).</p></div>
 </details></section>

 <section class="block">
  <div class="block-h"><h2>Top {len(det)} sellers in detail</h2><p>24 months of units sold with the next 3 months, and FBA stock with its projected run-down.</p></div>
  {details}
 </section>
</div></main>
{footer}
<script>
var CD = {chart_data};
var AC = {acct_chart};
var CSV = {json.dumps(csv)};
document.getElementById('csv').href = 'data:text/csv;charset=utf-8,' + encodeURIComponent(CSV);
'''
JS_OLD = "function el(t,a){var e=document.createElementNS('http://www.w3.org/2000/svg',t);for(var k in a)e.setAttribute(k,a[k]);return e;}\nfunction fmt(v){return Math.round(v).toLocaleString('en-US');}\nfunction nice(m){var p=Math.pow(10,Math.floor(Math.log10(m||1)));var s=[1,1.2,1.5,2,2.5,3,4,5,6,8,10];for(var i=0;i<s.length;i++)if(s[i]*p>=m)return s[i]*p;return 10*p;}\nfunction frame(box,ymax,W,H,L,B){var svg=el('svg',{viewBox:'0 0 '+W+' '+H,preserveAspectRatio:'none'});var top=nice(ymax*1.05);\n for(var g=0;g<=4;g++){var y=H-B-(H-B-10)*g/4;svg.appendChild(el('line',{x1:L,x2:W,y1:y,y2:y,stroke:'#ecebe6','stroke-width':1}));\n  var t=el('text',{x:L-6,y:y+4,'text-anchor':'end','font-size':10,fill:'#888'});t.textContent=fmt(top*g/4);svg.appendChild(t);}\n box.appendChild(svg);return {svg:svg,top:top};}\nfunction tipOn(box){var t=document.createElement('div');t.className='tip';box.parentNode.appendChild(t);return t;}\nfunction show(t,box,evt,html){t.innerHTML=html;t.style.display='block';var r=box.parentNode.getBoundingClientRect();\n var x=evt.clientX-r.left+12,y=evt.clientY-r.top-34;if(x>r.width-170)x=evt.clientX-r.left-170;t.style.left=x+'px';t.style.top=y+'px';}\nfunction demand(box,d){var W=560,H=220,L=40,B=26;var n=d.monthly.length+d.fc.length;var mx=0;d.monthly.forEach(function(v){if(v>mx)mx=v;});d.fc.forEach(function(f){if(f[2]>mx)mx=f[2];});\n var f=frame(box,mx,W,H,L,B),svg=f.svg,top=f.top,bw=(W-L)/n,tip=tipOn(box);\n function Y(v){return H-B-(H-B-10)*v/top;}\n var defs=el('defs',{});var pat=el('pattern',{id:'h'+box.dataset.i,width:5,height:5,patternUnits:'userSpaceOnUse',patternTransform:'rotate(45)'});\n pat.appendChild(el('rect',{width:5,height:5,fill:'#ffe2b3'}));pat.appendChild(el('rect',{width:2,height:5,fill:'#FF9900'}));defs.appendChild(pat);svg.appendChild(defs);\n function bar(i,v,fill,lab,html){if(v==null)return;var x=L+i*bw+1,w=Math.max(2,bw-2),y=Y(v);var r=el('path',{d:'M'+x+','+(H-B)+'V'+(y+3)+'q0,-3 3,-3h'+(w-6)+'q3,0 3,3V'+(H-B)+'Z',fill:fill});svg.appendChild(r);\n  var hit=el('rect',{x:L+i*bw,y:10,width:bw,height:H-B-10,fill:'transparent'});hit.addEventListener('mousemove',function(e){show(tip,box,e,html);});hit.addEventListener('mouseleave',function(){tip.style.display='none';});svg.appendChild(hit);\n  if(lab){var t=el('text',{x:L+i*bw+bw/2,y:H-B+14,'text-anchor':'middle','font-size':9.5,fill:'#888'});t.textContent=lab;svg.appendChild(t);}}\n d.monthly.forEach(function(v,i){bar(i,v,'#5b6373',(i%3==0)?d.months[i]:'', '<b>'+d.months[i]+'</b><br>'+(v==null?'no sales':fmt(v)+' units sold'));});\n d.fc.forEach(function(fc,j){var i=d.monthly.length+j;bar(i,fc[2],'url(#h'+box.dataset.i+')',null,'');bar(i,fc[1],'#FF9900',j==0?'Next 3':null,'<b>'+fc[0]+' forecast</b><br>Expected '+fmt(fc[1])+'<br>High case '+fmt(fc[2]));});\n var xs=L+d.monthly.length*bw;svg.appendChild(el('line',{x1:xs,x2:xs,y1:10,y2:H-B,stroke:'#111318','stroke-dasharray':'3 3','stroke-width':1}));\n svg.appendChild(el('line',{x1:L,x2:W,y1:H-B,y2:H-B,stroke:'#bbb','stroke-width':1}));}\nfunction stock(box,d){var W=560,H=220,L=44,B=26;var hist=d.inv_weeks,pr=d.proj,n=hist.length+pr.length-1;var mx=d.min;hist.forEach(function(v){if(v>mx)mx=v;});pr.forEach(function(p){if(p[1]>mx)mx=p[1];});\n var f=frame(box,mx,W,H,L,B),svg=f.svg,top=f.top,dx=(W-L-8)/(n-1),tip=tipOn(box);function Y(v){return H-B-(H-B-10)*v/top;}function X(i){return L+4+i*dx;}\n var y0=Y(d.min);svg.appendChild(el('line',{x1:L,x2:W,y1:y0,y2:y0,stroke:'#c0392b','stroke-dasharray':'5 4','stroke-width':1.5}));\n function line(pts,col,dash){svg.appendChild(el('path',{d:pts.map(function(p,k){return (k?'L':'M')+p[0]+','+p[1];}).join(''),fill:'none',stroke:col,'stroke-width':2,'stroke-dasharray':dash||'','stroke-linejoin':'round'}));}\n var h=hist.map(function(v,i){return [X(i),Y(v)];});line(h,'#5b6373');\n var o=hist.length-1;line(pr.map(function(p,k){return [X(o+k),Y(p[2])];}),'#FF9900','4 3');line(pr.map(function(p,k){return [X(o+k),Y(p[1])];}),'#FF9900');\n svg.appendChild(el('line',{x1:X(o),x2:X(o),y1:10,y2:H-B,stroke:'#111318','stroke-dasharray':'3 3','stroke-width':1}));\n var labs=d.inv_labels.concat(pr.slice(1).map(function(p){return p[0];}));\n labs.forEach(function(lb,i){if(i%3==0){var t=el('text',{x:X(i),y:H-B+14,'text-anchor':'middle','font-size':9.5,fill:'#888'});t.textContent=lb;svg.appendChild(t);}\n  var html=i<=o?'<b>Week of '+lb+'</b><br>'+fmt(hist[i])+' available'+(i==o?'<br><i>today</i>':''):'<b>'+lb+' (projected)</b><br>Expected '+fmt(pr[i-o][1])+'<br>High case '+fmt(pr[i-o][2]);\n  var hit=el('rect',{x:X(i)-dx/2,y:10,width:dx,height:H-B-10,fill:'transparent'});hit.addEventListener('mousemove',function(e){show(tip,box,e,html+'<br>Amazon min '+fmt(d.min));});hit.addEventListener('mouseleave',function(){tip.style.display='none';});svg.appendChild(hit);});\n svg.appendChild(el('line',{x1:L,x2:W,y1:H-B,y2:H-B,stroke:'#bbb','stroke-width':1}));}\n"
page += JS_OLD + """
function acct(box,d){var W=1000,H=260,L=56,B=28,R=10;var mx=0;d.series.forEach(function(s){s.v.forEach(function(v){if(v>mx)mx=v;});});
 var svg=el('svg',{viewBox:'0 0 '+W+' '+H,preserveAspectRatio:'none'});box.appendChild(svg);var top=nice(mx*1.05),n=d.labels.length;
 function X(i){return L+(W-L-R)*i/(n-1);}function Y(v){return H-B-(H-B-10)*v/top;}
 for(var g=0;g<=4;g++){var y=Y(top*g/4);svg.appendChild(el('line',{x1:L,x2:W-R,y1:y,y2:y,stroke:'#eceae4'}));var t=el('text',{x:L-8,y:y+4,'text-anchor':'end','font-size':11,fill:'#7a7f88'});t.textContent=fmt(top*g/4);svg.appendChild(t);}
 d.labels.forEach(function(lb,i){if(i%2==0){var t=el('text',{x:X(i),y:H-8,'text-anchor':i==0?'start':'middle','font-size':11,fill:'#7a7f88'});t.textContent=lb;svg.appendChild(t);}});
 var s=d.series;var gap=s[0].v.map(function(v,i){return [X(i),Y(v)];}).concat(s[2].v.map(function(v,i){return [X(i),Y(v)];}).reverse());
 svg.appendChild(el('path',{d:gap.map(function(p,k){return (k?'L':'M')+p[0]+','+p[1];}).join('')+'Z',fill:'#b3261e','fill-opacity':0.08}));
 s.forEach(function(se){svg.appendChild(el('path',{d:se.v.map(function(v,i){return (i?'L':'M')+X(i)+','+Y(v);}).join(''),fill:'none',stroke:se.c,'stroke-width':2.4,'stroke-dasharray':se.dash||'','stroke-linejoin':'round'}));});
 var vl=el('line',{y1:10,y2:H-B,stroke:'#111318','stroke-opacity':0.3,'stroke-dasharray':'3 3'});vl.style.display='none';svg.appendChild(vl);
 var tip=document.createElement('div');tip.className='tip';box.appendChild(tip);
 svg.addEventListener('mousemove',function(e){var r=svg.getBoundingClientRect(),x=(e.clientX-r.left)/r.width*W,i=Math.max(0,Math.min(n-1,Math.round((x-L)/(W-L-R)*(n-1))));
  vl.setAttribute('x1',X(i));vl.setAttribute('x2',X(i));vl.style.display='';
  tip.innerHTML='<b>'+(i==0?'Today':'By '+d.labels[i])+'</b><br>'+s.map(function(se){return se.name+': '+fmt(se.v[i]);}).join('<br>')+'<br>Not covered: '+fmt(s[0].v[i]-s[2].v[i]);
  tip.style.display='block';var px=X(i)/W*r.width;tip.style.left=(px+220>r.width?px-230:px+14)+'px';tip.style.top='8px';});
 svg.addEventListener('mouseleave',function(){tip.style.display='none';vl.style.display='none';});}
acct(document.getElementById('acct'),AC);
document.querySelectorAll('.chart').forEach(function(b){var d=CD[+b.dataset.i];(b.dataset.kind=='demand'?demand:stock)(b,d);});
</script>
</body></html>"""
open(OUT, "w", encoding="utf-8").write(page)
if CSV_OUT: open(CSV_OUT, "w", encoding="utf-8").write(csv)
print("wrote", OUT, n_skus, "skus")
