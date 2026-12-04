#!/usr/bin/env python3
"""ms_adapter.py <slug> <out_dir>

Convert saved MerchantSpring pulls (raw/<key>/) into the exact JSON inputs that the XP Monthly Account Review
compute step reads (sql_templates.py / compute_account.py / bulk_actions.py), for accounts with no data in
Marketplace Ad Pros. Every number is copied from the pulls or summed here; nothing is typed by hand.

Sources (all GBP, ad data on UTC report dates, seller data on GMT days, sales tax-inclusive):
  sales_daily.json      getSalesByPeriod, interval d, 60-day chunks with prior = same days a year earlier (730 days)
  camp_S01..S18.json    getAdvertisingCampaigns per date segment; segments split at every window boundary
                        (months, the 13 weeks ending L30 end, P30 start, lag window start/end), so every window
                        total is a sum of whole segments
  camp_M<yyyy-mm>.json  getAdvertisingCampaigns per calendar month before the segments
  kw_W / kw_L30 / kw_P30.json   getAdvertisingKeywords (manual keywords + product targets, SP and SB)
  st_<set>.json         getAdvertisingSearchTerms for the lag window, one file per match-type filter set;
                        single match-type buckets are recovered by subtracting sets (see BUCKETS)
  sbprod_L30.json       getSalesByProduct L30 vs P30 (per SKU sales, units, FBA quantity, ad metrics)
"""
import collections, datetime as dt, json, os, re, sys

sys.path.insert(0, os.path.expanduser("~/mar_M2/scripts"))
import sql_templates as S  # noqa: E402

RUN = "2026-12-03"
W = S.windows(RUN)
L0, L1, P0, P1, W0, W1 = W["L0"], W["L1"], W["P0"], W["P1"], W["W0"], W["W1"]

SEGMENTS = [("S01", "2026-09-01", "2026-09-07"), ("S02", "2026-09-08", "2026-09-14"), ("S03", "2026-09-15", "2026-09-21"),
            ("S04", "2026-09-22", "2026-09-28"), ("S05", "2026-09-29", "2026-09-30"), ("S06", "2026-10-01", "2026-10-01"),
            ("S07", "2026-10-02", "2026-10-05"), ("S08", "2026-10-06", "2026-10-12"), ("S09", "2026-10-13", "2026-10-19"),
            ("S10", "2026-10-20", "2026-10-20"), ("S11", "2026-10-21", "2026-10-26"), ("S12", "2026-10-27", "2026-10-31"),
            ("S13", "2026-11-01", "2026-11-02"), ("S14", "2026-11-03", "2026-11-09"), ("S15", "2026-11-10", "2026-11-16"),
            ("S16", "2026-11-17", "2026-11-19"), ("S17", "2026-11-20", "2026-11-23"), ("S18", "2026-11-24", "2026-11-30")]
MONTHS = ["2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07", "2026-08"]

# Lag-window search-term buckets per account: each bucket = set (+) minus set (-). Sets are the matchType filters pulled.
BUCKETS = {
    "nb": {"auto": (["W_AUTO"], []), "pt": (["W_AUTO_PT"], ["W_AUTO"]), "phrase": (["W_PHRASE"], []),
           "exact": (["W_PHRASE_EXACT"], ["W_PHRASE"]), "broad": ([], [])},
    "sc": {"broad": (["W_BROAD"], []), "auto": (["W_AUTO_BROAD"], ["W_BROAD"]), "pt": (["W_AUTO_PT"], ["W_AUTO_BROAD", "-W_BROAD"]),
           "phrase": (["W_BROAD_PHRASE"], ["W_BROAD"]), "exact": (["W_BROAD_EXACT"], ["W_BROAD"])},
}
MET = ("cost", "attributed_sales", "attributed_conversions", "clicks", "impressions")


def jl(p):
    return json.load(open(p))


def dump(out, name, rows):
    json.dump({"status": "success", "data": rows}, open(os.path.join(out, name), "w"), default=float)
    print(f"  {name:22} rows={len(rows)}")


def seg_in(seg, a, b):
    return a <= seg[1] and seg[2] <= b


def main(key, out, cfg):
    raw = os.path.expanduser(f"~/mar_M2/raw/{key}")
    os.makedirs(out, exist_ok=True)
    notes = []

    # ------------------------------------------------------------ campaigns per segment / month
    seg = {s[0]: jl(f"{raw}/camp_{s[0]}.json") for s in SEGMENTS}
    mon = {m: jl(f"{raw}/camp_M{m}.json") for m in MONTHS}
    days = jl(f"{raw}/sales_daily.json")
    first_ad = min(d for d, v in days.items() if float(v["adSpend"] or 0) > 0)
    atype = lambda r: {"SP": "SP", "SB": "SB", "SD": "SD"}[r["ad_type"]]

    def agg(rows):
        t = collections.defaultdict(lambda: collections.Counter())
        for r in rows:
            for k in MET:
                t[atype(r)][k] += r[k] or 0
        return t

    # daily.json: one row per ad type per segment (dated the segment's last day) and per history month
    # (dated the 1st, or the first day with ad spend in the first month), so every window sum is exact.
    daily = []
    for m in MONTHS:
        dd = f"{m}-01" if first_ad[:7] != m else first_ad
        if m < first_ad[:7]:
            continue
        for t, c in agg(mon[m]).items():
            if c["cost"] or c["impressions"]:
                daily.append({"ad_type": t, "date": dd, "cost": round(c["cost"], 2), "sales": round(c["attributed_sales"], 2),
                              "orders": int(c["attributed_conversions"]), "clicks": int(c["clicks"]), "impressions": int(c["impressions"])})
    for sid, a, b in SEGMENTS:
        for t, c in agg(seg[sid]).items():
            if c["cost"] or c["impressions"]:
                daily.append({"ad_type": t, "date": b, "cost": round(c["cost"], 2), "sales": round(c["attributed_sales"], 2),
                              "orders": int(c["attributed_conversions"]), "clicks": int(c["clicks"]), "impressions": int(c["impressions"])})
    dump(out, "daily.json", daily)

    # ------------------------------------------------------------ campaigns.json (L30 vs P30) + bk_camps (P0-L1)
    C = {}
    for sid, a, b in SEGMENTS:
        if not seg_in((sid, a, b), P0, L1):
            continue
        win = "l30" if a >= L0 else "p30"
        for r in seg[sid]:
            c = C.setdefault(r["campaign_id"], {"ad_type": atype(r), "campaign_id": str(r["campaign_id"]), "campaignName": r["campaign_name"],
                                                 "spd_l30": 0.0, "sls_l30": 0.0, "ord_l30": 0, "clk_l30": 0, "imp_l30": 0,
                                                 "spd_p30": 0.0, "sls_p30": 0.0, "ord_p30": 0, "clk_p30": 0, "budget": None, "status": None,
                                                 "last_date": None, "targeting_type": r.get("targeting_type"), "_last_seen": ""})
            c[f"spd_{win}"] += r["cost"] or 0; c[f"sls_{win}"] += r["attributed_sales"] or 0; c[f"ord_{win}"] += r["attributed_conversions"] or 0
            c[f"clk_{win}"] += r["clicks"] or 0
            if win == "l30":
                c["imp_l30"] += r["impressions"] or 0
            if b >= c["_last_seen"]:
                c["_last_seen"] = b; c["budget"] = r["budget"]; c["status"] = (r["campaign_status"] or "").upper()
            if (r["cost"] or 0) > 0:
                c["last_date"] = max(c["last_date"] or "", b)
    camps = [c for c in C.values() if c["spd_l30"] + c["spd_p30"] > 0]
    for c in camps:
        for k in ("spd_l30", "sls_l30", "spd_p30", "sls_p30"):
            c[k] = round(c[k], 2)
    camps.sort(key=lambda c: -c["spd_l30"])
    dump(out, "campaigns.json", [{k: v for k, v in c.items() if not k.startswith("_") and k != "targeting_type"} for c in camps])
    bk_camps = [{"c": c["campaign_id"], "cn": c["campaignName"], "bud": c["budget"], "st": c["status"], "ld": c["last_date"],
                 "sp30": c["spd_l30"], "sl30": c["sls_l30"], "o30": c["ord_l30"],
                 "sp60": round(c["spd_l30"] + c["spd_p30"], 2), "sl60": round(c["sls_l30"] + c["sls_p30"], 2)}
                for c in camps if c["ad_type"] == "SP"]
    dump(out, "bk_camps.json", bk_camps)
    auto_ids = {c["campaign_id"] for c in C.values() if c["ad_type"] == "SP" and (c.get("targeting_type") or "").upper() == "AUTO"}

    def camp_window(a, b):
        t = collections.defaultdict(lambda: collections.Counter()); names = {}
        for sid, s0, s1 in SEGMENTS:
            if seg_in((sid, s0, s1), a, b):
                for r in seg[sid]:
                    for k in MET:
                        t[str(r["campaign_id"])][k] += r[k] or 0
                    names[str(r["campaign_id"])] = r["campaign_name"]
        return t, names

    # ------------------------------------------------------------ keywords / targets
    kw = {w: jl(f"{raw}/kw_{w}.json") for w in ("W", "L30", "P30")}

    def ktype(r):
        return r["match_type"] if r["ad_type"] == "SP" else "SB_" + r["match_type"]

    tW, nW = camp_window(W0, W1)
    targets = [{"ad_type": r["ad_type"], "campaignName": r["campaign_name"], "adGroupName": r["ad_group_name"], "ktype": ktype(r),
                "target": r["keyword_text"], "spd": r["cost"], "sls": r["attributed_sales"], "ord": r["attributed_conversions"],
                "clk": r["clicks"], "imp": r["impressions"]} for r in kw["W"] if (r["cost"] or r["impressions"])]
    for cid in auto_ids:      # auto targeting: one row per auto campaign (the source has no auto-target breakdown)
        c = tW.get(cid)
        if c and (c["cost"] or c["impressions"]):
            targets.append({"ad_type": "SP", "campaignName": nW[cid], "adGroupName": nW[cid], "ktype": "TARGETING_EXPRESSION_PREDEFINED",
                            "target": "auto targeting (campaign total)", "spd": round(c["cost"], 2), "sls": round(c["attributed_sales"], 2),
                            "ord": int(c["attributed_conversions"]), "clk": int(c["clicks"]), "imp": int(c["impressions"])})
    targets.sort(key=lambda r: -(r["spd"] or 0))
    dump(out, "targets.json", targets)

    # alloc.json: SP match-type buckets L30/P30 (keywords + auto campaigns); placements not in the source
    tL, nL = camp_window(L0, L1); tP, nP = camp_window(P0, P1)
    bucket_name = {"EXACT": "Exact", "PHRASE": "Phrase", "BROAD": "Broad", "TARGETING_EXPRESSION": "Product/Category"}
    alloc = []
    for win, rows, tc in (("L30", kw["L30"], tL), ("P30", kw["P30"], tP)):
        acc = collections.defaultdict(lambda: collections.Counter())
        for r in rows:
            if r["ad_type"] == "SP":
                for k in MET:
                    acc[bucket_name[r["match_type"]]][k] += r[k] or 0
        for cid in auto_ids:
            for k in MET:
                acc["Auto"][k] += tc.get(cid, {}).get(k, 0)
        for nm, c in acc.items():
            alloc.append({"kind": "bucket", "win": win, "name": nm, "spd": round(c["cost"], 2), "sls": round(c["attributed_sales"], 2),
                          "ord": int(c["attributed_conversions"]), "clk": int(c["clicks"]), "imp": int(c["impressions"])})
    dump(out, "alloc.json", alloc)

    # camp_bucket.json (L30): spend per campaign by targeting bucket
    cb = collections.Counter()
    for r in kw["L30"]:
        if r["ad_type"] != "SP":
            continue
        mt = r["match_type"]
        b = ("Category" if (r["keyword_text"] or "").lower().startswith("category=") else "Product (ASIN)") if mt == "TARGETING_EXPRESSION" else bucket_name[mt]
        cb[(r["campaign_name"], b)] += r["cost"] or 0
    for cid in auto_ids:
        if tL.get(cid, {}).get("cost"):
            cb[(nL[cid], "Auto")] += tL[cid]["cost"]
    dump(out, "camp_bucket.json", [{"campaignName": k[0], "bucket": k[1], "spd": round(v, 2)} for k, v in sorted(cb.items(), key=lambda x: -x[1]) if v > 0])

    # ------------------------------------------------------------ products (seller per-SKU file carries ad metrics too)
    sp = jl(f"{raw}/sbprod_L30.json" if os.path.exists(f"{raw}/sbprod_L30.json") else f"{raw}/sbprod_L30__0.json")["rows"]
    by_asin = collections.defaultdict(lambda: {"cur": collections.Counter(), "pri": collections.Counter(), "sku": None, "skuq": -1, "title": None, "qty": 0, "brand": None})
    for r in sp:
        c, p = r["current"], r["prior"]; a = c["productSku"]; x = by_asin[a]
        for k in ("totalSales", "unitsSold", "adSpend", "adSales", "clicks", "conversions"):
            x["cur"][k] += c.get(k) or 0; x["pri"][k] += p.get(k) or 0
        q = c.get("quantity") or 0; x["qty"] += q
        if q > x["skuq"]:
            x["skuq"] = q; x["sku"] = c.get("sku"); x["title"] = c.get("title"); x["brand"] = c.get("brand")
    products = []
    for a, x in by_asin.items():
        if x["cur"]["adSpend"] + x["pri"]["adSpend"] <= 0:
            continue
        products.append({"asin": a, "spd_p30": round(x["pri"]["adSpend"], 2), "sls_p30": round(x["pri"]["adSales"], 2), "clk_p30": int(x["pri"]["clicks"]),
                         "ord_p30": int(x["pri"]["conversions"]), "spd_l30": round(x["cur"]["adSpend"], 2), "sls_l30": round(x["cur"]["adSales"], 2),
                         "clk_l30": int(x["cur"]["clicks"]), "ord_l30": int(x["cur"]["conversions"])})
    products.sort(key=lambda r: -r["spd_l30"])
    dump(out, "products.json", products)
    own_asins = {a.lower() for a in by_asin}

    # ------------------------------------------------------------ strategy.json (L30, SP + SB targets; auto from campaigns)
    rx = lambda xs: re.compile("|".join(re.escape(t) for t in xs)) if xs else None
    brx, crx = rx(cfg["brand_terms"]), rx(cfg["competitor_terms"])
    st_acc = collections.defaultdict(lambda: collections.Counter()); st_ids = collections.defaultdict(set)
    for r in kw["L30"]:
        t = (r["keyword_text"] or "").lower()
        if r["match_type"] == "TARGETING_EXPRESSION":
            m = re.search(r'asin(-expanded)?="?([a-z0-9]{10})', t)
            s_ = ("Brand Defense (own ASINs)" if m.group(2) in own_asins else "Competitor Conquest (ASINs)") if m else "Category Targeting"
        elif brx and brx.search(t):
            s_ = "Branded Keywords"
        elif crx and crx.search(t):
            s_ = "Competitor Keywords"
        else:
            s_ = "Generic Keywords"
        for k in MET:
            st_acc[s_][k] += r[k] or 0
        st_ids[s_].add(r["keyword_id"])
    for cid in auto_ids:
        if tL.get(cid, {}).get("cost") or tL.get(cid, {}).get("impressions"):
            for k in MET:
                st_acc["Auto Discovery"][k] += tL[cid][k]
            st_ids["Auto Discovery"].add(cid)
    strategy = [{"strategy": s_, "targets": len(st_ids[s_]), "spend": round(c["cost"], 2), "sales": round(c["attributed_sales"], 2),
                 "orders": int(c["attributed_conversions"]), "clicks": int(c["clicks"]), "impressions": int(c["impressions"])}
                for s_, c in sorted(st_acc.items(), key=lambda x: -x[1]["cost"])]
    dump(out, "strategy.json", strategy)

    # ------------------------------------------------------------ search terms (lag window), buckets by set subtraction
    sets = {}
    for f in os.listdir(raw):
        if f.startswith("st_W_") and f.endswith(".json") and "__" not in f:
            sets[f[3:-5]] = {r["search_term"].strip().lower(): r for r in jl(f"{raw}/{f}") if r["ad_type"] == "SP"}

    def bucket(plus, minus):
        res = collections.defaultdict(collections.Counter)
        for name in plus:
            for t, r in sets[name].items():
                for k in MET:
                    res[t][k] += r[k] or 0
        for name in minus:
            sign = 1 if name.startswith("-") else -1
            for t, r in sets[name.lstrip("-")].items():
                for k in MET:
                    res[t][k] += sign * (r[k] or 0)
        clean = {}
        for t, c in res.items():
            c = {k: (round(v, 2) if k in ("cost", "attributed_sales") else int(round(v))) for k, v in c.items()}
            if min(c.values()) < -0.011:
                raise SystemExit(f"negative bucket value for {t}: {c}")
            c = {k: max(v, 0) for k, v in c.items()}
            if any(c.values()):
                clean[t] = c
        return clean

    B = {b: bucket(*BUCKETS[key][b]) for b in ("auto", "broad", "phrase", "exact", "pt")}
    exact_kw = {(r["keyword_text"] or "").strip().lower() for w in ("L30", "P30") for r in kw[w]
                if r["ad_type"] == "SP" and r["match_type"] == "EXACT" and (r["impressions"] or 0) > 0}
    terms = set().union(*[set(v) for v in B.values()])
    st = []
    for t in terms:
        row = {"term": t}
        tot = collections.Counter()
        for b in ("auto", "broad", "phrase", "exact", "pt"):
            c = B[b].get(t, {})
            row[f"cost_{b}"] = c.get("cost") or None; row[f"orders_{b}"] = c.get("attributed_conversions") if c else None
            for k in MET:
                tot[k] += c.get(k, 0)
        row.update({"cost": round(tot["cost"], 2), "sales": round(tot["attributed_sales"], 2), "orders": int(tot["attributed_conversions"]),
                    "clicks": int(tot["clicks"]), "impressions": int(tot["impressions"]), "campaigns": None, "top_campaign": None,
                    "exact_covered": 1 if t in exact_kw else 0})
        st.append(row)
    st.sort(key=lambda r: -r["cost"])
    dump(out, "st_top.json", st)

    # waste_totals.json: term grain from every SP search term; target grain from targets.json (SP)
    def grain(name, rows, sp_, o_, c_, act):
        rows = list(rows)
        return {"grain": name, "n_all": len(rows), "spend_all": round(sum(sp_(r) for r in rows), 2),
                "waste_longtail": round(sum(sp_(r) for r in rows if o_(r) == 0), 2), "n_longtail": sum(1 for r in rows if o_(r) == 0),
                "waste_actionable": round(sum(sp_(r) for r in rows if o_(r) == 0 and act(r)), 2),
                "n_actionable": sum(1 for r in rows if o_(r) == 0 and act(r))}
    wt = [grain("term", st, lambda r: r["cost"], lambda r: r["orders"], None, lambda r: r["clicks"] >= 5),
          grain("target", [r for r in targets if r["ad_type"] == "SP" and ((r["spd"] or 0) > 0 or (r["clk"] or 0) > 0)], lambda r: r["spd"] or 0,
                lambda r: r["ord"] or 0, None, lambda r: (r["clk"] or 0) >= 5 or (r["spd"] or 0) >= 5)]
    dump(out, "waste_totals.json", wt)

    # bulk inputs that the source supports
    bk_h = [{"t": r["term"], "sp": r["cost"], "sl": r["sales"], "o": r["orders"], "k": r["clicks"],
             "o_src": sum((r.get(f"orders_{b}") or 0) for b in ("auto", "broad", "phrase")), "o_ex": r.get("orders_exact") or 0,
             "g": None, "c": None} for r in st if r["orders"] >= 2]
    bk_h.sort(key=lambda r: -r["sl"])
    dump(out, "bk_harvest.json", bk_h)
    bk_pads = [{"c": None, "g": None, "a": a, "sku": x["sku"], "sp": round(x["cur"]["adSpend"] + x["pri"]["adSpend"], 2),
                "sl": round(x["cur"]["adSales"] + x["pri"]["adSales"], 2), "o": int(x["cur"]["conversions"] + x["pri"]["conversions"]), "ld": None}
               for a, x in by_asin.items() if x["cur"]["adSpend"] + x["pri"]["adSpend"] > 0]
    dump(out, "bk_pads.json", bk_pads)
    own = [b.lower() for b in cfg.get("own_brand_names", [])]
    in_scope = lambda a: not own or any(o in (by_asin[a]["brand"] or "").lower() for o in own)
    bk_sc = [{"a": a, "s": round(x["cur"]["totalSales"] + x["pri"]["totalSales"], 2), "u": int(x["cur"]["unitsSold"] + x["pri"]["unitsSold"]),
              "o": None, "ses": None} for a, x in by_asin.items() if x["cur"]["unitsSold"] + x["pri"]["unitsSold"] > 0 and in_scope(a)]
    bk_sc.sort(key=lambda r: -r["s"])
    dump(out, "bk_sc.json", bk_sc)
    dump(out, "bk_skus.json", [{"asin": a, "sku": x["sku"], "name": (x["title"] or "")[:60], "avail": x["qty"]} for a, x in by_asin.items()])

    # ------------------------------------------------------------ seller central files from the daily series
    def rng(a, b):
        return [(d, v) for d, v in days.items() if a <= d <= b]
    m24 = collections.defaultdict(lambda: collections.Counter())
    for d, v in rng(W["H0"], L1):
        m = m24[d[:7]]; m["total_sales"] += float(v["sales"]); m["units"] += v["unitsSold"]; m["sessions"] += v["totalSessions"]
        m["orders"] += v["lineItemCount"]; m["days"] += 1
    dump(out, "sc_monthly.json", [{"mon": k, "total_sales": round(m["total_sales"], 2), "units": int(m["units"]), "sessions": int(m["sessions"]),
                                   "orders": int(m["orders"]), "days": int(m["days"])} for k, m in sorted(m24.items())])
    scw = []
    for win, a, b in (("L30", L0, L1), ("P30", P0, P1), ("L30_LY", W["LY0"], W["LY1"])):
        rr = rng(a, b)
        scw.append({"kind": "total", "win": win, "asin": None, "sales": round(sum(float(v["sales"]) for _, v in rr), 2),
                    "units": sum(v["unitsSold"] for _, v in rr), "sessions": sum(v["totalSessions"] for _, v in rr)})
    for a, x in by_asin.items():
        scw.append({"kind": "asin", "win": "L30", "asin": a, "sales": round(x["cur"]["totalSales"], 2), "units": int(x["cur"]["unitsSold"]), "sessions": None})
        scw.append({"kind": "asin", "win": "P30", "asin": a, "sales": round(x["pri"]["totalSales"], 2), "units": int(x["pri"]["unitsSold"]), "sessions": None})
    dump(out, "sc_windows.json", scw)
    lyq = collections.defaultdict(lambda: [0.0, 0])
    for d, v in rng(W["Q0"], W["Q1"]):
        dd = dt.date.fromisoformat(d); wk = (dd - dt.timedelta(days=dd.weekday())).isoformat()
        lyq[("week", wk)][0] += float(v["sales"]); lyq[("week", wk)][1] += v["unitsSold"]
    for d, v in rng(W["D0"], W["D1"]):
        lyq[("day", d)][0] += float(v["sales"]); lyq[("day", d)][1] += v["unitsSold"]
    dump(out, "ly_q4.json", [{"kind": k[0], "k": k[1], "sales": round(s_, 2), "units": u} for k, (s_, u) in sorted(lyq.items())])

    json.dump({"window": None, "checked": 0, "constrained": []}, open(os.path.join(out, "budget_recs.json"), "w"))

    # ------------------------------------------------------------ reconciliation printed for QA
    seg_l30 = sum(r["cost"] for sid, a, b in SEGMENTS if a >= L0 for r in seg[sid])
    day_l30 = sum(float(v["adSpend"]) for d, v in rng(L0, L1))
    sp_l30 = sum(r["cost"] for r in daily if r["ad_type"] == "SP" and L0 <= r["date"] <= L1)
    alloc_l30 = sum(r["spd"] for r in alloc if r["win"] == "L30")
    stt = sum(r["cost"] for r in st); sp_w = sum(tW[c]["cost"] for c in tW if C.get(c, {}).get("ad_type") == "SP" or c in auto_ids)
    print(f"  reconcile: L30 ad spend segments {seg_l30:.2f} vs daily series {day_l30:.2f}; SP L30 {sp_l30:.2f} vs match-type buckets {alloc_l30:.2f}; "
          f"SP search terms (lag) {stt:.2f} vs SP campaigns (lag) {sp_w:.2f}")
    return {"first_ad": first_ad, "sp_l30": sp_l30, "alloc_l30": alloc_l30, "st_lag": stt, "sp_lag": sp_w, "by_asin": by_asin, "days": days}


if __name__ == "__main__":
    key, out, cfgp = sys.argv[1], sys.argv[2], sys.argv[3]
    main(key, out, json.load(open(cfgp)))
