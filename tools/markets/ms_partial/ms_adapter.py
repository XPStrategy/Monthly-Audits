#!/usr/bin/env python3
"""MerchantSpring -> Monthly Account Review input files (partial EU reviews).

Usage: python3 ms_adapter.py <slug>   (displate-de | displate-fr | trailheads-apparel-de)

Reads the saved MerchantSpring pulls in ~/mar_M3/raw (campaigns, keywords, advertised
products L30/P30, channel ad totals by month and week, daily sales/ad feed) and writes
the JSON files compute_account.py reads (config, daily, campaigns, camp_bucket, alloc,
strategy, products, st_top, targets, waste_totals and, for the MerchantSpring-only
markets, sc_monthly / sc_windows / ly_q4). It also writes ms_extra.json with the
figures partial.py needs (ad-type split, orders, monthly/weekly orders and clicks,
coverage). Every number is copied or summed from the pulls; nothing is estimated.
"""
import glob, json, os, re, sys, datetime as dt
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "scripts"))
from msload import load                     # noqa: E402
import sql_templates as S                   # noqa: E402

RAW = os.path.join(HERE, "raw")
OUT = "/home/claude/runs/2026-12-markets"
RUN = "2026-12-03"

MARKETS = {
    "displate-de": dict(channel="93575195", store="Displate | DE", display_brand="Displate",
                        marketplace="Amazon.de (Germany) · EUR", sales="ms", sales_file="de",
                        brand_terms=["displate", "displates"],
                        competitor_terms=["mixtiles", "mix tiles", "mixtile", "command strip", "3m command"],
                        product_terms=["displate magnet", "displate magnete", "displate mounting kit", "displate lumino", "displate frame"]),
    "displate-fr": dict(channel="93575424", store="Displate | FR", display_brand="Displate",
                        marketplace="Amazon.fr (France) · EUR", sales="ms", sales_file="fr",
                        brand_terms=["displate", "displates"],
                        competitor_terms=["mixtiles", "mix tiles", "mixtile", "command strip", "3m command"],
                        product_terms=["displate magnet", "displate aimant", "displate mounting kit", "displate lumino", "displate frame"]),
    "trailheads-apparel-de": dict(channel="101316280", store="TrailHeads Apparel DE", display_brand="TrailHeads",
                                  marketplace="Amazon.de (Germany) · EUR", sales="map", sales_file="th",
                                  brand_terms=["trailheads", "trail heads", "trailhead"],
                                  competitor_terms=[], product_terms=[]),
}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def pages(prefix):
    rows = []
    for p in sorted(glob.glob(os.path.join(RAW, f"{prefix}_p*.json"))):
        rows += load(p)["data"]
    return rows


def main(slug):
    M = MARKETS[slug]; ch = M["channel"]; acct = os.path.join(OUT, slug); os.makedirs(acct, exist_ok=True)
    W = S.windows(RUN)
    notes = [
        "Partial review built from MerchantSpring data for this marketplace"
        + (" (advertising) and Marketplace Ad Pros Seller Central reports (total sales, sessions, inventory, Search Query Performance)." if M["sales"] == "map"
           else " only (advertising and total sales); this marketplace has no Amazon Ads profile in Marketplace Ad Pros."),
        "All money values are EUR as reported by the marketplace. Total sales are Seller Central ordered product sales, which include VAT on Amazon's EU marketplaces.",
    ]
    cfg = S.init_config(os.path.join(acct, "config.json"), RUN, slug=slug, marketplace=M["marketplace"],
                        display_brand=M["display_brand"], ads_account_id=None, sp_account_id=None,
                        brand_terms=M["brand_terms"], competitor_terms=M["competitor_terms"],
                        product_terms=M["product_terms"], notes=notes)
    cfg.update({"currency": "EUR", "channel_id": ch, "store": M["store"]})
    json.dump(cfg, open(os.path.join(acct, "config.json"), "w"), indent=1)
    dump = lambda name, data: json.dump({"status": "success", "data": data}, open(os.path.join(acct, name + ".json"), "w"), default=float)

    # ---------------------------------------------------------- daily ad feed (salesByPeriod, interval d)
    sb = load(os.path.join(RAW, "sales", f"{M['sales_file']}_daily.json"))["formattedChartData"]
    daily, sales_day = [], {}
    for r in sb:
        d = dt.datetime.strptime(r["startTime"], "%d/%m/%Y").date().isoformat()
        sales_day[d] = r
        if not (W["H0"] <= d <= W["L1"]):
            continue
        if f(r["adSpend"]) or f(r["adSales"]) or r["clicks"] or r["impressions"]:
            # ad type is not in this feed; 'ALL' rows carry the account total. Orders come from the campaign pulls.
            daily.append({"ad_type": "ALL", "date": d, "cost": f(r["adSpend"]), "sales": f(r["adSales"]), "orders": None,
                          "clicks": r["clicks"], "impressions": r["impressions"]})
    dump("daily", daily)

    # ---------------------------------------------------------- campaigns L30 / P30
    cl = [r for r in pages("camp_L30") if r["channel_id"] == ch]
    cp = [r for r in pages("camp_P30") if r["channel_id"] == ch]
    camps = {}
    for win, rows in (("l30", cl), ("p30", cp)):
        for r in rows:
            c = camps.setdefault(r["campaign_id"], {"ad_type": r["ad_type"], "campaign_id": r["campaign_id"], "campaignName": r["campaign_name"],
                                                    "targeting_type": r.get("targeting_type"),
                                                    "spd_l30": 0.0, "sls_l30": 0.0, "ord_l30": 0, "clk_l30": 0, "imp_l30": 0,
                                                    "spd_p30": 0.0, "sls_p30": 0.0, "ord_p30": 0, "clk_p30": 0,
                                                    "budget": r.get("budget"), "status": (r.get("campaign_status") or "").upper(), "last_date": None})
            c[f"spd_{win}"] += f(r["cost"]); c[f"sls_{win}"] += f(r["attributed_sales"]); c[f"ord_{win}"] += r["attributed_conversions"] or 0
            c[f"clk_{win}"] += r["clicks"] or 0
            if win == "l30":
                c["imp_l30"] += r["impressions"] or 0
                c["budget"] = r.get("budget"); c["status"] = (r.get("campaign_status") or "").upper()
    camp_list = sorted([c for c in camps.values() if c["spd_l30"] > 0 or c["spd_p30"] > 0], key=lambda c: -c["spd_l30"])
    dump("campaigns", camp_list)
    auto_ids = {c["campaign_id"] for c in camps.values() if c["ad_type"] == "SP" and c["targeting_type"] == "AUTO"}

    # ---------------------------------------------------------- keywords / targets
    kl = [r for r in pages("kw_L30") if r["channel_id"] == ch]
    kp = [r for r in pages("kw_P30") if r["channel_id"] == ch]
    prods_l = [r for r in pages("prod_L30") if r["channel_id"] == ch]
    prods_p = [r for r in pages("prod_P30") if r["channel_id"] == ch]
    own = {r["product_sku"].lower() for r in prods_l + prods_p}

    def bucket(r):
        mt = r["match_type"]; t = (r["keyword_text"] or "").lower()
        if mt == "TARGETING_EXPRESSION":
            return "Category" if t.startswith("category=") else "Product (ASIN)"
        return {"EXACT": "Exact", "PHRASE": "Phrase", "BROAD": "Broad"}.get(mt, mt.title())

    amap = {"Category": "Product/Category", "Product (ASIN)": "Product/Category"}
    alloc = defaultdict(lambda: {"spd": 0.0, "sls": 0.0, "ord": 0, "clk": 0, "imp": 0})
    for win, rows, cs in (("L30", kl, "l30"), ("P30", kp, "p30")):
        for r in rows:
            if r["ad_type"] != "SP" or r["campaign_id"] in auto_ids:
                continue
            a = alloc[(win, amap.get(bucket(r), bucket(r)))]
            a["spd"] += f(r["cost"]); a["sls"] += f(r["attributed_sales"]); a["ord"] += r["attributed_conversions"] or 0
            a["clk"] += r["clicks"] or 0; a["imp"] += r["impressions"] or 0
        for c in camps.values():
            if c["campaign_id"] in auto_ids:
                a = alloc[(win, "Auto")]
                a["spd"] += c[f"spd_{cs}"]; a["sls"] += c[f"sls_{cs}"]; a["ord"] += c[f"ord_{cs}"]; a["clk"] += c[f"clk_{cs}"]
                a["imp"] += c["imp_l30"] if cs == "l30" else 0
    # P30 Auto impressions are not in the merged campaign rows: take them from the P30 pull directly
    alloc[("P30", "Auto")]["imp"] = sum(r["impressions"] or 0 for r in cp if r["campaign_id"] in auto_ids)
    dump("alloc", [{"kind": "bucket", "win": w, "name": n, **v} for (w, n), v in alloc.items()])

    cb = defaultdict(float)
    for r in kl:
        if r["ad_type"] == "SP" and r["campaign_id"] not in auto_ids and f(r["cost"]) > 0:
            cb[(r["campaign_name"], bucket(r))] += f(r["cost"])
    for c in camps.values():
        if c["campaign_id"] in auto_ids and c["spd_l30"] > 0:
            cb[(c["campaignName"], "Auto")] += c["spd_l30"]
    dump("camp_bucket", sorted([{"campaignName": k[0], "bucket": k[1], "spd": v} for k, v in cb.items()], key=lambda x: -x["spd"]))

    brand_re = re.compile("|".join(re.escape(t) for t in M["brand_terms"]))
    comp_re = re.compile("|".join(re.escape(t) for t in M["competitor_terms"])) if M["competitor_terms"] else None
    strat = defaultdict(lambda: {"targets": set(), "spend": 0.0, "sales": 0.0, "orders": 0, "clicks": 0, "impressions": 0})
    for r in kl:
        if r["ad_type"] not in ("SP", "SB") or (r["ad_type"] == "SP" and r["campaign_id"] in auto_ids):
            continue
        t = (r["keyword_text"] or "").lower()
        if r["match_type"] == "TARGETING_EXPRESSION":
            m = re.search(r'asin(?:-expanded)?="?([a-z0-9]{10})', t)
            s = ("Brand Defense (own ASINs)" if m and m.group(1) in own else "Competitor Conquest (ASINs)") if m else "Category Targeting"
        elif brand_re.search(t):
            s = "Branded Keywords"
        elif comp_re and comp_re.search(t):
            s = "Competitor Keywords"
        else:
            s = "Generic Keywords"
        x = strat[s]; x["targets"].add(r["keyword_id"]); x["spend"] += f(r["cost"]); x["sales"] += f(r["attributed_sales"])
        x["orders"] += r["attributed_conversions"] or 0; x["clicks"] += r["clicks"] or 0; x["impressions"] += r["impressions"] or 0
    ad = strat["Auto Discovery"]
    for c in camps.values():
        if c["campaign_id"] in auto_ids and c["spd_l30"] > 0:
            ad["spend"] += c["spd_l30"]; ad["sales"] += c["sls_l30"]; ad["orders"] += c["ord_l30"]; ad["clicks"] += c["clk_l30"]; ad["impressions"] += c["imp_l30"]
    srows = []
    for s, v in strat.items():
        if v["spend"] <= 0:
            continue
        srows.append({"strategy": s, "targets": (len(v["targets"]) if s != "Auto Discovery" else None), **{k: v[k] for k in ("spend", "sales", "orders", "clicks", "impressions")}})
    dump("strategy", sorted(srows, key=lambda x: -x["spend"]))

    # ---------------------------------------------------------- advertised products
    pr = {}
    for win, rows in (("l30", prods_l), ("p30", prods_p)):
        for r in rows:
            a = pr.setdefault(r["product_sku"], {"asin": r["product_sku"], "title": r.get("product_title") or "",
                                                "spd_l30": 0.0, "sls_l30": 0.0, "clk_l30": 0, "ord_l30": 0,
                                                "spd_p30": 0.0, "sls_p30": 0.0, "clk_p30": 0, "ord_p30": 0})
            a[f"spd_{win}"] += f(r["cost"]); a[f"sls_{win}"] += f(r["attributed_sales"])
            a[f"clk_{win}"] += r["clicks"] or 0; a[f"ord_{win}"] += r["attributed_conversions"] or 0
            if not a["title"] and r.get("product_title"):
                a["title"] = r["product_title"]
    dump("products", sorted(pr.values(), key=lambda x: -x["spd_l30"]))

    # search-term files: the search-term report is not available for this marketplace (HTTP 500).
    sp_l30 = sum(c["spd_l30"] for c in camps.values() if c["ad_type"] == "SP")
    dump("st_top", []); dump("targets", [])
    dump("waste_totals", [{"grain": g, "n_all": 0, "spend_all": sp_l30, "waste_longtail": None, "n_longtail": 0,
                           "waste_actionable": None, "n_actionable": 0} for g in ("term", "target")])

    # ---------------------------------------------------------- Seller Central-style sales files (MerchantSpring-only markets)
    if M["sales"] == "ms":
        mon = json.load(open(os.path.join(RAW, "sales", f"{M['sales_file']}_monthly.json")))
        rows = [dict(zip(mon["cols"], r)) for r in mon["rows"]]
        dump("sc_monthly", [{"mon": r["mon"], "total_sales": r["sales"], "units": r["units"],
                             "sessions": (r["sessions"] or None), "orders": r["orders"], "days": None} for r in rows if r["mon"] >= W["H0"][:7] or True])
        by = {r["mon"]: r for r in rows}
        win = [("L30", "2026-11"), ("P30", "2026-10"), ("L30_LY", "2025-11")]
        dump("sc_windows", [{"kind": "total", "win": w, "asin": None, "sales": by[m]["sales"], "units": by[m]["units"],
                             "sessions": by[m]["sessions"] or None} for w, m in win])
        wk = defaultdict(lambda: [0.0, 0])
        for d, r in sales_day.items():
            if W["Q0"] <= d <= W["Q1"]:
                ds = dt.date.fromisoformat(d); k = (ds - dt.timedelta(days=ds.weekday())).isoformat()
                wk[k][0] += f(r["sales"]); wk[k][1] += r["unitsSold"] or 0
        dump("ly_q4", [{"kind": "week", "k": k, "sales": v[0], "units": v[1]} for k, v in sorted(wk.items())])

    # ---------------------------------------------------------- extras for partial.py
    def chan_items(path):
        return [i for i in load(path)["data"]["items"] if i["store"].strip() == M["store"]]
    monthly = {}
    for p in sorted(glob.glob(os.path.join(RAW, "adm_*.json"))):
        mo = os.path.basename(p)[4:11]
        it = chan_items(p)
        if it:
            monthly[mo] = {"orders": it[0]["orders"], "clicks": it[0]["clicks"], "spend": f(it[0]["spend"])}
    weekly = {}
    for p in sorted(glob.glob(os.path.join(RAW, "adw_*.json"))):
        wk0 = os.path.basename(p)[4:14]
        it = chan_items(p)
        if it:
            weekly[wk0] = {"orders": it[0]["orders"], "clicks": it[0]["clicks"], "spend": f(it[0]["spend"])}
    at = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for win, rows in (("l30", cl), ("p30", cp)):
        for r in rows:
            b = at[win][r["ad_type"]]
            b["spend"] += f(r["cost"]); b["sales"] += f(r["attributed_sales"]); b["orders"] += r["attributed_conversions"] or 0
            b["clicks"] += r["clicks"] or 0; b["impressions"] += r["impressions"] or 0
    kw_cov = {}
    for win, rows, cs in (("l30", kl, "l30"), ("p30", kp, "p30")):
        man = sum(c[f"spd_{cs}"] for c in camps.values() if c["ad_type"] == "SP" and c["campaign_id"] not in auto_ids)
        got = sum(f(r["cost"]) for r in rows if r["ad_type"] == "SP" and r["campaign_id"] not in auto_ids)
        kw_cov[win] = {"manual_sp_spend": man, "keyword_spend": got, "share": got / man if man else None}
    sb_l30 = sum(c["spd_l30"] for c in camps.values() if c["ad_type"] == "SB")
    sb_kw = sum(f(r["cost"]) for r in kl if r["ad_type"] == "SB")
    extra = {"ad_type": {w: {k: dict(v) for k, v in d.items()} for w, d in at.items()},
             "monthly_bychannel": monthly, "weekly_bychannel": weekly, "kw_coverage": kw_cov,
             "sb_kw_coverage": {"sb_spend": sb_l30, "keyword_spend": sb_kw},
             "products_pulled": {"l30_rows": len(prods_l), "l30_spend": sum(f(r["cost"]) for r in prods_l), "sp_spend_l30": sp_l30},
             "sales_source": M["sales"], "store": M["store"]}
    json.dump(extra, open(os.path.join(acct, "ms_extra.json"), "w"), indent=1, default=float)
    print(slug, "daily", len(daily), "campaigns", len(camp_list), "kw L30", len(kl), "products", len(pr),
          "kw coverage", {k: round(v["share"] or 0, 3) for k, v in kw_cov.items()})


if __name__ == "__main__":
    for s in (sys.argv[1:] or MARKETS):
        main(s)
