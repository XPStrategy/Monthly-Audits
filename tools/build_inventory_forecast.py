#!/usr/bin/env python3
"""XP Strategy - Inventory Forecast page (top 10 ASINs) for the account hub.

Usage: python3 build_inventory_forecast.py data.json out.html [out_calc.json]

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

D = json.load(open(sys.argv[1]))
OUT = sys.argv[2]
LEAD, TARGET = D["lead_time_days"], D["target_cover_days"]
RUN = dt.date.fromisoformat(D["inventory_snapshot"])
FC_MONTHS = [("2026-12", 31), ("2027-01", 31), ("2027-02", 28)]
LY_FOR = {"2026-12": "2025-12", "2027-01": "2026-01", "2027-02": "2026-02"}
LY_REF = ["2025-09", "2025-10", "2025-11"]
MONTHS = D["months"]


def mlabel(ym):
    y, m = ym.split("-"); return dt.date(int(y), int(m), 1).strftime("%b %y")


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
    ok = [x for x, i in zip(w, inv) if i >= x]  # constrained week: avg units available below that week's sales
    constrained = len(w) - len(ok)
    last4 = [x for x, i in list(zip(w, inv))[-4:] if i >= x] or w[-4:]
    r4, r13 = sum(last4) / len(last4) / 7, sum(ok or w) / len(ok or w) / 7
    base = 0.6 * r4 + 0.4 * r13
    mean, sd = sum(w) / len(w), math.sqrt(sum((x - sum(w) / len(w)) ** 2 for x in w) / (len(w) - 1))
    cv = sd / mean if mean else 0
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
    fc = []
    for fm, days in FC_MONTHS:
        r = seas[fm][0]
        fc.append({"month": fm, "base": round(base * r * days), "high": round(base * r * days * (1 + 1.28 * cv)),
                   "season": r, "season_used": seas[fm][1]})
    # revenue at risk: base demand days with no stock in the next 90 days if nothing is sent
    gap = max(0, 90 - cover_b)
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
                 "l30_units": a["monthly"][-1], "l30_sales": round(a["monthly"][-1] * a["price"])})

if len(sys.argv) > 3:
    json.dump(rows, open(sys.argv[3], "w"), indent=1)

# ---------- page ----------
esc = html.escape
def fd(s):
    return dt.date.fromisoformat(s).strftime("%b %-d") if s else "after 12 months"
def n(x): return f"{x:,.0f}"

crit = [r for r in rows if r["rank"] <= 1]
plan = [r for r in rows if r["rank"] == 2]
over = [r for r in rows if r["rank"] == 4]
risk_total = sum(r["rev_at_risk_90d"] for r in rows)
units_send = sum(r["send_units"] for r in rows if r["rank"] <= 2)
by_status = sorted(rows, key=lambda r: (r["rank"], r["cover_base"]))

def obs_text():
    t = []
    t.append(f"{len(crit)} of 10 top sellers run out within {LEAD + 30} days at current demand: " +
             ", ".join(f"{esc(r['name'].split(' (')[0])} ({r['cover_base']} days)" for r in sorted(crit, key=lambda r: r['cover_base'])) + "." if crit else
             f"None of the top 10 run out within {LEAD + 30} days at current demand.")
    if plan:
        t.append(f"{len(plan)} more need a shipment planned this month: " +
                 ", ".join(f"{esc(r['name'].split(' (')[0])} ({r['cover_base']} days)" for r in plan) + ".")
    if over:
        t.append("Overstock watch: " + ", ".join(f"{esc(r['name'].split(' (')[0])} ({r['cover_base'] if r['cover_base'] < 365 else '365+'} days)" for r in over) + ".")
    return " ".join(t)

status_cls = {"Critical": "st-crit", "Ship this month": "st-warn", "Plan reorder": "st-plan", "Healthy": "st-good", "Overstock watch": "st-over"}
status_icon = {"Critical": "&#9888;", "Ship this month": "&#9650;", "Plan reorder": "&#9679;", "Healthy": "&#10003;", "Overstock watch": "&#9660;"}

def badge(s): return f'<span class="st {status_cls[s]}">{status_icon[s]} {s}</span>'

summary_rows = "".join(
    f'<tr data-slide="{i}"><td><b>{esc(r["name"])}</b><div class="sub">{r["asin"]}</div></td><td>{badge(r["status"])}</td>'
    f'<td class="num">{n(r["base_daily"]*30)}</td><td class="num">{n(r["onhand"])}</td><td class="num">{n(r["inv"]["min_level"])}</td>'
    f'<td class="num"><b>{r["cover_base"] if r["cover_base"]<365 else "365+"}</b> / {r["cover_high"] if r["cover_high"]<365 else "365+"}</td>'
    f'<td>{fd(r["stockout_base"])}</td><td>{fd(r["ship_by"]) if r["ship_by"] else "&mdash;"}{" <span class=late>late</span>" if r["ship_by"] and r["ship_by"] < D["inventory_snapshot"] else ""}</td>'
    f'<td class="num">{n(r["send_units"]) if r["send_units"] else "&mdash;"}</td>'
    f'<td class="num">{n(r["inv"]["amz_rec_qty"]) if r["inv"]["amz_rec_qty"] else "&mdash;"}</td></tr>'
    for i, r in enumerate(rows, start=1))

def slide(i, r):
    fc = r["forecast"]
    fc_rows = "".join(f'<tr><td>{mlabel(f["month"])}</td><td class="num">{n(f["base"])}</td><td class="num">{n(f["high"])}</td>'
                      f'<td class="num">{n(r["eom_base"].get(f["month"],0))}</td><td class="num">{f["season"]:.2f}{"" if f["season_used"] else "*"}</td></tr>' for f in fc)
    yoy_ly = r["monthly"][-13] if r["monthly"][-13] else None
    dec_ly = r["monthly"][12]
    notes = []
    if r["constrained_weeks"]:
        notes.append(f'{r["constrained_weeks"]} of the last 13 weeks had less stock on hand than that week\'s sales; those weeks are left out of the demand rate.')
    if r["below_min"]:
        notes.append(f'On-hand is below Amazon\'s minimum inventory level ({n(r["inv"]["min_level"])}): low-inventory-level fee risk.')
    if r["inv"]["amz_rec_qty"]:
        notes.append(f'Amazon recommends sending {n(r["inv"]["amz_rec_qty"])} units by {fd(r["inv"]["amz_rec_date"])}.')
    if r["inv"]["reserved"] > 0.2 * max(1, r["inv"]["available"]):
        notes.append(f'{n(r["inv"]["reserved"])} units are reserved (FC transfer / processing / customer orders) and not counted as available.')
    # O/D/R
    if r["rank"] <= 1:
        rec = (f'Send {n(r["send_units"])} units to FBA {("by " + fd(r["ship_by"])) if r["ship_by"] and r["ship_by"] >= D["inventory_snapshot"] else "this week"} '
               f'to cover {LEAD} days of transit plus {TARGET} days at the high-demand pace. Until it checks in, hold ad budgets on this ASIN flat so the last units are not spent on paid traffic.')
        diag = f'Current stock covers {r["cover_base"]} days at the expected pace ({r["cover_high"]} at the high case) against a {LEAD}-day replenishment window.'
    elif r["rank"] == 2:
        rec = f'Plan a shipment of about {n(r["send_units"])} units to leave the warehouse by {fd(r["ship_by"])}. No ad changes needed.'
        diag = f'{r["cover_base"]} days of cover: enough for December, but runs out in {fd(r["stockout_base"])} if nothing is sent.'
    elif r["rank"] == 4:
        rec = 'No shipment needed. Stock supports more demand: this is the ASIN to push with ads or a promotion if the goal is sell-through.'
        diag = f'{r["cover_base"] if r["cover_base"]<365 else "365+"} days of cover at the current pace, well above Amazon\'s minimum level of {n(r["inv"]["min_level"])}.'
    else:
        rec = f'No shipment needed this month. Re-check next month; next shipment should leave by {fd(r["ship_by"])}.'
        diag = f'{r["cover_base"]} days of cover at the expected pace ({r["cover_high"]} at the high case).'
    trend = r["rate4"] / r["rate13"] - 1 if r["rate13"] else 0
    obs = (f'Selling {n(r["base_daily"]*7)} units a week (last 4 weeks {"+" if trend>=0 else ""}{trend*100:.0f}% vs the 13-week pace). '
           f'{n(r["onhand"])} units available or inbound at FBA.')
    return f'''
<section class="slide" id="s{i}" data-i="{i}">
 <div class="slide-head"><div><div class="eyebrow">Top seller #{i} &middot; {r["asin"]}</div><h2>{esc(r["name"])}</h2></div>{badge(r["status"])}</div>
 <div class="kpi-grid">
  <div class="kpi"><div class="kl">Expected demand, next 30 days</div><div class="kv">{n(r["forecast"][0]["base"])}</div><div class="ks">high case {n(r["forecast"][0]["high"])}</div></div>
  <div class="kpi"><div class="kl">Available + inbound at FBA</div><div class="kv">{n(r["onhand"])}</div><div class="ks">Amazon min level {n(r["inv"]["min_level"])}</div></div>
  <div class="kpi"><div class="kl">Days of cover</div><div class="kv">{r["cover_base"] if r["cover_base"]<365 else "365+"}</div><div class="ks">runs out {fd(r["stockout_base"])}</div></div>
  <div class="kpi"><div class="kl">Units to send</div><div class="kv">{n(r["send_units"]) if r["send_units"] else "0"}</div><div class="ks">{"ship by " + fd(r["ship_by"]) if r["send_units"] and r["ship_by"] else "covers lead time + " + str(TARGET) + " days"}</div></div>
 </div>
 <div class="charts">
  <div class="chart-card"><h4>Monthly units sold, last 24 months, and the next 3 months</h4><div class="chart" data-kind="demand" data-i="{i-1}"></div>
   <div class="legend"><span><i class="sw sw-act"></i>Units sold</span><span><i class="sw sw-fc"></i>Expected</span><span><i class="sw sw-hi"></i>High case</span></div></div>
  <div class="chart-card"><h4>Units available at FBA: last 14 weeks and projection</h4><div class="chart" data-kind="stock" data-i="{i-1}"></div>
   <div class="legend"><span><i class="sw sw-act"></i>Available (weekly avg)</span><span><i class="sw sw-fc"></i>Expected run-down</span><span><i class="sw sw-hi"></i>High-case run-down</span><span><i class="sw sw-min"></i>Amazon min level</span></div></div>
 </div>
 <div class="odr">
  <div><h5>Observation</h5><p>{obs}</p></div>
  <div><h5>Diagnosis</h5><p>{diag}</p></div>
  <div><h5>Recommendation</h5><p>{rec}</p></div>
 </div>
 <details class="more"><summary>Forecast table and notes</summary>
  <table class="data"><thead><tr><th>Month</th><th class="num">Expected units</th><th class="num">High case</th><th class="num">End-of-month stock (expected, no shipment)</th><th class="num">Season factor</th></tr></thead><tbody>{fc_rows}</tbody></table>
  <p class="sub">Last December sold {n(dec_ly) if dec_ly else "n/a"} units. {"* no clean history for last year: factor held at 1.00. " if not all(f["season_used"] for f in fc) else ""}{" ".join(notes)}</p>
 </details>
</section>'''

slides = "".join(slide(i, r) for i, r in enumerate(rows, start=1))
title = f'{D["brand"]} &mdash; Inventory Forecast'
run_lbl = RUN.strftime("%b %-d, %Y")
chart_data = json.dumps([{ "months": [mlabel(m) for m in MONTHS], "monthly": r["monthly"],
    "fc": [[mlabel(f["month"]), f["base"], f["high"]] for f in r["forecast"]],
    "inv_weeks": r["inv_weeks"], "inv_labels": [dt.date.fromisoformat(s).strftime("%b %-d") for s in D["inv_week_starts"]],
    "proj": r["proj"],
    "min": r["inv"]["min_level"]} for r in rows])
csv_rows = [["ASIN","Product","Status","Expected units next 30d","High case next 30d","Available","Inbound","Reserved","Amazon min level",
             "Days of cover (expected)","Days of cover (high)","Runs out (expected)","Ship by","Units to send","Amazon rec ship-in qty","Amazon rec ship-in date"]]
for r in rows:
    csv_rows.append([r["asin"], r["name"], r["status"], r["forecast"][0]["base"], r["forecast"][0]["high"], r["inv"]["available"], r["inv"]["inbound"],
                     r["inv"]["reserved"], r["inv"]["min_level"], r["cover_base"], r["cover_high"], r["stockout_base"] or "", r["ship_by"] or "",
                     r["send_units"], r["inv"]["amz_rec_qty"], r["inv"]["amz_rec_date"]])
csv = "\n".join(",".join('"' + str(c).replace('"', '""') + '"' for c in row) for row in csv_rows)

page = f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{D["brand"]} — Inventory Forecast</title>
<style>
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: 'Helvetica Neue', Arial, sans-serif; color: #1a1d24; background: #fafaf7; line-height: 1.5; }}
.hero {{ background: #111318; color: #fff; padding: 28px 40px; }}
.hero-inner {{ display: flex; align-items: center; justify-content: space-between; max-width: 1180px; margin: 0 auto; gap: 16px; }}
.hero-title {{ font-size: 22px; font-weight: 300; letter-spacing: .5px; }} .hero-title strong {{ font-weight: 600; }}
.hero-meta {{ font-size: 13px; opacity: .75; text-align: right; }}
.btn {{ display: inline-block; font-size: 12px; font-weight: 700; color: #111318; background: #FF9900; border: 0; border-radius: 14px;
       padding: 6px 14px; cursor: pointer; text-decoration: none; letter-spacing: .3px; }}
.btn.ghost {{ background: #fff; border: 1px solid #c9ccd2; }}
main {{ max-width: 1180px; margin: 0 auto; padding: 26px 40px 60px; }}
h2 {{ font-size: 24px; font-weight: 600; color: #111318; }}
h4 {{ font-size: 12px; font-weight: 600; margin-bottom: 8px; color: #666; text-transform: uppercase; letter-spacing: .4px; }}
h5 {{ font-size: 11px; text-transform: uppercase; letter-spacing: .6px; color: #111318; margin-bottom: 4px; }}
.sub {{ color: #666; font-size: 12.5px; }}
.eyebrow {{ font-size: 11px; text-transform: uppercase; letter-spacing: .8px; color: #b36b00; font-weight: 700; margin-bottom: 4px; }}
.slide {{ background: #fff; border: 1px solid #e6e4de; border-radius: 8px; padding: 26px 28px; margin-bottom: 28px; scroll-margin-top: 70px; }}
.slide-head {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 18px; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 18px; }}
.kpi {{ background: #fafaf7; border: 1px solid #e6e4de; border-radius: 6px; padding: 12px 14px; }}
.kl {{ font-size: 11px; color: #666; text-transform: uppercase; letter-spacing: .4px; }}
.kv {{ font-size: 26px; font-weight: 600; color: #111318; margin: 2px 0; }}
.ks {{ font-size: 12px; color: #666; }}
.charts {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }}
.chart-card {{ border: 1px solid #e6e4de; border-radius: 6px; padding: 12px 14px; position: relative; }}
.chart svg {{ width: 100%; height: 220px; display: block; overflow: visible; }}
.legend {{ display: flex; flex-wrap: wrap; gap: 4px 14px; font-size: 11.5px; color: #444; margin-top: 6px; }}
.sw {{ display: inline-block; width: 12px; height: 10px; border-radius: 2px; margin-right: 5px; vertical-align: -1px; }}
.sw-act {{ background: #5b6373; }} .sw-fc {{ background: #FF9900; }}
.sw-hi {{ background: repeating-linear-gradient(45deg,#FF9900 0 2px,#ffe2b3 2px 5px); }}
.sw-min {{ background: none; border-top: 2px dashed #c0392b; height: 0; width: 14px; vertical-align: 3px; }}
.odr {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; }}
.odr > div {{ border-left: 3px solid #FF9900; padding: 4px 12px; font-size: 14px; }}
.odr > div:last-child {{ border-left-color: #111318; background: #fff7ea; }}
details.more {{ margin-top: 14px; font-size: 13px; }} details.more summary {{ cursor: pointer; color: #b36b00; font-weight: 600; }}
details.more table {{ margin: 10px 0; }}
table.data {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
table.data th {{ text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .4px; color: #666; border-bottom: 2px solid #e6e4de; padding: 7px 8px; font-weight: 600; }}
table.data td {{ border-bottom: 1px solid #eee; padding: 8px; vertical-align: top; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
table.sum tbody tr {{ cursor: pointer; }} table.sum tbody tr:hover {{ background: #fff7ea; }}
.st {{ display: inline-block; font-size: 11.5px; font-weight: 700; border-radius: 10px; padding: 2px 9px; white-space: nowrap; border: 1px solid; }}
.st-crit {{ color: #a3261b; background: #fdecea; border-color: #e5a29b; }}
.st-warn {{ color: #8a4b00; background: #fff1dc; border-color: #f0b86a; }}
.st-plan {{ color: #5c5200; background: #fbf7d9; border-color: #d9cd6b; }}
.st-good {{ color: #1d6b3a; background: #e8f5ec; border-color: #9fd2b0; }}
.st-over {{ color: #34508a; background: #eaf0fb; border-color: #a9bde6; }}
.late {{ font-size: 10.5px; font-weight: 700; color: #a3261b; text-transform: uppercase; }}
.cover-card .kpi-grid {{ margin-top: 6px; }}
.method li {{ margin: 0 0 8px 18px; font-size: 14px; }}
.tip {{ position: absolute; pointer-events: none; background: #111318; color: #fff; font-size: 12px; padding: 6px 9px; border-radius: 4px; display: none; white-space: nowrap; z-index: 5; }}
.toolbar {{ display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 18px; }}
/* presentation mode */
body.present {{ background: #111318; overflow: hidden; }}
body.present .hero, body.present .stick, body.present .linkbar, body.present .toolbar, body.present footer {{ display: none !important; }}
body.present main {{ max-width: none; padding: 0; }}
body.present .slide {{ display: none; position: fixed; inset: 18px 24px 56px; margin: 0; overflow: auto; border-radius: 10px; }}
body.present .slide.on {{ display: block; }}
#pnav {{ display: none; position: fixed; bottom: 12px; left: 0; right: 0; text-align: center; color: #fff; font-size: 13px; z-index: 50; }}
body.present #pnav {{ display: block; }}
#pnav button {{ margin: 0 8px; }}
footer {{ max-width: 1180px; margin: 0 auto; padding: 0 40px 40px; font-size: 12px; color: #666; }}
@media (max-width: 900px) {{ .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }} .charts, .odr {{ grid-template-columns: 1fr; }} }}
@media (max-width: 720px) {{ .hero {{ padding: 20px 16px; }} .hero-inner {{ flex-direction: column; align-items: flex-start; }} .hero-meta {{ text-align: left; }}
  main {{ padding: 18px 12px 40px; }} .slide {{ padding: 18px 14px; }} table.data {{ display: block; overflow-x: auto; white-space: nowrap; }} footer {{ padding: 0 16px 30px; }} }}
</style></head>
<body>
<header class="hero"><div class="hero-inner">
 <div class="hero-title"><strong>{D["brand"]}</strong> &middot; Inventory Forecast &middot; Top 10 sellers</div>
 <div class="hero-meta"><div>Amazon US &middot; FBA</div><div>Run {run_lbl}</div></div>
</div></header>
<main>
 <div class="toolbar"><button class="btn" id="present">Present &#9654;</button>
  <a class="btn ghost" id="csv" download="{D["client"]}-inventory-forecast-{D["inventory_snapshot"]}.csv">Download CSV</a>
  <span class="sub">Present opens one slide per product (arrow keys to move, Esc to exit).</span></div>

 <section class="slide on" id="s0" data-i="0">
  <div class="slide-head"><div><div class="eyebrow">Summary &middot; next 90 days</div><h2>Which top sellers need stock, and when</h2></div></div>
  <div class="kpi-grid">
   <div class="kpi"><div class="kl">Critical or ship this month</div><div class="kv">{len(crit)}</div><div class="ks">run out within {LEAD+30} days</div></div>
   <div class="kpi"><div class="kl">Plan a shipment this month</div><div class="kv">{len(plan)}</div><div class="ks">{LEAD+30}&ndash;90 days of cover</div></div>
   <div class="kpi"><div class="kl">Units to send (flagged ASINs)</div><div class="kv">{n(units_send)}</div><div class="ks">lead time + {TARGET} days, high case</div></div>
   <div class="kpi"><div class="kl">Sales at risk, next 90 days</div><div class="kv">${n(risk_total)}</div><div class="ks">if nothing is sent</div></div>
  </div>
  <div class="odr" style="margin-bottom:18px">
   <div><h5>Observation</h5><p>{obs_text()}</p></div>
   <div><h5>Diagnosis</h5><p>Demand on the top 10 is steady; the risk is supply. None of the flagged ASINs has a meaningful shipment open to FBA (under 60 units inbound each), so the clock is the {LEAD}-day trip to FBA, not the forecast. Stock held in AWD or the client's warehouse is not visible here and shortens that clock if it exists.</p></div>
   <div><h5>Recommendation</h5><p>Send the flagged shipments this week, in the order below. Hold ad budgets flat on any ASIN under {LEAD} days of cover until its shipment checks in.</p></div>
  </div>
  <table class="data sum"><thead><tr><th>Product</th><th>Status</th><th class="num">Units / 30 days</th><th class="num">Avail + inbound</th><th class="num">Amazon min</th>
   <th class="num">Days of cover<br>expected / high</th><th>Runs out</th><th>Ship by</th><th class="num">Units to send</th><th class="num">Amazon rec qty</th></tr></thead>
   <tbody>{summary_rows}</tbody></table>
  <p class="sub" style="margin-top:8px">Ordered by sales, last 90 days. Click a row to jump to its slide.</p>
 </section>
 {slides}
 <section class="slide" id="s{len(rows)+1}" data-i="{len(rows)+1}">
  <div class="slide-head"><div><div class="eyebrow">How this is built</div><h2>Method and sources</h2></div></div>
  <ul class="method">
   <li><b>Expected demand</b>: 60% last 4 weeks + 40% last 13 weeks of units ordered, leaving out weeks the ASIN had less stock on hand than it sold.</li>
   <li><b>Seasonality</b>: last year's December, January and February against last year's September&ndash;November, half-weighted and capped at 0.85&ndash;1.20. Held at 1.00 for products without a clean year of history (launch, stockouts or lost buy box last year).</li>
   <li><b>High case</b>: expected demand plus 1.28 standard deviations of the last 13 weekly totals, about a 90th-percentile week, held for the whole month. Used to size shipments, so they still cover a strong month.</li>
   <li><b>Days of cover</b>: units available plus inbound at FBA, drawn down day by day. Reserved units (FC transfers, processing, open orders) and stock outside FBA (AWD, own warehouse) are not counted.</li>
   <li><b>Ship by and units to send</b>: assumes {LEAD} days from the warehouse to FBA check-in, and sends enough for that trip plus {TARGET} days at the high case. Confirm the lead time with the client; change it and the dates move.</li>
   <li><b>Amazon's own numbers</b> (minimum inventory level, recommended ship-in quantity and date) are shown next to ours for comparison.</li>
   <li><b>Sources</b>: Seller Central Sales &amp; Traffic (units ordered by child ASIN) and the FBA Inventory Planning report, through Marketplace Ad Pros. No downloads needed; rerun monthly.</li>
  </ul>
 </section>
</main>
<div id="pnav"><button class="btn ghost" id="prev">&#9664; Prev</button><span id="pcount"></span><button class="btn ghost" id="next">Next &#9654;</button><button class="btn ghost" id="exit">Exit</button></div>
<footer>Sales data through {dt.date.fromisoformat(D["sales_through"]).strftime("%b %-d, %Y")} (last 24 months) &middot; FBA inventory snapshot {run_lbl} &middot; Amazon US marketplace.</footer>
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
document.querySelectorAll('table.sum tbody tr').forEach(function(tr){{tr.addEventListener('click',function(){{var s=+tr.dataset.slide;
 if(document.body.classList.contains('present'))go(s);else document.getElementById('s'+s).scrollIntoView({{behavior:'smooth'}});}});}});
var S=[].slice.call(document.querySelectorAll('.slide')),cur=0;
function go(i){{cur=Math.max(0,Math.min(S.length-1,i));S.forEach(function(s,k){{s.classList.toggle('on',k==cur);}});document.getElementById('pcount').textContent=(cur+1)+' / '+S.length;}}
document.getElementById('present').onclick=function(){{document.body.classList.add('present');go(0);if(document.documentElement.requestFullscreen)document.documentElement.requestFullscreen().catch(function(){{}});}};
function exit(){{document.body.classList.remove('present');S.forEach(function(s){{s.classList.add('on');}});if(document.fullscreenElement)document.exitFullscreen();}}
document.getElementById('exit').onclick=exit;document.getElementById('prev').onclick=function(){{go(cur-1);}};document.getElementById('next').onclick=function(){{go(cur+1);}};
document.addEventListener('keydown',function(e){{if(!document.body.classList.contains('present'))return;if(e.key=='ArrowRight'||e.key=='PageDown'||e.key==' ')go(cur+1);else if(e.key=='ArrowLeft'||e.key=='PageUp')go(cur-1);else if(e.key=='Escape')exit();}});
document.addEventListener('fullscreenchange',function(){{if(!document.fullscreenElement&&document.body.classList.contains('present'))exit();}});
S.forEach(function(s){{s.classList.add('on');}});
</script>
</body></html>'''
open(OUT, "w", encoding="utf-8").write(page)
print("wrote", OUT)
