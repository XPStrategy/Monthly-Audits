#!/usr/bin/env python3
"""Build the T12 Overview page (hub/t12.html): Amazon's 12-day Black Friday / Cyber Monday event,
this year vs the two before, across the hub accounts.

Data: a folder of JSON files ({"rows": [...]}) built from Marketplace Ad Pros (Seller Central sp_sales_traffic,
live Sales API for days not yet in reports, Amazon Ads SP+SB+SD) and MerchantSpring (sales and advertising by
channel). Raw data stays in Drive, not in this repo; the page embeds only the aggregates below.

    t12_days.json      n, day, date2024/2025/2026, s2024/s2025/s2026, yoy_usd, yoy_pct, x2024/x2025/x2026
    agency_years.json  year, t12, d1, bf, cm, mid_avg, bf_x, cm_x, yoy_pct, bf_yoy, cm_yoy, d1_yoy, all_us, all_us_yoy, up, down, top3_share
    clients_core.json  brand, t2024..t2026, yoy_usd, yoy_pct, bf_yoy_pct, cm_yoy_pct, peak_day, spend25, spend26, spend_yoy_pct, acos26, tacos26
    clients_extra.json brand, type, t2025, t2026, yoy_usd, yoy_pct, bf_yoy_pct, cm_yoy_pct, spend26, note
    clients_all.json   brand, t2025, t2026, yoy_usd, yoy_pct
    client_days.json   brand, n, day, x (day sales / median of event days 2-7)
    pre_daily.json     year, date, offset (days before kickoff), sales
    pre_summary.json   year, oct_avg, pre_avg, pct_vs_oct, oct_yoy, pre_yoy, last7_pre, kick_vs_last7
    ads_daily.json     date, spend, adsales, phase
    ads_summary.json   spend25, spend26, spend_yoy_pct, acos25, acos26, pre_day_spend26, t12_day_spend26, spend_lift_pct
    intl.json          brand, country, t2025, t2026, yoy_pct

    python3 tools/build_t12.py --repo . --data <folder> --year 2026 --report-date 2026-12-01
"""
import argparse, json, os, sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_monthly as P  # noqa: E402

B, H, esc = P.B, P.H, P.esc

NAMES = ["t12_days", "agency_years", "clients_core", "clients_extra", "clients_all", "client_days",
         "pre_daily", "pre_summary", "ads_daily", "ads_summary", "intl"]

CSS = """
.tabs-top { display:flex; flex-wrap:wrap; gap:6px; margin: 0 0 18px; }
.tabs-top a { font-size: 13px; padding: 7px 14px; border: 1px solid %(border)s; border-radius: 6px; text-decoration: none; color: %(ink)s; background:#fff; }
.tabs-top a.on { background: %(dark)s; color: #fff; border-color: %(dark)s; }
.eyebrow { color: %(accent)s; font-size: 12px; font-weight: 600; letter-spacing: .05em; text-transform: uppercase; margin: 4px 0 6px; }
h1.t { font-size: 28px; font-weight: 600; color: %(dark)s; line-height: 1.25; margin-bottom: 10px; }
.lede { font-size: 16px; max-width: 78ch; margin-bottom: 8px; }
.sub { font-size: 13px; color: %(muted)s; max-width: 90ch; margin-bottom: 12px; }
h2 { display:flex; gap:10px; align-items:baseline; margin-top: 38px; }
h2 .num { color: %(accent)s; }
h3 { font-size: 15px; font-weight: 600; color: %(dark)s; margin: 24px 0 8px; }
.tiles { display:grid; grid-template-columns: repeat(auto-fit, minmax(170px,1fr)); gap: 12px; margin: 20px 0 8px; }
.tile { background:#fff; border:1px solid %(border)s; border-radius:6px; padding: 14px 16px; }
.tile.hero { border-top: 3px solid %(accent)s; }
.tile .k { font-size: 12px; color: %(muted)s; }
.tile .big { font-size: 26px; font-weight: 600; color: %(dark)s; font-variant-numeric: tabular-nums; margin: 2px 0; }
.tile .chg { font-size: 12.5px; font-variant-numeric: tabular-nums; }
.good { color: %(good)s; } .bad { color: %(bad)s; }
ul.ins, ol.recs { padding-left: 1.3em; max-width: 90ch; }
ul.ins li, ol.recs li { margin-bottom: 10px; }
ol.recs li::marker { color: %(accent)s; font-weight: 700; }
.card { background:#fff; border:1px solid %(border)s; border-radius:6px; padding: 16px; margin: 10px 0; }
.chart { position: relative; width: 100%%; }
.chart svg text { font-size: 11.5px; fill: %(muted)s; font-family: 'Helvetica Neue', Arial, sans-serif; }
.legend { display:flex; flex-wrap:wrap; gap:16px; font-size: 12px; color: %(muted)s; margin: 4px 0; }
.sw { display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:5px; vertical-align:-1px; }
.tip { position:absolute; pointer-events:none; background:#fff; border:1px solid %(border)s; box-shadow: 0 4px 14px rgba(0,0,0,.12); border-radius:6px; padding:6px 9px; font-size:12px; white-space:nowrap; display:none; z-index:5; }
.tw { overflow-x:auto; }
table.tb { border-collapse: collapse; width: 100%%; font-size: 12.5px; font-variant-numeric: tabular-nums; background:#fff; }
table.tb th { text-align:right; font-weight:600; color:%(muted)s; padding: 7px 8px; border-bottom: 1px solid %(border)s; white-space:nowrap; }
table.tb td { text-align:right; padding: 6px 8px; border-bottom: 1px solid %(border)s; white-space:nowrap; }
table.tb th:first-child, table.tb td:first-child { text-align:left; }
table.tb.big { font-size: 14px; } table.tb.big td:nth-child(2) { font-weight: 600; }
details.notes { margin-top: 30px; font-size: 12.5px; color: %(muted)s; }
details.notes summary { cursor:pointer; color: %(ink)s; }
details.notes p { margin-top: 8px; max-width: 95ch; }
@media print { .tabs-top { display:none !important; } }
""" % dict(border=B.BORDER, ink=B.INK, dark=B.DARK, accent=B.ACCENT, muted=B.MUTED, good=B.GOOD, bad=B.BAD)

JS = r"""
(function(){
var D = window.T12, A = '#FF9900', C25 = '#8a8a8a', C24 = '#d4d1c8', BAD = '#b4413c', NS = 'http://www.w3.org/2000/svg';
function fmt(v, f){ if (v == null) return '—';
  var a = Math.abs(v);
  if (f === 'usd') return '$' + Math.round(v).toLocaleString('en-US');
  if (f === 'k') return a >= 1e6 ? '$' + (v/1e6).toFixed(2) + 'M' : a >= 1e3 ? '$' + Math.round(v/1e3) + 'K' : '$' + Math.round(v);
  if (f === 'sk') return (v > 0 ? '+' : v < 0 ? '−' : '') + fmt(a, 'k');
  if (f === 'pct') return v.toFixed(1) + '%';
  if (f === 'sp') return (v > 0 ? '+' : '') + v.toFixed(1) + '%';
  if (f === 'sp0') return (v > 0 ? '+' : '') + v.toFixed(0) + '%';
  if (f === 'x') return v.toFixed(2) + '×';
  return String(v); }
function el(n, at, p){ var e = document.createElementNS(NS, n); for (var k in at) e.setAttribute(k, at[k]); if (p) p.appendChild(e); return e; }
function txt(p, x, y, s, at){ var t = el('text', Object.assign({x:x, y:y}, at||{}), p); t.textContent = s; return t; }
function tipFor(box){ var t = document.createElement('div'); t.className = 'tip'; box.appendChild(t);
  return { show: function(ev, lines){ t.innerHTML = ''; lines.forEach(function(l, i){ var d = document.createElement('div'); d.textContent = l; if (!i) d.style.fontWeight = 600; t.appendChild(d); });
    t.style.display = 'block'; var r = box.getBoundingClientRect(), x = ev.clientX - r.left + 12, y = ev.clientY - r.top + 12;
    if (x + t.offsetWidth > r.width) x = ev.clientX - r.left - t.offsetWidth - 12; if (y + t.offsetHeight > r.height) y = Math.max(0, ev.clientY - r.top - t.offsetHeight - 12);
    t.style.left = x + 'px'; t.style.top = y + 'px'; }, hide: function(){ t.style.display = 'none'; } }; }
function nice(m){ var p = Math.pow(10, Math.floor(Math.log10(m/5))), s = [1,2,2.5,5,10]; for (var i = 0; i < s.length; i++) if (s[i]*p*5 >= m) return s[i]*p; return 10*p; }
function yaxis(svg, W, l, r, top, bot, max, f){ var st = nice(max), g = el('g', {}, svg);
  for (var v = 0; v <= max + 1e-9; v += st){ var y = bot - (bot - top) * v / max; el('line', {x1:l, x2:W-r, y1:y, y2:y, stroke:'#eeece6'}, g); txt(g, l-6, y+4, fmt(v, 'k'), {'text-anchor':'end'}); } }
function box(id){ var b = document.getElementById(id); b.innerHTML = ''; return b; }

function dayChart(){ var b = box('daychart'), W = b.clientWidth, H = 320, l = 56, r = 8, top = 10, bot = H - 44, R = D.t12_days;
  var svg = el('svg', {width:W, height:H, role:'img', 'aria-label':'Sales by T12 event day, 2024 to 2026'}, b), t = tipFor(b);
  var max = Math.max.apply(null, R.map(function(d){ return Math.max(d.s2024, d.s2025, d.s2026); })) * 1.05, st = nice(max); max = Math.ceil(max/st)*st;
  yaxis(svg, W, l, r, top, bot, max); var step = (W - l - r) / R.length, bw = step * 0.8 / 3;
  R.forEach(function(d, i){ var x0 = l + i*step;
    if ([1,9,12].indexOf(d.n) >= 0) el('rect', {x:x0, y:top, width:step, height:bot-top, fill:A, opacity:.07}, svg);
    [[2024,C24],[2025,C25],[2026,A]].forEach(function(p, j){ var v = d['s'+p[0]], h = (bot-top)*v/max;
      var rc = el('rect', {x:x0 + step*.1 + j*bw, y:bot-h, width:bw-1, height:h, fill:p[1], rx:1}, svg);
      rc.addEventListener('mousemove', function(ev){ t.show(ev, [d.day + ' · ' + p[0], d['date'+p[0]], fmt(v,'usd'), p[0] === 2026 ? 'YoY ' + fmt(d.yoy_pct,'sp') : '']); });
      rc.addEventListener('mouseleave', t.hide); });
    var lab = txt(svg, x0 + step/2, bot + 16, 'D' + d.n, {'text-anchor':'middle'}); if ([1,9,12].indexOf(d.n) >= 0) lab.setAttribute('font-weight', 700);
    var k = {1:'Kickoff', 9:'BF', 12:'CM'}[d.n]; if (k && W > 520) txt(svg, x0 + step/2, bot + 32, k, {'text-anchor':'middle', 'font-weight':700}); }); }

function upDown(){ var b = box('updown'), W = b.clientWidth, R = D.clients_all.slice().sort(function(a, c){ return c.yoy_usd - a.yoy_usd; });
  var narrow = W < 560, lw = narrow ? 140 : 220, H = R.length*21 + 30, t = tipFor(b);
  var svg = el('svg', {width:W, height:H, role:'img', 'aria-label':'Change in T12 sales by account, 2026 vs 2025'}, b);
  var ext = Math.max.apply(null, R.map(function(d){ return Math.abs(d.yoy_usd); })), x0 = lw + 50, x1 = W - 60, mid = (x0 + x1)/2, sc = (x1 - x0)/2/ext;
  el('line', {x1:mid, x2:mid, y1:14, y2:H-6, stroke:'#cfccc3'}, svg);
  R.forEach(function(d, i){ var y = 20 + i*21, w = Math.max(1, Math.abs(d.yoy_usd)*sc), pos = d.yoy_usd >= 0;
    txt(svg, lw + 44, y + 12, d.brand.length > (narrow?20:32) ? d.brand.slice(0, narrow?19:31) + '…' : d.brand, {'text-anchor':'end'});
    var rc = el('rect', {x: pos ? mid : mid - w, y:y, width:w, height:16, rx:2, fill: pos ? A : BAD}, svg);
    rc.addEventListener('mousemove', function(ev){ t.show(ev, [d.brand, '2025: ' + fmt(d.t2025,'usd'), '2026: ' + fmt(d.t2026,'usd'), fmt(d.yoy_usd,'sk') + ' (' + fmt(d.yoy_pct,'sp') + ')']); });
    rc.addEventListener('mouseleave', t.hide);
    txt(svg, pos ? mid + w + 4 : mid - w - 4, y + 12, fmt(d.yoy_usd,'sk'), {'text-anchor': pos ? 'start' : 'end'}); }); }

function preChart(){ var b = box('prechart'), W = b.clientWidth, H = 280, l = 56, r = 10, top = 10, bot = H - 30, R = D.pre_daily, t = tipFor(b);
  var svg = el('svg', {width:W, height:H, role:'img', 'aria-label':'Daily sales from October 1 to the day before kickoff, 2024 to 2026'}, b);
  var mn = Math.min.apply(null, R.map(function(d){ return d.offset; })), mx = -1;
  var max = Math.max.apply(null, R.map(function(d){ return d.sales; })) * 1.05, st = nice(max); max = Math.ceil(max/st)*st;
  yaxis(svg, W, l, r, top, bot, max); var X = function(o){ return l + (W - l - r) * (o - mn)/(mx - mn); };
  for (var o = -50; o <= -5; o += (W < 500 ? 15 : 5)) txt(svg, X(o), bot + 16, o + 'd', {'text-anchor':'middle'});
  [[2024,C24,1.5],[2025,C25,1.5],[2026,A,2.4]].forEach(function(p){ var pts = R.filter(function(d){ return d.year === p[0]; }).sort(function(a, c){ return a.offset - c.offset; });
    el('path', {d: pts.map(function(d, i){ return (i ? 'L' : 'M') + X(d.offset).toFixed(1) + ',' + (bot - (bot-top)*d.sales/max).toFixed(1); }).join(''), fill:'none', stroke:p[1], 'stroke-width':p[2]}, svg); });
  var ov = el('rect', {x:l, y:top, width:W-l-r, height:bot-top, fill:'transparent'}, svg);
  ov.addEventListener('mousemove', function(ev){ var rr = b.getBoundingClientRect(), off = Math.round(mn + (ev.clientX - rr.left - l)/(W - l - r)*(mx - mn));
    var pts = R.filter(function(d){ return d.offset === off; }); if (!pts.length) return t.hide();
    t.show(ev, [(-off) + ' days before kickoff'].concat(pts.sort(function(a, c){ return a.year - c.year; }).map(function(d){ return d.date + ': ' + fmt(d.sales,'usd'); }))); });
  ov.addEventListener('mouseleave', t.hide); }

function heat(){ var b = box('heatmap'), W = b.clientWidth, R = D.client_days, narrow = W < 600, t = tipFor(b);
  var brands = []; R.forEach(function(d){ if (brands.indexOf(d.brand) < 0) brands.push(d.brand); });
  var lw = narrow ? 110 : 200, ch = 24, H = brands.length*ch + 30, cw = (W - lw - 4)/12;
  var svg = el('svg', {width:W, height:H, role:'img', 'aria-label':'Each account daily sales vs its normal event day, T12 2026'}, b);
  for (var n = 1; n <= 12; n++) txt(svg, lw + (n-.5)*cw, 14, n === 9 ? 'D9 BF' : n === 12 ? 'D12 CM' : 'D' + n, {'text-anchor':'middle', 'font-weight': [1,9,12].indexOf(n) >= 0 ? 700 : 400});
  brands.forEach(function(br, i){ txt(svg, lw - 6, 24 + i*ch + 15, br.length > (narrow?15:28) ? br.slice(0, narrow?14:27) + '…' : br, {'text-anchor':'end'}); });
  R.forEach(function(d){ var i = brands.indexOf(d.brand), x = lw + (d.n-1)*cw, y = 24 + i*ch;
    var op = d.x >= 1 ? Math.min(1, .08 + (d.x - 1)/2.2) : Math.min(.9, .08 + (1 - d.x)*1.4);
    var rc = el('rect', {x:x+1, y:y+1, width:cw-2, height:ch-2, rx:2, fill: d.x >= 1 ? A : BAD, opacity:op}, svg);
    rc.addEventListener('mousemove', function(ev){ t.show(ev, [d.brand, d.day, fmt(d.x,'x') + ' a normal event day']); });
    rc.addEventListener('mouseleave', t.hide);
    if (cw >= 30 && (d.x >= 1.5 || d.x < .75)) { var tt = txt(svg, x + cw/2, y + 16, d.x.toFixed(1), {'text-anchor':'middle'}); tt.style.fill = '#1a1d24'; tt.style.pointerEvents = 'none'; } }); }

function adChart(){ var b = box('adchart'), W = b.clientWidth, H = 260, l = 56, r = 10, top = 10, bot = H - 28, R = D.ads_daily, t = tipFor(b);
  var svg = el('svg', {width:W, height:H, role:'img', 'aria-label':'Daily ad spend and ad sales, November 2026'}, b);
  var max = Math.max.apply(null, R.map(function(d){ return d.adsales; })) * 1.05, st = nice(max); max = Math.ceil(max/st)*st;
  yaxis(svg, W, l, r, top, bot, max); var step = (W - l - r)/R.length, Y = function(v){ return bot - (bot-top)*v/max; };
  R.forEach(function(d, i){ var x = l + i*step; el('rect', {x:x + step*.1, y:Y(d.spend), width:step*.8, height:bot - Y(d.spend), fill:A, opacity: d.phase === 'T12' ? 1 : .55, rx:1}, svg);
    if (i % (W < 500 ? 7 : 3) === 0) txt(svg, x + step/2, bot + 16, 'Nov ' + (+d.date.slice(8)), {'text-anchor':'middle'}); });
  el('path', {d: R.map(function(d, i){ return (i ? 'L' : 'M') + (l + (i+.5)*step).toFixed(1) + ',' + Y(d.adsales).toFixed(1); }).join(''), fill:'none', stroke:C25, 'stroke-width':2}, svg);
  R.forEach(function(d, i){ var o = el('rect', {x:l + i*step, y:top, width:step, height:bot-top, fill:'transparent'}, svg);
    o.addEventListener('mousemove', function(ev){ t.show(ev, ['Nov ' + (+d.date.slice(8)) + ' · ' + d.phase, 'Spend ' + fmt(d.spend,'usd'), 'Ad sales ' + fmt(d.adsales,'usd'), 'ACOS ' + fmt(100*d.spend/d.adsales,'pct')]); });
    o.addEventListener('mouseleave', t.hide); }); }

function all(){ dayChart(); upDown(); preChart(); heat(); adChart(); }
all(); var to; window.addEventListener('resize', function(){ clearTimeout(to); to = setTimeout(all, 150); });
})();
"""


def build(repo, data_dir, year, report_date):
    D = {n: json.load(open(os.path.join(data_dir, n + ".json")))["rows"] for n in NAMES}
    ay = {r["year"]: r for r in D["agency_years"]}; y, p = ay[year], ay[year - 1]
    ps = {r["year"]: r for r in D["pre_summary"]}; td = {r["n"]: r for r in D["t12_days"]}
    core = {r["brand"]: r for r in D["clients_core"]}; extra = {r["brand"]: r for r in D["clients_extra"]}
    cd = {(r["brand"], r["n"]): r["x"] for r in D["client_days"]}; ads = D["ads_summary"][0]

    def f(v, k):
        if v is None: return "&mdash;"
        if k == "txt" or isinstance(v, str): return esc(v)
        a = abs(v)
        if k == "usd": return f"${v:,.0f}"
        if k == "k": return f"${v/1e6:.2f}M" if a >= 1e6 else f"${v/1e3:.0f}K" if a >= 1e3 else f"${v:.0f}"
        if k == "sk": return ("+" if v > 0 else "&minus;" if v < 0 else "") + f(a, "k")
        if k == "pct": return f"{v:.1f}%"
        if k == "sp": return ("+" if v > 0 else "&minus;" if v < 0 else "") + f"{a:.1f}%"
        if k == "sp0": return ("+" if v > 0 else "&minus;" if v < 0 else "") + f"{a:.0f}%"
        if k == "x": return f"{v:.2f}&times;"
        return esc(v)

    def tone(v, s):
        return f'<span class="{"good" if (v or 0) > 0 else "bad" if (v or 0) < 0 else ""}">{s}</span>'

    def tile(k, v, chg, chg_v, hero=False, plain=False):
        c = chg if plain else tone(chg_v, chg)
        return f'<div class="tile{" hero" if hero else ""}"><div class="k">{k}</div><div class="big">{v}</div><div class="chg">{c}</div></div>'

    def table(rows, cols, big=False):
        head = "".join(f"<th>{c[1]}</th>" for c in cols)
        body = "".join("<tr>" + "".join(
            f"<td>{tone(r.get(c[0]), f(r.get(c[0]), c[2])) if len(c) > 3 else f(r.get(c[0]), c[2])}</td>" for c in cols) + "</tr>" for r in rows)
        return f'<div class="tw"><table class="tb{" big" if big else ""}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'

    n_core, n_all = len(D["clients_core"]), len(D["clients_core"]) + len(D["clients_extra"])
    yr, py, ppy = year, year - 1, year - 2
    tiles = "".join([
        tile(f"T12 sales, {n_core} core accounts", f(y["t12"], "k"), f(y["yoy_pct"], "sp") + f" vs {py}", y["yoy_pct"], True),
        tile("Black Friday", f(y["bf"], "k"), f(y["bf_yoy"], "sp") + f" vs BF {py}", y["bf_yoy"]),
        tile("Cyber Monday", f(y["cm"], "k"), f(y["cm_yoy"], "sp") + f" vs CM {py}", y["cm_yoy"]),
        tile("Kickoff day (D1)", f(y["d1"], "k"), f(y["d1_yoy"], "sp") + f" vs {py}", y["d1_yoy"]),
        tile(f"All {n_all} accounts, T12 total", f(y["all_us"], "k"), f(y["all_us_yoy"], "sp") + f" vs {py}", y["all_us_yoy"]),
        tile("T12 ad spend, accounts advertising both years", f(ads["spend26"], "k"),
             f(ads["spend_yoy_pct"], "sp") + f" vs {py} &middot; ACOS " + f(ads["acos26"], "pct"), 0, plain=True)])

    insights = f"""<ul class="ins">
<li><b>November was quieter before the event than last year.</b> Pre-event November averaged {f(ps[yr]['pct_vs_oct'],'sp')} over October daily sales, against {f(ps[py]['pct_vs_oct'],'sp')} in {py} and {f(ps[ppy]['pct_vs_oct'],'sp')} in {ppy}. October {yr} ran {f(ps[yr]['oct_yoy'],'sp')} YoY, but pre-event November only {f(ps[yr]['pre_yoy'],'sp')}: momentum stalled and shoppers waited for the event. {yr} looks like {ppy}; {py}'s strong early November was the exception.</li>
<li><b>Expected spikes landed, kickoff lift keeps shrinking.</b> Black Friday was {f(y['bf_x'],'x')} and Cyber Monday {f(y['cm_x'],'x')} a normal mid-event day, in line with {py}. Kickoff day was {f(ps[yr]['kick_vs_last7'],'sp')} over the last pre-event week, down from {f(ps[py]['kick_vs_last7'],'sp')} in {py} and {f(ps[ppy]['kick_vs_last7'],'sp')} in {ppy}. Early deals are pulling demand forward, so day 1 matters less every year.</li>
<li><b>Unexpected: the strongest growth came on non-tentpole days.</b> The Sunday before Cyber Monday grew {tone(td[11]['yoy_pct'], f(td[11]['yoy_pct'],'sp'))} YoY, the biggest gain of the event, and mid-week days 6&ndash;7 grew {tone(td[6]['yoy_pct'], f(td[6]['yoy_pct'],'sp'))} and {tone(td[7]['yoy_pct'], f(td[7]['yoy_pct'],'sp'))}. The Saturday after Black Friday was the weakest at {tone(td[10]['yoy_pct'], f(td[10]['yoy_pct'],'sp'))}. Thanksgiving dipped as it does every year.</li>
<li><b>The two largest accounts were down; growth came from mid-sized ones.</b> The top three accounts are {f(y['top3_share'],'pct')} of core T12 sales. Ultimate Footwear ({tone(core['Ultimate Footwear']['yoy_pct'], f(core['Ultimate Footwear']['yoy_pct'],'sp'))}) and Cosmo ({tone(core['Cosmo Technologies']['yoy_pct'], f(core['Cosmo Technologies']['yoy_pct'],'sp'))}) both slipped, offset by Displate, Spring Mount, Kensington, Boroux, BingO1525 and Southern Dental. {y['up']} core accounts were up and {y['down']} down.</li>
<li><b>Similar ad spend, steady efficiency, more sales.</b> For accounts that advertised in both T12s, spend was {f(ads['spend_yoy_pct'],'sp')} and ACOS held at {f(ads['acos26'],'pct')} ({py}: {f(ads['acos25'],'pct')}), while core sales grew. Where spend scaled, sales followed: Kensington {f(core['Kensington Valley Trading']['spend_yoy_pct'],'sp')} spend, Spring Mount {f(core['Spring Mount Supply']['spend_yoy_pct'],'sp')}, Southern Dental {f(core['Southern Dental']['spend_yoy_pct'],'sp')}. Where it was cut, sales fell: VersaGroup {f(core['VersaGroup']['spend_yoy_pct'],'sp')} spend, Cosmo {f(core['Cosmo Technologies']['spend_yoy_pct'],'sp')}.</li>
<li><b>Account-level surprises worth a look.</b> Leading Choice spiked on day 3 at {f(cd[('Leading Choice Products',3)],'x')} its normal day, then had a flat Black Friday. Southern Dental peaked at kickoff ({f(cd[('Southern Dental',2)],'x')} on day 2) with no Black Friday lift ({f(cd[('Southern Dental',9)],'x')}). Cosmo is the most event-dependent account: Cyber Monday ran {f(cd[('Cosmo Technologies',12)],'x')} a normal day. Boroux dipped to {f(cd[('Boroux',3)],'x')} on day 3 and Shine Water to {f(cd[('Shine Water',7)],'x')} on day 7, worth checking against stock and Buy Box on those dates.</li>
</ul>"""

    recs = """<ol class="recs">
<li><b>Weight budget to the back half.</b> Sunday and Cyber Monday grew fastest this year; we'll hold budget for the final four days instead of front-loading kickoff.</li>
<li><b>Start earlier and steadier in November.</b> Early-November demand was flat, so we'll run a lighter, longer build from Prime Big Deal Days through the event instead of one big kickoff push.</li>
<li><b>Scale spend where it pays.</b> Accounts that increased spend at efficient ACOS grew sales; we'll plan event budgets account by account on the same basis.</li>
<li><b>Protect stock and Buy Box on event days.</b> The unexpected dips line up with single days; we'll check inventory and Buy Box daily during the event window.</li>
</ol>"""

    lg = lambda items: '<div class="legend">' + "".join(f'<span><i class="sw" style="background:{c}"></i>{t}</span>' for t, c in items) + "</div>"
    years_lg = lg([(str(ppy), "#d4d1c8"), (str(py), "#8a8a8a"), (str(yr), B.ACCENT)])

    days_tbl = table(D["t12_days"], [("day", "Event day", "txt"), (f"date{yr}", f"{yr} date", "txt"), (f"s{ppy}", str(ppy), "usd"), (f"s{py}", str(py), "usd"),
                                     (f"s{yr}", str(yr), "usd"), ("yoy_usd", "YoY $", "sk", 1), ("yoy_pct", "YoY %", "sp", 1), (f"x{yr}", "&times; mid-event day", "x")])
    core_tbl = table(D["clients_core"], [("brand", "Account", "txt"), (f"t{ppy}", f"T12 {ppy}", "usd"), (f"t{py}", f"T12 {py}", "usd"), (f"t{yr}", f"T12 {yr}", "usd"),
                                         ("yoy_usd", "YoY $", "sk", 1), ("yoy_pct", "YoY %", "sp", 1), ("bf_yoy_pct", "BF YoY", "sp0", 1), ("cm_yoy_pct", "CM YoY", "sp0", 1),
                                         ("peak_day", f"Peak day {yr}", "txt"), ("spend25", f"Ad spend {py}", "usd"), ("spend26", f"Ad spend {yr}", "usd"),
                                         ("acos26", f"ACOS {yr}", "pct"), ("tacos26", f"TACoS {yr}", "pct")])
    extra_tbl = table(D["clients_extra"], [("brand", "Account", "txt"), ("type", "Type", "txt"), (f"t{py}", f"T12 {py}", "usd"), (f"t{yr}", f"T12 {yr}", "usd"),
                                           ("yoy_usd", "YoY $", "sk", 1), ("yoy_pct", "YoY %", "sp", 1), ("bf_yoy_pct", "BF YoY", "sp0", 1), ("cm_yoy_pct", "CM YoY", "sp0", 1),
                                           ("spend26", f"Ad spend {yr}", "usd"), ("note", "Note", "txt")])
    pre_tbl = table(D["pre_summary"], [("year", "Year", "txt"), ("oct_avg", "Oct avg / day", "usd"), ("pre_avg", "Pre-event Nov avg / day", "usd"), ("pct_vs_oct", "Nov vs Oct", "sp"),
                                       ("oct_yoy", "Oct YoY", "sp", 1), ("pre_yoy", "Pre-event Nov YoY", "sp", 1), ("last7_pre", "Last week before kickoff / day", "usd"),
                                       ("kick_vs_last7", "Kickoff vs that week", "sp")])
    intl_tbl = table(D["intl"], [("brand", "Account", "txt"), ("country", "Marketplace", "txt"), (f"t{py}", f"T12 {py}", "usd"), (f"t{yr}", f"T12 {yr}", "usd"), ("yoy_pct", "YoY %", "sp", 1)])
    season_tbl = table(D["agency_years"], [("year", "Season", "txt"), ("t12", "T12 total", "usd"), ("yoy_pct", "vs prior year", "sp", 1), ("d1", "Kickoff day", "usd"),
                                           ("bf", "Black Friday", "usd"), ("cm", "Cyber Monday", "usd"), ("mid_avg", "Normal event day", "usd"), ("cm_x", "Cyber Monday vs normal day", "x")], big=True)

    rd = date.fromisoformat(report_date)
    data = json.dumps({k: D[k] for k in ("t12_days", "clients_all", "pre_daily", "client_days", "ads_daily")}, separators=(",", ":")).replace("</", "<\\/")
    win = f"{date.fromisoformat(y['window'][:10]).strftime('%b %-d')}&ndash;{date.fromisoformat(y['window'][-10:]).strftime('%b %-d, %Y')}"
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>XP Strategy Analysis - T12 Overview</title>
<style>{P.HUB_CSS}{H.HEADER_CSS}{CSS}</style></head><body>
{H.hero_html("T12 Overview", P.logo_b64(), "US", rd.strftime("%b %-d, %Y"), "T12 " + str(yr) + ": " + win.replace("&ndash;", "-"))}
<main>
<div class="tabs-top"><a href="./">Account Hubs</a><a href="performance.html">Performance Overview</a><a href="changes.html">Weekly Changes</a><a class="on" href="t12.html">T12 Overview</a></div>
<p class="eyebrow">Amazon US &middot; Black Friday Week &amp; Cyber Monday</p>
<h1 class="t">The {yr} holiday event: what happened across our portfolio</h1>
<p class="lede">Core accounts sold <b>{f(y['t12'],'k')}</b> over the 12 days, <b>{tone(y['yoy_pct'], f(y['yoy_pct'],'sp'))}</b> vs T12 {py}. Growth was carried by the back half: Cyber Monday (<b>{f(y['cm'],'k')}</b>) beat Black Friday (<b>{f(y['bf'],'k')}</b>) again, while kickoff day was the only event day down year over year.</p>
<p class="sub">Amazon's 12-day event ("T12") runs from the Thursday a week before Thanksgiving through Cyber Monday: {", ".join(f"{date.fromisoformat(ay[k]['window'][:10]).strftime('%b %-d')}&ndash;{date.fromisoformat(ay[k]['window'][-10:]).strftime('%b %-d')} in {k}" for k in (yr, py, ppy))}. Figures are Amazon US ordered product sales for the {n_core} accounts tracked day by day, compared event day to event day.</p>
<div class="tiles">{tiles}</div>

<h2><span class="num">1</span>What changed, and why</h2>{insights}
<h2><span class="num">2</span>What we'll do for the next event</h2>{recs}

<h2><span class="num">3</span>Day by day: the whole T12, three years</h2>
<p class="sub">Each bar is one event day's sales across the core accounts. Shaded columns are the expected spikes: kickoff (D1), Black Friday (D9) and Cyber Monday (D12). Point at a bar for the date and value.</p>
{years_lg}<div class="card"><div class="chart" id="daychart" style="min-height:320px"></div></div>
{days_tbl}

<h2><span class="num">4</span>Who was up, who was down</h2>
<p class="sub">T12 {yr} vs T12 {py}, Amazon US, all {n_all} accounts. Point at a bar for both years.</p>
<div class="card"><div class="chart" id="updown" style="min-height:400px"></div></div>
<h3>Core accounts: sales, key days and advertising</h3>{core_tbl}
<h3>Additional accounts: totals and key days</h3>{extra_tbl}

<h2><span class="num">5</span>How quiet was November before the event?</h2>
<p class="sub">Daily sales across the core accounts from October 1 to the day before kickoff, lined up by days before kickoff. The early-October spikes are Prime Big Deal Days each year.</p>
{years_lg}<div class="card"><div class="chart" id="prechart" style="min-height:280px"></div></div>
{pre_tbl}

<h2><span class="num">6</span>Expected vs unexpected, account by account ({yr})</h2>
<p class="sub">Each cell is that day's sales divided by the account's normal mid-event day (median of days 2&ndash;7). Above 1.5&times; is a spike, below 0.75&times; a dip. Black Friday (D9) and Cyber Monday (D12) should be dark; dark cells elsewhere, or light cells on those two days, are the surprises.</p>
<div class="card"><div class="chart" id="heatmap" style="min-height:420px"></div></div>

<h2><span class="num">7</span>Advertising through November {yr}</h2>
<p class="sub">Daily spend (bars) and attributed ad sales (line), Sponsored Products, Brands and Display, core accounts. T12 spend averaged {f(ads['t12_day_spend26'],'k')}/day vs {f(ads['pre_day_spend26'],'k')}/day before the event ({f(ads['spend_lift_pct'],'sp')}). Ad sales use 14-day attribution, so the last days of the event will still rise.</p>
{lg([("Ad spend", B.ACCENT), ("Ad sales", "#8a8a8a")])}<div class="card"><div class="chart" id="adchart" style="min-height:260px"></div></div>

<h2><span class="num">8</span>Outside the US</h2>
<p class="sub">T12 sales in other Amazon marketplaces, converted to USD.</p>{intl_tbl}

<h2><span class="num">9</span>The season in numbers</h2>{season_tbl}

<details class="notes"><summary>About this report</summary>
<p><b>Sales</b> are Amazon ordered product sales in the US marketplace, in USD, before tax, from Seller Central and Vendor Central. The {n_core} core accounts have daily data for all three years; the {n_all - n_core} additional accounts are included as event totals and key days. The last two event days use Amazon's same-day sales feed, which excludes cancelled orders.</p>
<p><b>Advertising</b> covers Sponsored Products, Sponsored Brands and Sponsored Display. ACOS = ad spend &divide; ad-attributed sales; TACoS = ad spend &divide; total sales. Ad sales count purchases within 14 days of a click, so the final event days will still rise slightly. {ppy} ad spend is not available.</p>
<p><b>Normal event day</b> is the median of event days 2&ndash;7. Badass Moto's data starts Nov 20, {ppy}, so it is not in the {ppy} October and pre-event averages. Accounts: the active accounts in tools/account_team.json.</p>
</details>
</main>
{H.footer_html(B.DISCLAIMER, f"T12 {yr} vs {py} vs {ppy}", "T12 Overview", rd.strftime("%b %-d, %Y"))}
<script>window.T12 = {data};</script>
<script>{JS}</script>
</body></html>"""
    out = os.path.join(repo, "hub", "t12.html")
    open(out, "w", encoding="utf-8").write(html)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="."); ap.add_argument("--data", required=True)
    ap.add_argument("--year", type=int, required=True); ap.add_argument("--report-date", default=date.today().isoformat())
    a = ap.parse_args()
    print(build(a.repo, a.data, a.year, a.report_date))
