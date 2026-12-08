#!/usr/bin/env python3
"""Rebuild the "Monthly Detail — 24-Month Overview" table of a published Monthly Account Review page.

Only that card changes (table + its source line); charts, KPI cards and every other section stay as published.

    python3 tools/backfill_monthly_detail.py --page accounts/<slug>/<month>.html --data ads_monthly.json \
        --source "Amazon Marketing Cloud (Dec 2024–Feb 2026) and Amazon Ads campaign reports (Mar 2026 onward)" [--dry-run]

ads_monthly.json: {"YYYY-MM": {"impr": int, "clicks": int, "spend": float, "sales": float, "orders": int or null, "cvr": optional fraction when orders are unknown}, ...}
covering every month that should show ad data (months left out keep "—"). Total sales, LY, units and unit
session % are read from the page itself (Seller Central / MerchantSpring, as published).

New columns: Month, [Total Sales, Total Sales LY, YoY, Units, Unit Sess %], Impressions, Clicks, CTR, CPC,
Ad Spend, PPC Sales, [Organic Sales, Ad Sales %], ACoS, [TACoS], Ad CVR. Bracketed columns only when the page
has total sales. Organic Sales = Total Sales - PPC Sales. CVR = ad orders / ad clicks (same as the builder).
"""
import argparse, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import build_account_review as R  # noqa: E402

H3 = "<h3>Monthly Detail — 24-Month Overview</h3>"


def num(s):
    s = re.sub(r"<[^>]+>", "", s).strip()
    if s in ("—", "", "n/a"):
        return None
    neg = s.startswith("-")
    s = re.sub(r"[^0-9.]", "", s)
    if not s:
        return None
    v = float(s)
    return -v if neg else v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--source", required=True, help="ad data sources for the caption")
    ap.add_argument("--currency", default=None, help="symbol, e.g. $ or £ (default: read from the page)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    h = open(a.page, encoding="utf-8").read()
    ads = json.load(open(a.data))
    i = h.index(H3)
    t0 = h.index("<table", i); t1 = h.index("</table>", t0) + len("</table>")
    tbl = h[t0:t1]
    head = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S)]
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", tbl.split("<tbody>")[1], re.S):
        c = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        rows.append(dict(zip(head, c)))
    has_sc = "Total Sales" in head
    cur = a.currency
    if not cur:
        m = re.search(r">([^<\d\s—-]{1,3})[\d,]+(?:\.\d+)?<", tbl)
        cur = m.group(1) if m else "$"
    R.SYM = cur
    div = lambda x, y: (x / y) if (x is not None and y) else None
    out = []
    for r in rows:
        mon = re.sub(r"<[^>]+>", "", r["Month"]).strip()
        ts = num(r.get("Total Sales", "")) if has_sc else None
        ly = num(r.get("Total Sales LY", "")) if has_sc else None
        d = ads.get(mon)
        sp = sl = im = ck = od = None
        if d:
            sp, sl, im, ck, od = d.get("spend"), d.get("sales"), d.get("impr"), d.get("clicks"), d.get("orders")
        if ts is not None and sl is not None and sl > ts:
            ts_ok = None        # ad sales above total sales: the total-sales source misses those orders, so no organic / TACoS split
        else:
            ts_ok = ts
        row = [f'<span style="white-space:nowrap">{mon}</span>']
        if has_sc:
            row += [R.money(ts), R.money(ly), R.delta(div(ts - ly, ly) if (ts is not None and ly) else None, "money", "up"),
                    r.get("Units", "—"), r.get("Unit Sess %", "—")]
        row += [R.num(im), R.num(ck), R.pct(div(ck, im), 2), R.money(div(sp, ck), 2), R.money(sp), R.money(sl)]
        if has_sc:
            row += [R.money(ts_ok - sl if (ts_ok is not None and sl is not None) else None), R.pct(div(sl, ts_ok))]
        row += [R.pct(div(sp, sl))]
        if has_sc:
            row += [R.pct(div(sp, ts_ok))]
        row += [R.pct(d["cvr"] if (d and d.get("cvr") is not None) else div(od, ck), 2)]
        out.append((mon, row))
    cols = [("Month", 0)] + ([("Total Sales", 1), ("Total Sales LY", 1), ("YoY", 1), ("Units", 1), ("Unit Sess %", 1)] if has_sc else []) + \
           [("Impressions", 1), ("Clicks", 1), ("CTR", 1), ("CPC", 1), ("Ad Spend", 1), ("PPC Sales", 1)] + \
           ([("Organic Sales", 1), ("Ad Sales %", 1)] if has_sc else []) + [("ACoS", 1)] + ([("TACoS", 1)] if has_sc else []) + [("Ad CVR", 1)]
    breaks = {k for k in range(1, len(out)) if out[k][0][:4] != out[k - 1][0][:4]}
    new = R.table(cols, [r for _, r in out], breaks=breaks)
    new = new[new.index("<table"):new.index("</table>") + len("</table>")]
    h2 = h[:t0] + new + h[t1:]
    # source line of this card only
    j = h2.index(H3)
    s0 = h2.index('<p class="src">', j); s1 = h2.index("</p>", s0)
    first = ("Seller Central Business Reports; " if has_sc else "")
    h2 = h2[:s0] + f'<p class="src">Source: {first}{R.esc(a.source)}' + h2[s1:]
    filled = sorted(m for m, _ in out if m in ads)
    print(f"{a.page}: {len(out)} rows, ad data on {len(filled)} months ({filled[0] if filled else '-'} to {filled[-1] if filled else '-'}), total sales {'yes' if has_sc else 'no'}, currency {cur}")
    if not a.dry_run:
        open(a.page, "w", encoding="utf-8").write(h2)


if __name__ == "__main__":
    main()
