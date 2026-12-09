#!/usr/bin/env python3
"""MerchantSpring -> Seller Central files for the XP Monthly Account Review (local run, no Claude tokens).

Writes into the account's run folder the same files the MAP run produced, in the same shapes:
  sc_monthly.json  sc_windows.json  ly_q4.json      from salesByPeriod, daily buckets (sales, units, sessions, orders)
  inventory.json   bk_skus.json     bk_sc.json      from salesByProduct (per SKU: sales, units, FBA quantity, days cover)
  sqp.json         bk_sqp.json                       from Search Query Performance (per ASIN, keyword level)
and, for the account data sheet, sheet/raw/ (sc_daily, catalog, sc_agg) in the build_account_sheet.py shapes.

What MerchantSpring cannot give (left blank, noted on the page and in the sheet):
  sessions per ASIN; inbound, reserved, FBA health and ship-in recommendations; orders per ASIN (bk_sc o);
  SQP is monthly (last full month, prior month for the 8-week harvest list), not weekly.

Usage (standalone check):  python ms_sc.py <run folder> <channelId> "<merchantId>" [--run-date YYYY-MM-DD] [--vendor]
"""
import collections
import datetime as dt
import json
import logging
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE = "https://mm-api.merchantspring.io"
log = logging.getLogger("monthly_review")
TZ = {"US": "America/Los_Angeles", "CA": "America/Los_Angeles", "MX": "America/Los_Angeles", "UK": "Europe/London",
      "DE": "Europe/Berlin", "FR": "Europe/Paris", "AU": "Australia/Sydney"}


class MS:
    def __init__(self, key, pause=1.5, tries=3, wait=20):
        self.h = {"x-api-key": key, "Content-Type": "application/json", "Accept": "application/json"}
        self.pause, self.tries, self.wait, self.calls = pause, tries, wait, 0

    def _send(self, method, path, **kw):
        last = None
        for i in range(1, self.tries + 1):
            time.sleep(self.pause)                      # MerchantSpring times out on parallel or rapid calls
            self.calls += 1
            try:
                r = requests.request(method, BASE + path, headers=self.h, timeout=180, **kw)
                if r.status_code == 200:
                    d = r.json()
                    if isinstance(d, dict) and d.get("status") not in (None, "success"):
                        raise RuntimeError(f"{path}: {json.dumps(d)[:300]}")
                    return d
                last = RuntimeError(f"{path}: HTTP {r.status_code} {r.text[:300]}")
                if r.status_code in (400, 401, 403, 404):
                    break
            except (requests.RequestException, ValueError) as e:
                last = RuntimeError(f"{path}: {e}")
            if i < self.tries:
                time.sleep(self.wait)
        raise last

    def post(self, path, body):
        return self._send("POST", path, json=body)

    def get(self, path, params):
        return self._send("GET", path, params=params)


def ep(d0, d1, tz):
    z = ZoneInfo(tz)
    return (int(dt.datetime.combine(d0, dt.time(0, 0), z).timestamp()),
            int(dt.datetime.combine(d1, dt.time(23, 59, 59), z).timestamp()))


def num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def D(s):
    return dt.date.fromisoformat(s)


# ---------------------------------------------------------------- pulls
def daily_series(ms, st, d0, d1, tz, chunk=90):
    """{iso date: {sales, units, sessions, orders}} from salesByPeriod interval d, in chunks."""
    out, s = {}, d0
    while s <= d1:
        e = min(s + dt.timedelta(days=chunk - 1), d1)
        f, t = ep(s, e, tz); pf, pt = ep(s - dt.timedelta(days=(e - s).days + 1), s - dt.timedelta(days=1), tz)
        body = {"merchantId": st["merchantId"], "channelId": st["channelId"],
                "reportOptions": {"fromDate": f, "toDate": t, "priorFromDate": pf, "priorToDate": pt, "timezone": tz, "interval": "d"}}
        if st.get("vendor"):
            body["marketplaceFilters"] = {"marketplaceType": "amazon", "marketplaceSubtype": "vendor"}
            resp = ms.post("/reports/view/vendorSalesByPeriod", body)
        else:
            body["includeTax"] = False
            resp = ms.post("/reports/view/salesByPeriod", body)
        for r in resp.get("formattedChartData") or []:
            day = dt.datetime.strptime(r["startTime"], "%d/%m/%Y").date()
            sales = r.get("orderedRevenue") if st.get("vendor") else r.get("sales")
            out[day.isoformat()] = {"sales": num(sales), "units": int(num(r.get("unitsSold") or r.get("orderedUnits"))),
                                    "sessions": int(num(r.get("totalSessions"))) if not st.get("vendor") else None,
                                    "orders": int(num(r.get("lineItemCount"))) if not st.get("vendor") else None}
        s = e + dt.timedelta(days=1)
    return out


def products(ms, st, d0, d1, p0, p1, tz, max_pages=60, full=False):
    """salesByProduct for d0..d1 (prior p0..p1), merged per ASIN. full=True pages the whole catalog
    (needed for FBA quantity); otherwise it stops at the first page that ends at zero sales."""
    f, t = ep(d0, d1, tz); pf, pt = ep(p0, p1, tz)
    body = {"channelId": st["channelId"], "merchantId": st["merchantId"], "fromDate": f, "toDate": t,
            "priorFromDate": pf, "priorToDate": pt, "timezone": tz, "includeTax": False,
            "includeNoSales": True, "includeNoInventory": True, "sortKey": "totalSales", "sortOrder": "desc"}
    by, page, size, got = {}, 0, 50, 0
    while True:
        resp = ms.post("/reports/view/salesByProduct", dict(body, pageIndex=page, pageSize=size))
        rows = resp.get("rows") or []; total = int(resp.get("count") or 0)
        for r in rows:
            c, p = r.get("current") or {}, r.get("prior") or {}
            a = c.get("productSku") or c.get("sku")
            if not a:
                continue
            x = by.setdefault(str(a), {"sales": 0.0, "units": 0, "p_sales": 0.0, "p_units": 0, "qty": 0, "days_cover": None,
                                       "skus": [], "title": "", "brand": "", "price": None, "ad_spend": 0.0, "ad_sales": 0.0,
                                       "ad_orders": 0, "clicks": 0, "impressions": 0})
            x["sales"] += num(c.get("totalSales")); x["units"] += int(num(c.get("unitsSold")))
            x["p_sales"] += num(p.get("totalSales")); x["p_units"] += int(num(p.get("unitsSold")))
            x["qty"] += int(num(c.get("quantity")))
            if c.get("daysCover") not in (None, ""):
                x["days_cover"] = max(x["days_cover"] or 0.0, num(c.get("daysCover")))
            if c.get("sku") and c["sku"] not in x["skus"]:
                x["skus"].append(c["sku"])
            x["title"] = x["title"] or (c.get("title") or ""); x["brand"] = x["brand"] or (c.get("brand") or "")
            x["price"] = x["price"] or c.get("price")
            for k, s in (("ad_spend", "adSpend"), ("ad_sales", "adSales")):
                x[k] += num(c.get(s))
            x["ad_orders"] += int(num(c.get("conversions"))); x["clicks"] += int(num(c.get("clicks")))
            x["impressions"] += int(num(c.get("impressions")))
        got += len(rows)
        if not rows or got >= total:
            break
        last = rows[-1].get("current") or {}, rows[-1].get("prior") or {}
        if not full and num(last[0].get("totalSales")) <= 0 and num(last[1].get("totalSales")) <= 0:
            break
        page += 1
        if page >= max_pages:
            log.warning("    salesByProduct %s..%s: stopped at %d pages (%d of %d rows)", d0, d1, page, got, total)
            break
    return by


def sqp_pull(ms, st, month0, month1, prior0, prior1, tz, max_asins=25):
    """Keyword-level SQP for the top ASINs (by purchases), last full month and the month before."""
    f, t = ep(month0, month1, tz); pf, pt = ep(prior0, prior1, tz)
    q = {"channelId": st["channelId"], "merchantId": st["merchantId"], "fromDate": f, "toDate": t,
         "priorFromDate": pf, "priorToDate": pt, "timezone": tz}
    asins = []
    for page in range(3):
        resp = ms.get("/search-query-performance/asins", dict(q, pageIndex=page, pageSize=50, sortKey="purchases", sortOrder="desc"))
        rows = resp.get("data") or []
        asins += [r["asin"] for r in rows if (r.get("current") or {}).get("searchQueryVolume") or (r.get("prior") or {}).get("searchQueryVolume")]
        if len(rows) < 50 or len(asins) >= max_asins:
            break
    out = []
    for a in asins[:max_asins]:
        for page in range(4):
            resp = ms.get("/search-query-performance/keywords", dict(q, asin=a, pageIndex=page, pageSize=50,
                                                                     sortKey="totalPurchases", sortOrder="desc"))
            rows = resp.get("data") or []
            for r in rows:
                out.append({"asin": a, "q": (r.get("searchQuery") or "").lower().strip(), "cur": r.get("current") or {}, "pri": r.get("prior") or {}})
            if len(rows) < 50:
                break
    return out, asins[:max_asins]


# ---------------------------------------------------------------- writers
def dump(acct, name, rows, source):
    with open(Path(acct) / name, "w", encoding="utf-8") as f:
        json.dump({"status": "success", "data": rows, "source": source}, f, default=float)
    log.info("    %-14s %6d rows  (MerchantSpring)", name.replace(".json", ""), len(rows))


def run(acct, store, W, ms, marketplace="US", sheet=True, raw_cache=True):
    """store: {channelId, merchantId, vendor?}. W: sql_templates.windows(run_date). Returns a summary dict."""
    acct = Path(acct); tz = TZ.get(marketplace, "America/Los_Angeles")
    msdir = acct / "ms_raw"; msdir.mkdir(exist_ok=True)
    L0, L1, P0, P1 = D(W["L0"]), D(W["L1"]), D(W["P0"]), D(W["P1"])

    def cached(name, fn):
        p = msdir / f"{name}.json"
        if raw_cache and p.exists():
            return json.load(open(p, encoding="utf-8"))
        v = fn(); json.dump(v, open(p, "w", encoding="utf-8"), default=float); return v

    # 1. daily series, 24 months + last year's Q4 (one pull covers both) through L1
    d0 = min(D(W["H0"]), D(W["Q0"]))
    days = cached("daily", lambda: daily_series(ms, store, d0, L1, tz))
    rng = lambda a, b: [(d, v) for d, v in sorted(days.items()) if a <= d <= b]
    src_d = "MerchantSpring salesByPeriod (daily, excl. tax)"
    m24 = collections.defaultdict(collections.Counter)
    for d, v in rng(W["H0"], W["L1"]):
        m = m24[d[:7]]; m["total_sales"] += v["sales"]; m["units"] += v["units"]; m["sessions"] += v["sessions"] or 0
        m["orders"] += v["orders"] or 0; m["days"] += 1
    dump(acct, "sc_monthly.json", [{"mon": k, "total_sales": round(m["total_sales"], 2), "units": int(m["units"]),
                                    "sessions": int(m["sessions"]) if not store.get("vendor") else None,
                                    "orders": int(m["orders"]) if not store.get("vendor") else None, "days": int(m["days"])}
                                   for k, m in sorted(m24.items())], src_d)
    scw = []
    for win, a, b in (("L30", W["L0"], W["L1"]), ("P30", W["P0"], W["P1"]), ("L30_LY", W["LY0"], W["LY1"])):
        rr = rng(a, b)
        if rr:
            scw.append({"kind": "total", "win": win, "asin": None, "sales": round(sum(v["sales"] for _, v in rr), 2),
                        "units": sum(v["units"] for _, v in rr),
                        "sessions": None if store.get("vendor") else sum(v["sessions"] or 0 for _, v in rr)})
    lyq = collections.defaultdict(lambda: [0.0, 0])
    for d, v in rng(W["Q0"], W["Q1"]):
        dd = D(d); wk = (dd - dt.timedelta(days=dd.weekday())).isoformat()
        lyq[("week", wk)][0] += v["sales"]; lyq[("week", wk)][1] += v["units"]
    for d, v in rng(W["D0"], W["D1"]):
        lyq[("day", d)][0] += v["sales"]; lyq[("day", d)][1] += v["units"]
    dump(acct, "ly_q4.json", [{"kind": k[0], "k": k[1], "sales": round(s, 2), "units": u} for k, (s, u) in sorted(lyq.items())], src_d)

    summary = {"days": len(days), "first_day": min(days) if days else None, "last_day": max(days) if days else None}
    if store.get("vendor"):      # vendor: totals only (no product, inventory or SQP feed used here)
        dump(acct, "sc_windows.json", scw, src_d)
        summary["vendor"] = True
        return summary

    # 2. products: L30 vs P30 (whole catalog: FBA quantity), plus the 7 days to L1 for units_t7
    by = cached("products_l30", lambda: products(ms, store, L0, L1, P0, P1, tz, full=True))
    src_p = "MerchantSpring salesByProduct (per SKU, merged per ASIN)"
    for a, x in by.items():
        scw.append({"kind": "asin", "win": "L30", "asin": a, "sales": round(x["sales"], 2), "units": x["units"], "sessions": None})
        scw.append({"kind": "asin", "win": "P30", "asin": a, "sales": round(x["p_sales"], 2), "units": x["p_units"], "sessions": None})
    dump(acct, "sc_windows.json", scw, src_d + "; per ASIN " + src_p)
    l7 = cached("products_l7", lambda: products(ms, store, L1 - dt.timedelta(days=6), L1, L1 - dt.timedelta(days=13),
                                                L1 - dt.timedelta(days=7), tz))
    inv = []
    for a, x in by.items():
        if x["units"] > 0 or x["qty"] > 0:
            inv.append({"asin": a, "sku": " | ".join(x["skus"]), "name": x["title"], "available": x["qty"], "inbound": 0, "reserved": 0,
                        "units_t30": x["units"], "units_t7": (l7.get(a) or {}).get("units", 0), "health": "", "alert": "",
                        "ship_in_qty": None, "ship_in_date": "", "days_cover": x["days_cover"]})
    inv.sort(key=lambda r: -(r["units_t30"] or 0))
    dump(acct, "inventory.json", inv, src_p + "; quantity = available units; inbound, reserved and FBA health not in the feed")
    dump(acct, "bk_skus.json", [{"asin": a, "sku": (x["skus"] or [""])[0], "name": x["title"], "avail": x["qty"]} for a, x in by.items()], src_p)
    bk_sc = [{"a": a, "s": round(x["sales"] + x["p_sales"], 2), "u": x["units"] + x["p_units"], "o": None, "ses": None}
             for a, x in by.items() if x["units"] + x["p_units"] > 0]
    dump(acct, "bk_sc.json", sorted(bk_sc, key=lambda r: -r["s"]), src_p + " (60 days = L30 + P30)")

    # 3. Search Query Performance: last full month (sqp) and last two months (bk_sqp, harvest list)
    lcm = D(W["LCM"] + "-01")
    m1 = (lcm.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    pm1 = lcm - dt.timedelta(days=1); pm0 = pm1.replace(day=1)
    try:
        kw, asins = cached("sqp", lambda: list(sqp_pull(ms, store, lcm, m1, pm0, pm1, tz)))
    except RuntimeError as e:
        log.warning("    SQP not available from MerchantSpring (%s); the review shows SQP as not available", str(e)[:160])
        kw, asins = [], []
    if kw:
        agg = {}
        for r in kw:
            c = r["cur"]
            if not c.get("searchQueryVolume"):
                continue
            g = agg.setdefault(r["q"], {"query": r["q"], "weeks": 4, "volume": 0, "total_purchases": 0, "brand_purchases": 0,
                                         "total_clicks": 0, "brand_clicks": 0, "total_impr": 0, "brand_impr": 0,
                                         "w0": lcm.isoformat(), "w1": m1.isoformat()})
            for k, s in (("volume", "searchQueryVolume"), ("total_purchases", "totalPurchases"), ("total_clicks", "totalClicks"),
                         ("total_impr", "totalImpressions")):
                g[k] = max(g[k], int(num(c.get(s))))         # market totals repeat on every ASIN row
            g["brand_purchases"] += int(num(c.get("purchases"))); g["brand_clicks"] += int(num(c.get("clicks")))
            g["brand_impr"] += int(num(c.get("impressions")))
        dump(acct, "sqp.json", sorted(agg.values(), key=lambda r: -r["total_purchases"]),
             f"MerchantSpring Search Query Performance, keyword level, top {len(asins)} ASINs, {lcm:%b %Y}")
        two = collections.defaultdict(lambda: {"p": 0, "c": 0, "by": collections.Counter()})
        for r in kw:
            p = int(num(r["cur"].get("purchases"))) + int(num(r["pri"].get("purchases")))
            c = int(num(r["cur"].get("clicks"))) + int(num(r["pri"].get("clicks")))
            t = two[r["q"]]; t["p"] += p; t["c"] += c; t["by"][r["asin"]] += p
        bk = [{"q": q, "bp": t["p"], "bc": t["c"], "top_asin": t["by"].most_common(1)[0][0], "top_p": t["by"].most_common(1)[0][1],
               "e": m1.isoformat()} for q, t in two.items() if t["p"] >= 3]
        dump(acct, "bk_sqp.json", sorted(bk, key=lambda r: -r["bp"]), f"MerchantSpring SQP, {pm0:%b} + {lcm:%b %Y}")
    summary.update({"asins": len(by), "inventory_rows": len(inv), "sqp_asins": len(asins), "sqp_rows": len(kw)})

    # 4. account data sheet inputs (build_account_sheet.py shapes): 60-day window ending L1, bucketed like gen3.py
    if sheet:
        E = L1; sr = acct / "sheet" / "raw"; sr.mkdir(parents=True, exist_ok=True)
        buckets = [(E - dt.timedelta(days=59), E - dt.timedelta(days=30), E - dt.timedelta(days=30)),
                   (E - dt.timedelta(days=29), E - dt.timedelta(days=14), E - dt.timedelta(days=14))]
        buckets += [(E - dt.timedelta(days=i), E - dt.timedelta(days=i), E - dt.timedelta(days=i)) for i in range(13, -1, -1)]
        scd = []
        for a, b, lab in buckets:
            n = (b - a).days + 1
            pb = cached(f"prod_{a}_{b}", lambda a=a, b=b, n=n: products(ms, store, a, b, a - dt.timedelta(days=n), a - dt.timedelta(days=1), tz))
            for asin, x in pb.items():
                if x["units"] or x["sales"]:
                    scd.append({"asin": asin, "d": lab.isoformat(), "units": x["units"], "sales": round(x["sales"], 2), "sessions": 0})
        sdump = lambda n, rows: json.dump({"status": "success", "truncated": False, "data": rows}, open(sr / n, "w", encoding="utf-8"), default=float)
        sdump("sc_daily_1.json", scd)
        sdump("catalog.json", [{"asin": a, "skus": " | ".join(x["skus"]), "name": x["title"], "fulfillable": x["qty"], "inbound": None,
                                "reserved": None, "total_q": x["qty"], "price": x["price"]} for a, x in by.items()])
        sdump("health.json", [])
        agg = []
        for k, m in sorted(m24.items()):
            agg.append({"grain": "month", "k": k, "total_sales": round(m["total_sales"], 2), "units": int(m["units"]),
                        "sessions": int(m["sessions"]), "ndays": int(m["days"])})
        wk = collections.defaultdict(collections.Counter)
        for d, v in rng((E - dt.timedelta(weeks=26)).isoformat(), E.isoformat()):
            dd = D(d); w = wk[(dd - dt.timedelta(days=dd.weekday())).isoformat()]
            w["total_sales"] += v["sales"]; w["units"] += v["units"]; w["sessions"] += v["sessions"] or 0; w["ndays"] += 1
        agg += [{"grain": "week", "k": k, "total_sales": round(w["total_sales"], 2), "units": int(w["units"]),
                 "sessions": int(w["sessions"]), "ndays": int(w["ndays"])} for k, w in sorted(wk.items())]
        sdump("sc_agg.json", agg)
        lyd = {d: v["sales"] for d, v in days.items()}
        ly = lambda a, b: round(sum(v for k, v in lyd.items() if a <= D(k) <= b), 2)
        m0 = E.replace(day=1); mon = E - dt.timedelta(days=E.weekday())
        summary["sheet"] = {"window": [(E - dt.timedelta(days=59)).isoformat(), E.isoformat()], "sc_rows": len(scd),
                            "partial_ly_month": ly(m0.replace(year=m0.year - 1), E.replace(year=E.year - 1)),
                            "partial_ly_week": ly(mon - dt.timedelta(weeks=52), E - dt.timedelta(weeks=52))}
    summary["calls"] = ms.calls
    return summary


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    here = Path(__file__).resolve().parent
    sys.path.insert(0, str(here / "scripts"))
    import sql_templates as S
    args = sys.argv[1:]
    rd = args[args.index("--run-date") + 1] if "--run-date" in args else dt.date.today().isoformat()
    key = os.environ.get("MS_API_KEY") or json.load(open(here.parent / "xp_tacos_bot" / "config.json"))["merchantspring"]["api_key"]
    out = run(args[0], {"channelId": args[1], "merchantId": args[2], "vendor": "--vendor" in args}, S.windows(rd), MS(key))
    print(json.dumps(out, indent=1))
