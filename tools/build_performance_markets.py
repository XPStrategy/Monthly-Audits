#!/usr/bin/env python3
"""Add or rebuild the non-US rows of hub/performance.html (one row per account x marketplace, local currency).

Rows are listed in tools/performance_markets.json. US rows and their history are read back from the page and kept.
Use it when a marketplace is added (or to rebuild a market row's history); the weekly run is tools/refresh_performance.py.

MerchantSpring rows (getSalesByPeriod per store, native currency, includeTax false, timezone America/Los_Angeles),
saved in --ms as {"currency", "rows": [{startTime, endTime, sales, priorSales, adSpend, priorAdSpend, adSales, priorAdSales}]}:
    <channelId>_W.json    interval w, the last 25 full weeks (Sun-Sat) through --data-end, prior = previousPeriod
    <channelId>_M.json    interval M, the last 12 full months, custom prior = the same 12 months a year earlier
    <channelId>_MTD.json  month to date as in refresh_performance.py, or, when month to date is a full month,
    <channelId>_D31.json  interval d for the last day of the month before (its sales and ads are taken off that
                          month to get the same-days prior, because MerchantSpring returns the whole prior month's sales)
Marketplace Ad Pros rows (accounts not in MerchantSpring): ads_*.json / sp_*.json in --raw with c = the row currency
(same format as build_performance.py).

Ads show as missing (–) for periods before the store's first ad spend: MerchantSpring ad history starts in late 2025
for most non-US stores, so earlier zeros mean "no data", not "no spend".

    python3 tools/build_performance_markets.py --repo . --ms <folder> --raw <folder> --data-end 2026-11-28
"""
import argparse, calendar, json, os, re, sys
from collections import defaultdict
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_master as M         # noqa: E402
import build_performance as BP   # noqa: E402
import refresh_performance as R  # noqa: E402

MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
F = lambda r, n: float(r.get(n) or 0)


def key_of(g, st):
    if g == "W":
        dd, mm, yy = map(int, st.split("/")); return date(yy, mm, dd).isoformat()
    if "/" in st:
        dd, mm, yy = map(int, st.split("/")); return f"{yy}-{mm:02d}"
    mo, yy = st.split(); return f"{yy}-{MON[mo[:3]]:02d}"


def ms_row(msdir, chans, mtd):
    """Sum the stores of one row -> {"W": {k: {ts, sp, asl}}, "M": {...}, "D": {"cur", "prior"}, "cur": currency}"""
    acc = {"W": defaultdict(lambda: defaultdict(float)), "M": defaultdict(lambda: defaultdict(float))}
    cur = None; D = {"cur": defaultdict(float), "prior": defaultdict(float)}; got_mtd = False
    for ch in chans:
        for g in ("W", "M"):
            f = os.path.join(msdir, f"{ch}_{g}.json")
            if not os.path.exists(f):
                raise SystemExit(f"missing {f}")
            d = json.load(open(f)); cur = cur or d["currency"]
            if d["currency"] != cur:
                raise SystemExit(f"{ch}: currency {d['currency']} differs from {cur} in the same row")
            for r in d["rows"]:
                k = key_of(g, r["startTime"])
                c = acc[g][k]; c["ts"] += F(r, "sales"); c["sp"] += F(r, "adSpend"); c["asl"] += F(r, "adSales")
                if g == "M":                                   # prior = same month a year earlier
                    kp = f"{int(k[:4]) - 1}{k[4:]}"
                    c = acc[g][kp]; c["ts"] += F(r, "priorSales"); c["sp"] += F(r, "priorAdSpend"); c["asl"] += F(r, "priorAdSales")
        # month to date
        fm = os.path.join(msdir, f"{ch}_MTD.json"); fd = os.path.join(msdir, f"{ch}_D31.json")
        if os.path.exists(fm):
            for r in json.load(open(fm))["rows"]:
                for side, pre in (("cur", ""), ("prior", "prior")):
                    nm = lambda n: (pre + n[0].upper() + n[1:]) if pre else n
                    D[side]["ts"] += F(r, nm("sales")); D[side]["sp"] += F(r, nm("adSpend")); D[side]["asl"] += F(r, nm("adSales"))
            got_mtd = True
        elif os.path.exists(fd) and mtd:
            s, e = date.fromisoformat(mtd["start"]), date.fromisoformat(mtd["end"])
            if e.day != calendar.monthrange(e.year, e.month)[1]:
                raise SystemExit(f"{ch}: _D31 only works when month to date is a full month; save {ch}_MTD.json instead")
            ps = date.fromisoformat(mtd["pstart"]).strftime("%Y-%m")
            d31 = json.load(open(fd))["rows"][0]
            # this store's own months (acc holds the row sum, so re-read the store file)
            mrows = {key_of("M", r["startTime"]): r for r in json.load(open(os.path.join(msdir, f"{ch}_M.json")))["rows"]}
            c, p = mrows[s.strftime("%Y-%m")], mrows[ps]
            D["cur"]["ts"] += F(c, "sales"); D["cur"]["sp"] += F(c, "adSpend"); D["cur"]["asl"] += F(c, "adSales")
            D["prior"]["ts"] += F(p, "sales") - F(d31, "sales"); D["prior"]["sp"] += F(p, "adSpend") - F(d31, "adSpend")
            D["prior"]["asl"] += F(p, "adSales") - F(d31, "adSales")
            got_mtd = True
    return {"W": acc["W"], "M": acc["M"], "D": D if got_mtd else None, "cur": cur}


def cell(k, ts, sp, asl):
    ts = round(ts, 2) if ts else None
    return {"k": k, "ts": ts, "sp": sp, "asl": asl, "acos": (sp / asl) if sp is not None and asl else None,
            "tacos": (sp / ts) if sp is not None and ts else None, "pa": False, "pt": False}


def ms_series(a):
    """Page series for one MerchantSpring market row; ads None before the first period with ad spend."""
    def rows(g):
        ks = sorted(a[g]); out = []; started = False
        first_ad = next((k for k in ks if a[g][k]["sp"] > 0), None)
        for k in ks:
            c = a[g][k]
            if not started and c["ts"] == 0 and c["sp"] == 0:
                continue
            started = True
            has_ad = first_ad is not None and k >= first_ad
            out.append(cell(k, c["ts"], round(c["sp"], 2) if has_ad else None, round(c["asl"], 2) if has_ad else None))
        return out[-25:]
    W, Mo = rows("W"), rows("M")
    out = {"W": W, "M": Mo, "Y": BP.annual(Mo)}
    if a.get("D"):
        any_ad = any(x["sp"] is not None for x in Mo)
        d = a["D"]
        out["MTD"] = {s: cell("MTD" if s == "cur" else "MTD-prior", d[s]["ts"],
                              round(d[s]["sp"], 2) if any_ad else None, round(d[s]["asl"], 2) if any_ad else None)
                      for s in ("cur", "prior")}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ms", required=True)
    ap.add_argument("--raw", help="MAP folder for market rows not in MerchantSpring")
    ap.add_argument("--data-end", required=True, help="the page's data-end Saturday, yyyy-mm-dd")
    ap.add_argument("--only", help="comma-separated row ids (default: every row in performance_markets.json)")
    a = ap.parse_args()
    data_end = date.fromisoformat(a.data_end)
    P = R.page_data(a.repo); mtd = P.get("mtd")
    rows = P["rows"]; by_id = {r["id"]: r for r in rows}
    cfg = BP.markets()
    hubs = {re.sub(r"-[0-9a-f]{8}$", "", h["slug"]): h for h in M.rows(a.repo)}
    acc, meta = BP.load(a.raw) if a.raw and os.path.isdir(a.raw) else ({}, {})
    only = set(a.only.split(",")) if a.only else None
    done = []
    for m in cfg["rows"]:
        if only and m["id"] not in only:
            continue
        h = hubs.get(m["client"])
        if not h:
            print(f"skip {m['id']}: no hub account {m['client']}"); continue
        if m.get("ms"):
            chans = [x["channelId"] for x in m["ms"]]
            if not all(os.path.exists(os.path.join(a.ms, f"{c}_{g}.json")) for c in chans for g in ("W", "M")):
                if m["id"] in by_id:
                    print(f"keep {m['id']}: no MerchantSpring files in --ms, page history kept"); done.append(m["id"]); continue
                print(f"skip {m['id']}: no MerchantSpring files in --ms"); continue
            s = ms_series(ms_row(a.ms, [x["channelId"] for x in m["ms"]], mtd)); src = "MerchantSpring"
        elif m.get("map"):
            if m["id"] not in acc:
                if m["id"] in by_id:
                    print(f"keep {m['id']}: no MAP files, page history kept"); done.append(m["id"]); continue
                print(f"skip {m['id']}: no MAP data in --raw"); continue
            s = BP.series(acc[m["id"]], date.fromisoformat(mtd["end"]) if mtd else data_end, mtd)   # month view through the page month
            s["W"], s["M"] = s["W"][-25:], s["M"][-25:]
            s["Y"] = BP.annual(s["M"]); src = "Marketplace Ad Pros"
        else:
            continue
        row = {"id": m["id"], "client": m["client"], "slug": h["slug"], "brand": h["brand"], "src": src,
               "am": h["am"], "ppc": h["ppc"], "status": h["status"], "note": h["note"], "s": s}
        if m["id"] in by_id:
            by_id[m["id"]].update(row)
        else:
            rows.append(row); by_id[m["id"]] = row
        done.append(m["id"])
    for r in rows:                                     # display name: hub brand, the market shows as its own tag
        if r["id"] in {x["id"] for x in cfg["rows"]} and r["client"] in hubs:
            r["brand"] = re.sub(r"\s*\((UK|CA|DE|FR|AU)\)$", "", hubs[r["client"]]["brand"])
    BP.tag_markets(rows)
    p = os.path.join(a.repo, "hub", "performance.html")
    open(p, "w", encoding="utf-8").write(BP.page(rows, data_end, date.today().isoformat(), mtd))
    print(f"[done] {p}: {len(done)} market rows ({', '.join(done)}); {len(rows)} rows in total")


if __name__ == "__main__":
    main()
