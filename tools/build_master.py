#!/usr/bin/env python3
"""Build the master hub (hub/index.html): one page listing every account hub with its links.

Reads accounts/*/links.json, so it always matches what is published. publish_monthly.py calls
build(repo) after every init / review / page publish; it can also be run on its own:
    python3 tools/build_master.py --repo .
"""
import argparse, glob, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish_monthly as P  # noqa: E402

B, H, esc = P.B, P.H, P.esc

CSS = """
.tools { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin: 0 0 18px; }
.tools select, .tools input { font: inherit; font-size: 14px; padding: 8px 10px; border: 1px solid %(border)s;
  border-radius: 6px; background: #fff; color: %(ink)s; min-width: 0; }
.tools input { flex: 1 1 220px; }
.tools select { flex: 0 1 300px; }
.count { font-size: 12.5px; color: %(muted)s; }
table { width: 100%%; border-collapse: collapse; background: #fff; border: 1px solid %(border)s; border-radius: 6px; }
th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid %(border)s; font-size: 13.5px; vertical-align: top; }
th { background: %(dark)s; color: #fff; font-weight: 600; font-size: 12px; letter-spacing: .3px; text-transform: uppercase; }
tr.hit td { background: #fff7e8; }
td a { color: %(dark)s; }
a.hubl { font-weight: 600; text-decoration: none; border-bottom: 2px solid %(accent)s; }
.pill { display:inline-block; font-size: 11.5px; padding: 2px 8px; border-radius: 10px; border: 1px solid %(border)s; color: %(muted)s; white-space: nowrap; }
.pill.on { border-color: %(accent)s; color: %(dark)s; }
.na { color: %(muted)s; }
.wrap { overflow-x: auto; }
.tabs-top { display:flex; gap:6px; margin: 0 0 18px; }
.tabs-top a { font-size: 13px; padding: 7px 14px; border: 1px solid %(border)s; border-radius: 6px; text-decoration: none; color: %(ink)s; background:#fff; }
.tabs-top a.on { background: %(dark)s; color: #fff; border-color: %(dark)s; }
@media (max-width: 720px) {
  table, thead, tbody, tr, td { display: block; width: 100%%; }
  thead { display: none; }
  tr { border-bottom: 1px solid %(border)s; padding: 8px 0; }
  td { border: 0; padding: 4px 12px; }
  td[data-l]::before { content: attr(data-l) ": "; color: %(muted)s; font-size: 12px; }
}
""" % dict(border=B.BORDER, ink=B.INK, dark=B.DARK, muted=B.MUTED, accent=B.ACCENT)

AMC_KEYS = [k for k, s in P.SECTION_OF.items() if s == "amc"]


TEAM_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "account_team.json")
# Reports that are not built for an account for a known reason (section -> reason). Shown as "Not reviewed" with the reason.
FLAG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report_flags.json")


def report_flags():
    d = json.load(open(FLAG_FILE)) if os.path.exists(FLAG_FILE) else {}
    return {k: v for k, v in d.items() if not k.startswith("_")}


def team():
    return json.load(open(TEAM_FILE)) if os.path.exists(TEAM_FILE) else {}


def rows(repo):
    T = team(); FL = report_flags()
    out = []
    for lj in sorted(glob.glob(os.path.join(repo, "accounts", "*", "links.json"))):
        m = json.load(open(lj)); slug = m["slug"]
        pages = m.get("all_pages", m.get("pages", []))
        reviews = [p for p in pages if p.get("kind") != "page"]
        amc = [p for p in pages if p.get("key") in AMC_KEYS]
        url = {i["key"]: i.get("url") for i in m.get("items", [])}
        client = m.get("client") or re.sub(r"-[0-9a-f]{8}$", "", slug)
        keys = {p.get("key"): p for p in pages if p.get("status") != "placeholder"}
        out.append({"brand": m["brand"], "slug": slug, "client": client, "mkt0": m.get("marketplace") or "US",
                    "cat": keys.get("category-review") or keys.get("category-review-atv"), "lst": keys.get("listing-review"),
                    "inv": keys.get("inventory-forecast"), "allkeys": keys, "flags": FL.get(client, {}),
                    "latest": reviews[0] if reviews else None, "n_reviews": len(reviews),
                    "amc_live": sum(1 for p in amc if p.get("status") != "placeholder"), "amc_total": len(amc),
                    "amc_first": next((p["file"] for p in amc), None),
                    "drive": url.get("drive_folder"),
                    **(lambda t: {"am": t.get("am", ""), "ppc": t.get("ppc", []), "status": t.get("status", "active"),
                                  "note": t.get("note", "")})(T.get(m.get("client") or re.sub(r"-[0-9a-f]{8}$", "", slug), {}))})
    return sorted(out, key=lambda r: r["brand"].lower())


STATUS = {"active": "Active", "offboarding": "Offboarding", "inactive": "Inactive"}
MKT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "markets.json")
SECTIONS = [("US-SC", "United States · Seller Central"), ("US-VC", "United States · Vendor Central"), ("CA", "Canada"),
            ("UK", "United Kingdom"), ("EU", "Europe (DE, FR)"), ("AU", "Australia"), ("INACTIVE", "Inactive accounts")]
FLAG = {"US": "US", "CA": "CA", "UK": "UK", "DE": "DE", "FR": "FR", "AU": "AU"}


def perf(repo):
    """Latest full month per Performance Overview row (hub/performance.html), keyed by row id."""
    p = os.path.join(repo, "hub", "performance.html")
    if not os.path.exists(p):
        return {}, None
    m = re.search(r"window\.PERF\s*=\s*(\{.*?\});\s*</script>", open(p).read(), re.S)
    if not m:
        return {}, None
    d = json.loads(m.group(1)); out = {}; month = None
    for r in d["rows"]:
        M = (r.get("s") or {}).get("M") or []
        if M:
            out[r["id"]] = dict(M[-1], cur=r.get("cur", "$")); month = max(month or "", M[-1]["k"])
    return out, month


def market_rows(repo, rs):
    cfg = json.load(open(MKT_FILE)) if os.path.exists(MKT_FILE) else {"accounts": {}}
    P_, month = perf(repo); l30 = cfg.get("_ads_l30", {}); out = []
    for r in rs:
        mk = cfg["accounts"].get(r["client"]) or [{"mkt": r["mkt0"], "ch": "SC", "perf": r["client"], "goal": {}}]
        for i, m in enumerate(mk):
            met = None
            if m.get("perf") and m["perf"] in P_:
                x = P_[m["perf"]]
                met = {"src": "M", "cur": x["cur"], "sp": x.get("sp"), "acos": x.get("acos"), "tacos": x.get("tacos"), "ts": x.get("ts")}
            elif m.get("map_profile") and m["map_profile"] in l30:
                x = l30[m["map_profile"]]
                met = {"src": "L30", "cur": x["cur"], "sp": x["spend"], "acos": (x["spend"] / x["adsales"]) if x["adsales"] else None,
                       "tacos": None, "ts": None}
            if r["status"] == "inactive":
                sec = "INACTIVE"
            elif m["mkt"] == "US":
                sec = "US-VC" if m.get("ch") == "VC" else "US-SC"
            elif m["mkt"] in ("DE", "FR", "ES", "IT", "NL"):
                sec = "EU"
            else:
                sec = m["mkt"]
            out.append(dict(r, mkt=m["mkt"], ch=m.get("ch", "SC"), sec=sec, primary=(i == 0), met=met,
                            goal=m.get("goal") or {}, mnote=m.get("note", ""),
                            sub=m.get("sub", ""), subkey=m.get("subkey", "")))
    if any(r["status"] == "inactive" for r in rs):
        out = [o for o in out if not (o["sec"] == "INACTIVE" and not o["primary"])]
    return out, month, cfg.get("_ads_window", "")


def fmt_money(cur, v):
    if v is None:
        return "—"
    return f"{cur}{v/1000:,.1f}k" if abs(v) >= 1000 else f"{cur}{v:,.0f}"


def pct(v):
    return "—" if v is None else f"{v*100:.1f}%"


def page(rs, today, repo="."):
    base = "../accounts/"
    mrs, month, l30win = market_rows(repo, rs)
    ams = sorted({r["am"] for r in rs if r["am"]}); ppcs = sorted({p for r in rs for p in r["ppc"]})
    opts = "".join(f'<option value="{esc(r["slug"])}">{esc(r["brand"])}</option>' for r in rs if r["status"] != "inactive")
    sel = lambda id_, lab, vals: (f'<select id="{id_}" aria-label="{lab}"><option value="">{lab}: all</option>'
                                  + "".join(f'<option value="{esc(v)}">{lab}: {esc(v)}</option>' for v in vals) + "</select>")
    secs_used = [s for s in SECTIONS if any(m["sec"] == s[0] for m in mrs)]
    mlab = "Nov 2026" if month == "2026-11" else (month or "")
    try:
        from datetime import date as _d
        y, mo = map(int, month.split("-")); mlab = _d(y, mo, 1).strftime("%b %Y")
    except Exception:
        pass
    trs = []
    for sk, sl in secs_used:
        grp = sorted([m for m in mrs if m["sec"] == sk], key=lambda m: m["brand"].lower())
        trs.append(f'<tr class="sec" data-sec="{sk}"><td colspan="8">{esc(sl)} <span class="na">· <span class="sc"></span></span></td></tr>')
        for r in grp:
            h = f'{base}{r["slug"]}/'
            lk = lambda u, t: f'<a href="{esc(u)}" target="_blank" rel="noopener">{t}</a>' if u else '<span class="na">—</span>'
            st = "" if r["status"] == "active" else f' <span class="pill st-{r["status"]}">{STATUS[r["status"]]}</span>'
            ch = f' <span class="pill">Vendor</span>' if r["ch"] == "VC" else ""
            note = f'<div class="na" style="font-size:12px">{esc(r["mnote"] or (r["note"] if r["primary"] else ""))}</div>' if (r["mnote"] or (r["primary"] and r["note"])) else ""
            mt = r["met"]
            if mt:
                perf_html = (f'<div class="kp"><span>Spend</span>{fmt_money(mt["cur"], mt["sp"])}</div>'
                             f'<div class="kp"><span>ACoS</span>{pct(mt["acos"])}</div>'
                             + (f'<div class="kp"><span>TACoS</span>{pct(mt["tacos"])}</div>' if mt["tacos"] is not None else "")
                             + f'<div class="na" style="font-size:11px">{mlab if mt["src"] == "M" else "Last 30 days, ads only"}</div>')
                if r["subkey"]:
                    perf_html += f'<div class="na" style="font-size:11px">All {esc(r["brand"])} accounts combined</div>'
            else:
                perf_html = '<span class="na">No data connected</span>'
            g = r["goal"]; gl = []
            for k, lab in (("acos", "ACoS"), ("tacos", "TACoS")):
                if g.get(k) is not None:
                    act = mt and mt.get(k)
                    ok = None if act is None else act <= g[k]
                    pill = "" if ok is None else (' <span class="pill ok">On target</span>' if ok else ' <span class="pill bad">Over</span>')
                    gl.append(f'<div>{lab} ≤ {g[k]*100:.0f}%{pill}</div>')
            goal_html = "".join(gl) or '<span class="na">Not set</span>'
            if r["subkey"]:
                sp = [p for p in r.get("allkeys", {}).values() if p.get("sub") == r["subkey"]]
                rv = sorted([p for p in sp if p.get("kind") != "page"], key=lambda p: p["key"])
                one = lambda pre: next((p for p in sp if p.get("kind") == "page" and p["key"].startswith(pre)), None)
                am = [p for p in sp if p.get("section") == "amc"]
                cov = lambda p, lab: (f'<a href="{h}{esc(p["file"])}"><span class="pill on">{lab}</span></a>' if p else f'<span class="pill miss">{lab}</span>')
                lat = (f'<a href="{h}{esc(rv[-1]["file"])}">{esc(rv[-1]["label"])}</a>') if rv else '<span class="pill miss">No review</span>'
                amc = (f'<a href="{h}{esc(am[0]["file"])}"><span class="pill on">AMC {len(am)}</span></a>' if am else '<span class="pill miss">AMC</span>')
                rep = (f'<div style="margin-bottom:4px">{lat}</div>{amc} {cov(one("category-review"), "Category")} '
                       f'{cov(one("listing-review"), "Listing")} {cov(one("inventory-forecast"), "Inventory")}')
            elif r["primary"]:
                lat = (f'<a href="{h}{esc(r["latest"]["file"])}">{esc(r["latest"]["label"])}</a>') if r["latest"] else '<span class="pill miss">No review</span>'
                fl = r.get("flags") or {}
                flg = lambda sec, lab: f'<span class="pill flag" title="{esc(fl[sec])}">{lab}: not reviewed</span>'
                cov = lambda p, lab, sec=None: (f'<a href="{h}{esc(p["file"])}"><span class="pill on">{lab}</span></a>' if p
                                                else flg(sec, lab) if sec and fl.get(sec) else f'<span class="pill miss">{lab}</span>')
                amc = (f'<a href="{h}{esc(r["amc_first"])}"><span class="pill on">AMC {r["amc_live"]}/{r["amc_total"]}</span></a>'
                       if r["amc_live"] else flg("amc", "AMC") if fl.get("amc") else '<span class="pill miss">AMC</span>')
                rep = f'<div style="margin-bottom:4px">{lat}</div>{amc} {cov(r["cat"], "Category", "category")} {cov(r["lst"], "Listing", "category")} {cov(r["inv"], "Inventory", "inventory")}'
            else:
                mk_l = r["mkt"].lower() + ("-vc" if r["ch"] == "VC" else "")
                mpg = sorted([k for k in r.get("allkeys", {}) if re.fullmatch(r"\d{4}-\d{2}-" + re.escape(mk_l), k or "")])
                if mpg:
                    pg = r["allkeys"][mpg[-1]]
                    rep = f'<a href="{h}{esc(pg["file"])}">{esc(pg.get("label", mpg[-1]))}</a><div class="na" style="font-size:12px">AMC, Category, Listing on the main market</div>'
                else:
                    rep = '<span class="pill miss">No market review</span>'
            trs.append(f'<tr data-slug="{esc(r["slug"])}" data-sec="{sk}" data-q="{esc((r["brand"] + " " + r["note"] + " " + r["mkt"]).lower())}" data-am="{esc(r["am"])}"'
                       f' data-ppc="|{esc("|".join(r["ppc"]))}|" data-st="{r["status"]}" data-mk="{r["mkt"]}"'
                       + (f' data-sub="{esc(r["sub"])}" data-subkey="{esc(r["subkey"])}"' if r["subkey"] else "")
                       + (f' data-fl="{esc(json.dumps(r["flags"]))}"' if r.get("flags") else "") + ">"
                       f'<td data-l="Account"><a class="hubl" href="{h}">{esc(r["brand"])}</a>{st}{note}</td>'
                       f'<td data-l="Market"><span class="mk">{FLAG.get(r["mkt"], r["mkt"])}</span>{ch}'
                       + (f' <span class="pill">{esc(r["sub"])}</span>' if r["subkey"] else "") + "</td>"
                       f'<td data-l="AM">{esc(r["am"]) or "<span class=na>—</span>"}</td>'
                       f'<td data-l="PPC">{esc(", ".join(r["ppc"])) or "<span class=na>—</span>"}</td>'
                       f'<td data-l="Performance">{perf_html}</td><td data-l="Goal">{goal_html}</td>'
                       f'<td data-l="Reports">{rep}</td>'
                       f'<td data-l="Drive">{lk(r["drive"], "Folder")}</td></tr>')
    mkts = sorted({m["mkt"] for m in mrs})
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>XP Strategy Analysis - Account Hubs</title>
<!-- The hub home is the new layout (hub/app.html), which reads this page for its account list. Add ?classic to stay here. -->
<script>if (window.top === window.self && !/[?&]classic\\b/.test(location.search)) location.replace("app.html" + location.hash);</script>
<style>{P.HUB_CSS}{H.HEADER_CSS}{CSS}
.pill.st-offboarding {{ border-color: {B.ACCENT}; color: {B.DARK}; }}
.pill.st-inactive {{ background: #f1f2f4; }}
.pill.flag {{ border-style: dashed; border-color: #b7791f; color: #8a5a00; background: #fff8e6; cursor: help; }}
.pill.miss {{ border-style: dashed; color: #b23b3b; border-color: #e3b4b4; }}
.pill.ok {{ border-color: #3a8a4f; color: #2d6e3e; }}
.pill.bad {{ border-color: #c0392b; color: #b23b3b; }}
tr.inactive td {{ opacity: .6; }}
tr.sec td {{ background: #f4f5f7; font-weight: 700; font-size: 12.5px; letter-spacing: .3px; text-transform: uppercase; color: {B.DARK}; padding: 8px 12px; }}
.mk {{ display:inline-block; font-weight:700; font-size:12px; padding:2px 7px; border-radius:4px; background:{B.DARK}; color:#fff; }}
.kp {{ display:flex; justify-content:space-between; gap:10px; font-size:13px; min-width:120px; }}
.kp span {{ color: {B.MUTED}; font-size: 12px; }}
.xph-meta > div:last-child {{ display: none; }}
</style></head><body>
{H.hero_html("Account Hubs", P.logo_b64(), "All markets", today, None)}
<main>
<div class="tabs-top"><a class="on" href="./">Account Hubs</a><a href="performance.html">Performance Overview</a><a href="changes.html">Weekly Changes</a><a href="t12.html">T12 Overview</a></div>
<h2>Account Hubs by marketplace</h2>
<div class="tools">
  <select id="pick" aria-label="Open an account hub"><option value="">Open an account hub…</option>{opts}</select>
  {sel("mk", "Market", mkts)}{sel("am", "AM", ams)}{sel("ppc", "PPC", ppcs)}
  <select id="st" aria-label="Status"><option value="current">Current accounts</option><option value="inactive">Inactive</option><option value="">All accounts</option></select>
  <input id="q" type="search" placeholder="Filter accounts" aria-label="Filter accounts">
  <span class="count" id="count"></span>
</div>
<div class="wrap"><table><thead><tr><th>Account</th><th>Market</th><th>AM</th><th>PPC</th><th>Performance</th><th>Goal</th><th>Reports</th><th>Drive</th></tr></thead>
<tbody>{''.join(trs)}</tbody></table></div>
<p class="source" style="font-size:12px;color:{B.MUTED};margin-top:8px">One row per account and marketplace; an account managed in several markets appears in each section. Performance: {esc(mlab)} from the Performance Overview page (one row per account and marketplace, local currency; MerchantSpring, Badass Moto from MAP); markets not on that page show Amazon Ads spend and ACoS for the last 30 days ({esc(l30win)}) from Marketplace Ad Pros. Goals per market live in tools/markets.json (not set = no target agreed yet). Reports: latest monthly review, AMC, Category, Listing and Inventory pages; a dashed red pill means not published. AM and PPC from tools/account_team.json.</p>
</main>
{H.footer_html(B.DISCLAIMER, 'all account hubs', 'Account Hubs', today)}
<script>
(function(){{
  var $ = function(i){{ return document.getElementById(i); }}, rows = [].slice.call(document.querySelectorAll('tbody tr:not(.sec)')),
      secs = [].slice.call(document.querySelectorAll('tbody tr.sec'));
  rows.forEach(function(r){{ if (r.getAttribute('data-st') === 'inactive') r.className = 'inactive'; }});
  $('pick').addEventListener('change', function(){{ if ($('pick').value) location.href = '{base}' + $('pick').value + '/'; }});
  function apply(){{
    var t = $('q').value.trim().toLowerCase(), am = $('am').value, ppc = $('ppc').value, st = $('st').value, mk = $('mk').value, n = 0, seen = {{}}, per = {{}};
    rows.forEach(function(r){{
      var s = r.getAttribute('data-st');
      var ok = (!t || r.getAttribute('data-q').indexOf(t) >= 0) && (!am || r.getAttribute('data-am') === am)
        && (!ppc || r.getAttribute('data-ppc').indexOf('|' + ppc + '|') >= 0) && (!mk || r.getAttribute('data-mk') === mk)
        && (st === '' || (st === 'current' ? s !== 'inactive' : s === st));
      r.style.display = ok ? '' : 'none';
      if (ok) {{ var sc = r.getAttribute('data-sec'); per[sc] = (per[sc] || 0) + 1; if (!seen[r.getAttribute('data-slug')]) {{ seen[r.getAttribute('data-slug')] = 1; n++; }} }}
    }});
    secs.forEach(function(h){{ var c = per[h.getAttribute('data-sec')] || 0; h.style.display = c ? '' : 'none';
      h.querySelector('.sc').textContent = c + ' row' + (c === 1 ? '' : 's'); }});
    $('count').textContent = n + ' account' + (n === 1 ? '' : 's');
    try {{ localStorage.setItem('xp-hub-f', JSON.stringify({{am: am, ppc: ppc, st: st, mk: mk}})); }} catch (e) {{}}
  }}
  try {{ var f = JSON.parse(localStorage.getItem('xp-hub-f') || '{{}}'); ['am','ppc','st','mk'].forEach(function(k){{ if (f[k] !== undefined) $(k).value = f[k]; }}); }} catch (e) {{}}
  ['am','ppc','st','mk'].forEach(function(k){{ $(k).addEventListener('change', apply); }}); $('q').addEventListener('input', apply);
  apply();
}})();
</script>
</body></html>"""


def build(repo):
    from datetime import date
    rs = rows(repo)
    os.makedirs(os.path.join(repo, "hub"), exist_ok=True)
    p = os.path.join(repo, "hub", "index.html")
    open(p, "w").write(page(rs, date.today().isoformat(), repo))
    return p


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--repo", default=".")
    print("[done]", build(ap.parse_args().repo))
