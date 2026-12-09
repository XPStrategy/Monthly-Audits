#!/usr/bin/env python3
"""Redraw the 24-month KPI card bars (Overview) and the two 24-month Trends charts of a published Monthly Account
Review from its "Monthly Detail — 24-Month Overview" table, so the ad metrics show every month the table has
(including months backfilled from Amazon Marketing Cloud), not only the months in the ads report history.

    python3 tools/backfill_overview_trends.py --repo . [--pdf] [--dry-run] accounts/<slug>/<yyyy-mm>[-mkt].html ...
    python3 tools/backfill_overview_trends.py --repo . --all [--pdf]

The table is read from the page itself or, when the page was trimmed (Monthly Detail moved to the data sheet),
from the version before trimming (--table-rev, default 168ba80~1). Only the KPI card bars and the two monthly
Trends charts change; values already on the page are kept, table values fill the gaps. Month labels read
"Dec 2024" instead of "24/12". Idempotent.
"""
import argparse, glob, html as H, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build_account_review as R  # noqa: E402

MD = "Monthly Detail"
PAGE_RX = re.compile(r"accounts/[^/]+/\d{4}-\d{2}(-[a-z]{2})?\.html$")
CARD_KEY = {"Total Sales": "total_sales", "Ad Sales": "ad_sales", "Ad Spend": "spend", "TACoS": "tacos", "ACoS": "acos",
            "CPC": "cpc", "CTR": "ctr", "Ad CVR": "cvr", "ROAS": "roas"}
CARD_FMT = {"total_sales": "money", "ad_sales": "money", "spend": "money", "tacos": "pct", "acos": "pct", "cpc": "money2",
            "ctr": "pct2", "cvr": "pct2", "roas": "x"}
CARD_COL = {"total_sales": R.PAL[2], "ad_sales": R.PAL[2], "spend": R.PAL[0], "tacos": R.PAL[1], "acos": R.PAL[1],
            "cpc": R.PAL[3], "ctr": R.PAL[3], "cvr": R.PAL[3], "roas": R.PAL[3]}
MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def val(s):
    s = re.sub(r"<[^>]+>", "", s).strip()
    if s in ("", "—", "n/a", "-"):
        return None
    pctv = s.endswith("%")
    neg = s.startswith("-")
    s2 = re.sub(r"[^0-9.]", "", s)
    if not s2:
        return None
    v = float(s2) * (-1 if neg else 1)
    return v / 100 if pctv else v


def table_months(page_html):
    i = page_html.find("<h3>" + MD)
    if i < 0:
        return None
    t0 = page_html.find("<table", i); t1 = page_html.find("</table>", t0)
    tbl = page_html[t0:t1]
    head = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S)]
    out = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl.split("<tbody>")[1], re.S):
        c = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        r = dict(zip(head, c))
        m = re.sub(r"<[^>]+>", "", r.get("Month", "")).strip()
        if not re.fullmatch(r"\d{4}-\d{2}", m):
            continue
        g = lambda *ks: next((val(r[k]) for k in ks if k in r), None)
        x = {"total_sales": g("Total Sales"), "total_sales_ly": g("Total Sales LY"), "spend": g("Ad Spend"),
             "ad_sales": g("PPC Sales", "Ad Sales"), "acos": g("ACoS"), "tacos": g("TACoS"), "cpc": g("CPC"),
             "ctr": g("CTR"), "cvr": g("Ad CVR", "CVR"), "impr": g("Impressions"), "clicks": g("Clicks")}
        if x["spend"] and x["ad_sales"]:
            x["roas"] = x["ad_sales"] / x["spend"]
        if x["tacos"] is None and x["spend"] is not None and x["total_sales"]:
            x["tacos"] = x["spend"] / x["total_sales"]
        out[m] = x
    src = re.search(r'<p class="src">(.*?)</p>', page_html[t1:t1 + 600], re.S)
    out["_src"] = re.sub(r"<[^>]+>", "", src.group(1)).strip() if src else ""
    return out


def title_month(t):
    m = re.match(r"([A-Z][a-z]{2}) (\d{4}):", t)
    return f"{m.group(2)}-{MON[m.group(1)]:02d}" if m else None


def card_values(card):
    """{yyyy-mm: (value, ly)} from the bar titles of one KPI card."""
    out = {}
    for t in re.findall(r"<title>(.*?)</title>", card):
        t = H.unescape(t); m = title_month(t)
        if not m:
            continue
        rest = t.split(":", 1)[1]
        ly = re.search(r"\(LY ([^)]*)\)", rest)
        out[m] = (val(rest.split("(LY")[0]), val(ly.group(1)) if ly else None)
    return out


def month_list(cards, table):
    for c in cards:
        if "Total Sales" in c[:200]:
            ms = sorted(card_values(c))
            if len(ms) >= 12:
                return ms
    return sorted(k for k in table if not k.startswith("_"))[-24:]


def patch(page_html, table):
    a = page_html.find('<div class="kpi-cards">')
    if a < 0:
        return page_html, 0
    b = page_html.find("<!--chart-end-->", a)
    block = page_html[a:b]
    parts = block.split('<div class="kc">')
    head, cards = parts[0], parts[1:]
    months = month_list(cards, table)
    tips = [R._month_label(m) for m in months]
    filled = 0
    new_cards = []
    for c in cards:
        lab = H.unescape(re.search(r'kc-label">(.*?)<', c).group(1))
        key = CARD_KEY.get(lab)
        s0, s1 = c.find("<svg"), c.find("</svg>")
        if not key or s0 < 0:
            new_cards.append(c); continue
        have = card_values(c)
        vals, ly = [], []
        for m in months:
            v = have.get(m, (None, None))[0]
            if v is None and table.get(m, {}).get(key) is not None:
                v = table[m][key]; filled += 1
            vals.append(v)
            ly.append(have.get(m, (None, None))[1] if key == "total_sales" else None)
        if key == "total_sales" and not any(ly):
            ly = [table.get(m, {}).get("total_sales_ly") for m in months]
        svg = R.mini_bars(vals, tips, CARD_COL[key], ly if key == "total_sales" and any(v is not None for v in ly) else None,
                          fmt=lambda v, _f=CARD_FMT[key]: R.fmtv(v, _f), tips=tips)
        new_cards.append(c[:s0] + svg + c[s1 + 6:])
    out = page_html[:a] + head + "".join('<div class="kc">' + c for c in new_cards) + page_html[b:]

    # Trends: the two 24-month combo charts
    def series(key, m):
        x = table.get(m, {})
        return x.get(key)
    for h3, build in (
        ("Last 24 Months: Total Sales vs Last Year, with TACoS",
         lambda ms, tl, cur: R.combo_chart(tl, [("Total Sales (this year)", [cur(m, "total_sales") for m in ms], R.C_TY),
                                                ("Total Sales (last year)", [cur(m, "total_sales_ly") for m in ms], R.C_LY)],
                                           [("TACoS", [cur(m, "tacos") for m in ms], R.C_LINE, None)], label_every=3, tip_labels=tl)),
        ("Last 24 Months: Ad Spend, Ad Sales, ACoS",
         lambda ms, tl, cur: R.combo_chart(tl, [("Ad Spend", [cur(m, "spend") for m in ms], R.C_SPEND),
                                                ("Ad Sales", [cur(m, "ad_sales") for m in ms], R.C_TY)],
                                           [("ACoS", [cur(m, "acos") for m in ms], R.C_LINE, None)], label_every=3, tip_labels=tl))):
        i = out.find("<h3>" + h3)
        if i < 0:
            continue
        w0 = out.find('<div class="chart-wrap">', i) + len('<div class="chart-wrap">')
        w1 = out.find("</div><!--chart-end-->", w0)
        old = out[w0:w1]
        # values already in the chart (tooltips) win; table fills the gaps
        tipm = re.search(r'data-chart="([^"]+)"', old)
        have = {}
        if tipm:
            for t in json.loads(H.unescape(tipm.group(1))).get("tips", []):
                m = title_month(t["m"] + ":")
                if m:
                    have[m] = {r[0]: val(r[1]) for r in t["rows"]}
        names = {"total_sales": "Total Sales (this year)", "total_sales_ly": "Total Sales (last year)", "tacos": "TACoS",
                 "spend": "Ad Spend", "ad_sales": "Ad Sales", "acos": "ACoS"}

        def cur(m, key, have=have):
            v = have.get(m, {}).get(names[key])
            return v if v is not None else series(key, m)
        out = out[:w0] + build(months, tips, cur) + out[w1:]
    # the note under the ad chart said ad metrics start with the ads report history; say where the earlier months come from
    if filled:
        src = table.get("_src", "")
        ad_src = re.sub(r"^Source:\s*", "", src).rstrip(".")
        ad_src = ad_src[ad_src.index("Amazon Marketing Cloud ("):] if "Amazon Marketing Cloud (" in ad_src else ""
        if ad_src:
            out = re.sub(r'Ad metrics shown from \d{4}-\d{2}, the first month of advertising data available; earlier months show &quot;—&quot;\.|'
                         r'Ad metrics shown from \d{4}-\d{2}, the first month of advertising data available; earlier months show "—"\.',
                         R.esc(f"Ad metrics by month: {ad_src}."), out)
    return out, filled


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pages", nargs="*")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--all", action="store_true", help="every monthly review page in the repo")
    ap.add_argument("--table-rev", default="168ba80~1", help="git revision to read Monthly Detail from when the page no longer has it")
    ap.add_argument("--pdf", action="store_true", help="re-render each changed page's PDF and update pdf_state.json")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    pages = a.pages or (sorted(p for p in glob.glob(os.path.join(a.repo, "accounts/*/*.html"))
                               if PAGE_RX.search(p.replace(os.sep, "/"))) if a.all else [])
    changed = []
    for p in pages:
        rel = os.path.relpath(p, a.repo).replace(os.sep, "/")
        s = open(p, encoding="utf-8").read()
        if '<div class="kpi-cards">' not in s:
            continue
        table = table_months(s)
        src = "page"
        if not table:
            old = subprocess.run(["git", "-C", a.repo, "show", f"{a.table_rev}:{rel}"], capture_output=True, text=True).stdout
            table = table_months(old) if old else None
            src = a.table_rev
        if not table:
            print(f"skip {rel}: no Monthly Detail table"); continue
        new, filled = patch(s, table)
        if new == s:
            print(f"same {rel}"); continue
        print(f"{'would update' if a.dry_run else 'updated'} {rel}: {filled} card values filled from Monthly Detail ({src})")
        if not a.dry_run:
            open(p, "w", encoding="utf-8").write(new)
            changed.append(p)
    if a.pdf and changed:
        import hashlib
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import site_enhance as SE
        for p in changed:
            folder, name = os.path.dirname(p), os.path.basename(p)
            out = open(p, encoding="utf-8").read()
            raw = re.sub(re.escape(SE.MARK_A) + r".*?" + re.escape(SE.MARK_B), "", out, flags=re.S)
            sp = os.path.join(folder, "pdf_state.json")
            state = json.load(open(sp)) if os.path.exists(sp) else {}
            SE.render_pdf(p, p[:-5] + ".pdf")
            state[name] = hashlib.sha256(raw.encode()).hexdigest()
            json.dump(state, open(sp, "w"), indent=1)
            print("pdf", os.path.relpath(p, a.repo))
    print(json.dumps({"pages_changed": len(changed)}))


if __name__ == "__main__":
    main()
