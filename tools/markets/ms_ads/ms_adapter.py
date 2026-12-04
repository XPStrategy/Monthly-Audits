#!/usr/bin/env python3
"""MerchantSpring -> Monthly Account Review adapter (XP Strategy).

For marketplaces with no Amazon Ads profile in Marketplace Ad Pros, the ads half of the
review comes from MerchantSpring. This script calls nothing: it converts MerchantSpring
results already saved under <acct>/ms_raw/ (see ms_save.py) into the exact JSON files
compute_account.py and bulk_actions.py read, and writes notes on what is not available.

Usage:
  python3 ms_adapter.py convert <acct_dir> --run-date 2026-12-03 --marketplace "UK (GBP)" \
      --currency GBP --brand TrailHeads --slug trailheads-apparel-uk \
      --brand-terms "trailheads,trail heads,trailhead" [--product-terms ...] [--sp-account <uuid>]
  python3 ms_adapter.py postcompute <acct_dir> --currency GBP     # blank weekly, fix stale alerts, currency in text
  python3 ms_adapter.py postbulk <acct_dir> --currency GBP        # mark files that cannot be built from MerchantSpring

Raw file names in <acct>/ms_raw (payload = the MerchantSpring JSON, {"data": [...], "pagination": ...}):
  camp_<from>_<to>.json          getAdvertisingCampaigns over any date range (YYYY-MM-DD, inclusive, UTC days).
                                 Any window the review needs is solved from these by exact match, by difference of
                                 two ranges sharing a start (A..B minus A..C) or by sum of adjacent ranges.
  kw_<WIN>_p<n>.json             getAdvertisingKeywords pages, WIN in L30, P30, lag, P0L1 (P30 = P0L1 - L30 when absent)
  prod_<WIN>.json                getAdvertisingProducts, WIN in L30, P30, P0L1
  st_lag_<SET>_<page>.json       getAdvertisingSearchTerms for the conversion-complete window, SET is a match-type set:
                                 AUTO, BROAD, PHRASE, EXACT, PT, EXPHRASE (EXACT+PHRASE), EXPTAUTO (EXACT+PT+AUTO),
                                 AUTOBROADPHRASE, ALL.  A file whose payload has "search_term_filter" (or a name with
                                 _q-<term>) covers only that term. Single types are solved per term by subtraction.
Columns: cost -> cost, attributed_sales -> sales (Amazon 14-day for SP), attributed_conversions -> orders/purchases,
match_type from keywords; search-term match-type buckets from the matchType filter.
"""
import argparse, collections, datetime as dt, glob, json, os, re, sys

D = dt.date
TYPES = ("AUTO", "BROAD", "PHRASE", "EXACT", "PT")
SETS = {"AUTO": {"AUTO"}, "BROAD": {"BROAD"}, "PHRASE": {"PHRASE"}, "EXACT": {"EXACT"}, "PT": {"PT"},
        "EXPHRASE": {"EXACT", "PHRASE"}, "EXPTAUTO": {"EXACT", "PT", "AUTO"}, "AUTOBROADPHRASE": {"AUTO", "BROAD", "PHRASE"},
        "ALL": set(TYPES)}
MET = ("cost", "attributed_sales", "attributed_conversions", "clicks", "impressions")
SYM = {"GBP": "£", "AUD": "A$", "USD": "$", "CAD": "C$", "EUR": "€"}


def iso(d):
    return d.isoformat()


def rows_of(p):
    x = json.load(open(p))
    return x.get("data", x) if isinstance(x, dict) else x


# ------------------------------------------------------------------ campaigns by window
class CampStore:
    """Per-campaign metric vectors for any window, solved from saved ranges."""

    def __init__(self, raw):
        self.ranges = {}
        for p in glob.glob(os.path.join(raw, "camp_*.json")):
            m = re.match(r"camp_(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})\.json$", os.path.basename(p))
            if m:
                rows = rows_of(p)
                if rows and rows[-1].get("cost", 0) > 0 and len(rows) >= 100:
                    print(f"WARNING {p}: 100 rows and last row still has spend; fetch the next page")
                self.ranges[(D.fromisoformat(m.group(1)), D.fromisoformat(m.group(2)))] = rows
        self.meta = {}
        for (a, b), rows in sorted(self.ranges.items(), key=lambda x: x[0][1]):
            for r in rows:                        # latest range wins for name/status/budget/targeting
                self.meta[str(r["campaign_id"])] = r

    @staticmethod
    def vec(rows):
        out = {}
        for r in rows:
            out[str(r["campaign_id"])] = {k: float(r.get(k) or 0) for k in MET}
        return out

    @staticmethod
    def sub(x, y):
        out = {}
        for k in set(x) | set(y):
            a, b = x.get(k), y.get(k)
            v = {m: round((a[m] if a else 0) - (b[m] if b else 0), 6) for m in MET}
            if any(abs(v[m]) > 1e-6 for m in MET):
                out[k] = v
        return out

    @staticmethod
    def add(x, y):
        return CampStore.sub(x, {k: {m: -v[m] for m in MET} for k, v in y.items()})

    def get(self, a, b, depth=0):
        """Exact saved range, else (s..b) minus (s..a-1) for a saved s..b with s < a, else sum of adjacent pieces."""
        if (a, b) in self.ranges:
            return self.vec(self.ranges[(a, b)])
        if depth > 4:
            return None
        for (s, e) in sorted(self.ranges):
            if e == b and s < a:
                y = self.get(s, a - dt.timedelta(days=1), depth + 1)
                if y is not None:
                    return self.sub(self.vec(self.ranges[(s, e)]), y)
        for (s, e) in sorted(self.ranges):
            if s == a and e < b:
                y = self.get(e + dt.timedelta(days=1), b, depth + 1)
                if y is not None:
                    return self.add(self.vec(self.ranges[(s, e)]), y)
        return None

    def first(self):
        return min(a for a, _ in self.ranges) if self.ranges else None


# ------------------------------------------------------------------ search terms
def load_search_terms(raw):
    """Per term (SP only): {SET: metric dict} for every saved set that covers the term.
    st_lag_<SET>_p<n>.json / _asc<n>.json = full pages of that set; st_lag_<SET>_<term>.json = filtered to one term."""
    files = collections.defaultdict(list)
    for p in glob.glob(os.path.join(raw, "st_lag_*.json")):
        m = re.match(r"st_lag_([A-Z]+)_(.+)\.json$", os.path.basename(p))
        if not m or m.group(1) not in SETS:
            continue
        payload = json.load(open(p))
        q = payload.get("search_term_filter") if isinstance(payload, dict) else None
        if q is None and not re.fullmatch(r"(p|asc|desc)\d+", m.group(2)):
            q = m.group(2).replace("-", " ")
        files[(m.group(1), q)].append(payload.get("data", []) if isinstance(payload, dict) else payload)
    per = collections.defaultdict(dict)
    full_sets = set()
    for (st, q), pages in files.items():
        rawrows = {}
        for rows in pages:                         # overlapping pages repeat rows: dedupe on the raw term first
            for r in rows:
                if r.get("ad_type", "SP") == "SP":
                    rawrows[r["search_term"]] = r
        seen = {}
        for term, r in rawrows.items():            # then add case/space variants of one term together
            t = term.strip().lower(); v = seen.setdefault(t, {k: 0.0 for k in MET})
            for k in MET:
                v[k] += float(r.get(k) or 0)
        if q is None:
            full_sets.add(st)
            for t, v in seen.items():
                per[t][st] = v
        else:
            t = q.strip().lower()
            per[t][st] = seen.get(t, {k: 0.0 for k in MET})
    for t in per:                                  # a full set that lacks the term means 0 for that set
        for st in full_sets:
            per[t].setdefault(st, {k: 0.0 for k in MET})
    return per, full_sets


def solve_term(known):
    """known: {SETNAME: metrics}. Returns ({type: metrics or None}, total metrics or None)."""
    K = {frozenset(SETS[s]): v for s, v in known.items()}
    changed = True
    while changed:
        changed = False
        for S, v in list(K.items()):
            for T, w in list(K.items()):
                if T < S and (S - T) not in K:
                    K[S - T] = {m: round(v[m] - w[m], 6) for m in MET}; changed = True
                if not (S & T) and (S | T) not in K:
                    K[S | T] = {m: v[m] + w[m] for m in MET}; changed = True
    for S, v in list(K.items()):                   # metrics are non-negative: a zero set means every member is zero
        if all(abs(v[m]) < 1e-9 for m in MET):
            for t in S:
                K.setdefault(frozenset({t}), {m: 0.0 for m in MET})
    if frozenset(TYPES) in K:                      # total known and all but one type known -> the last one
        for t in TYPES:
            rest = [K.get(frozenset({u})) for u in TYPES if u != t]
            if frozenset({t}) not in K and all(rest):
                K[frozenset({t})] = {m: round(K[frozenset(TYPES)][m] - sum(x[m] for x in rest), 6) for m in MET}
    single = {t: K.get(frozenset({t})) for t in TYPES}
    total = K.get(frozenset(TYPES))
    if total is None and all(single.values()):
        total = {m: sum(single[t][m] for t in TYPES) for m in MET}
    src = K.get(frozenset({"AUTO", "BROAD", "PHRASE"}))
    return single, total, src


# ------------------------------------------------------------------ keywords / products
def load_kw(raw, win):
    rows = {}
    for p in sorted(glob.glob(os.path.join(raw, f"kw_{win}_p*.json"))):
        for r in rows_of(p):
            rows[str(r["keyword_id"])] = r
    return rows or None


def kw_window(raw, win):
    k = load_kw(raw, win)
    if k is not None or win != "P30":
        return k
    a, b = load_kw(raw, "P0L1"), load_kw(raw, "L30")
    if a is None or b is None:
        return None
    out = {}
    for kid, r in a.items():
        x = dict(r)
        y = b.get(kid)
        for m in MET:
            x[m] = round(float(r.get(m) or 0) - float((y or {}).get(m) or 0), 6)
        out[kid] = x
    return out


def prod_window(raw, win):
    p = os.path.join(raw, f"prod_{win}.json")
    if os.path.exists(p):
        return {r["product_sku"]: r for r in rows_of(p)}
    if win == "P30":
        a, b = prod_window(raw, "P0L1"), prod_window(raw, "L30")
        if a is None or b is None:
            return None
        out = {}
        for k, r in a.items():
            x = dict(r)
            for m in MET:
                x[m] = round(float(r.get(m) or 0) - float((b.get(k) or {}).get(m) or 0), 6)
            out[k] = x
        return out
    return None


def bucket_of_kw(r):
    mt = r["match_type"]
    if mt == "TARGETING_EXPRESSION":
        return "Category" if (r.get("keyword_text") or "").lower().startswith("category=") else "Product (ASIN)"
    return {"EXACT": "Exact", "PHRASE": "Phrase", "BROAD": "Broad"}.get(mt, mt)


def wrap(rows):
    return {"status": "success", "data": rows}


# ------------------------------------------------------------------ convert
def convert(a):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
    import sql_templates as S
    acct, raw = a.acct, os.path.join(a.acct, "ms_raw")
    W = S.windows(a.run_date)
    L0, L1, P0, P1, W0, W1 = (D.fromisoformat(W[k]) for k in ("L0", "L1", "P0", "P1", "W0", "W1"))
    H0, LCM = D.fromisoformat(W["H0"]), W["LCM"]
    notes, missing = [], []
    cs = CampStore(raw)

    # ---------- daily (segment rows; dates are window anchors, not days) ----------
    daily, seg_log = [], []
    m = H0
    end_month = D.fromisoformat(LCM + "-01")
    while m <= end_month:
        nm = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        me = nm - dt.timedelta(days=1)
        cuts = sorted({m, me + dt.timedelta(days=1)} | {x for x in (P0, P1 + dt.timedelta(days=1), L0, L1 + dt.timedelta(days=1)) if m < x <= me})
        for s, e in zip(cuts[:-1], cuts[1:]):
            e = e - dt.timedelta(days=1)
            inside = (P0 <= s and e <= P1) or (L0 <= s and e <= L1)
            anchor = e if inside else s
            v = cs.get(s, e)
            if v is None:
                if cs.first() and e >= cs.first():
                    missing.append(f"{s}..{e}")
                continue
            tot = collections.defaultdict(lambda: collections.defaultdict(float))
            for cid, x in v.items():
                at = cs.meta.get(cid, {}).get("ad_type", "SP")
                for k in MET:
                    tot[at][k] += x[k]
            for at, x in tot.items():
                if abs(x["cost"]) < 1e-9 and abs(x["attributed_sales"]) < 1e-9 and abs(x["impressions"]) < 1e-9:
                    continue
                daily.append({"ad_type": at, "date": iso(anchor), "cost": round(x["cost"], 2), "sales": round(x["attributed_sales"], 2),
                              "orders": round(x["attributed_conversions"]), "clicks": round(x["clicks"]), "impressions": round(x["impressions"])})
            seg_log.append((iso(s), iso(e), iso(anchor)))
        m = nm
    if missing:
        notes.append("Ad totals could not be derived for: " + ", ".join(missing) + ".")
    json.dump(wrap(daily), open(os.path.join(acct, "daily.json"), "w"))

    # ---------- campaigns L30 / P30 ----------
    cl, cp = cs.get(L0, L1) or {}, cs.get(P0, P1) or {}
    camps, bkc = [], []
    for cid in set(cl) | set(cp):
        x, y, mt = cl.get(cid, {}), cp.get(cid, {}), cs.meta.get(cid, {})
        g = lambda d, k: round(d.get(k, 0.0), 2)
        if g(x, "cost") + g(y, "cost") <= 0:
            continue
        status = (mt.get("campaign_status") or "").upper()
        ld = iso(L1) if g(x, "cost") > 0 else iso(P1)
        camps.append({"ad_type": mt.get("ad_type", "SP"), "campaign_id": cid, "campaignName": mt.get("campaign_name", cid),
                      "spd_l30": g(x, "cost"), "sls_l30": g(x, "attributed_sales"), "ord_l30": round(x.get("attributed_conversions", 0)),
                      "clk_l30": round(x.get("clicks", 0)), "imp_l30": round(x.get("impressions", 0)),
                      "spd_p30": g(y, "cost"), "sls_p30": g(y, "attributed_sales"), "ord_p30": round(y.get("attributed_conversions", 0)),
                      "clk_p30": round(y.get("clicks", 0)), "budget": mt.get("budget"), "status": status, "last_date": ld,
                      "targeting_type": mt.get("targeting_type")})
        if mt.get("ad_type") == "SP":
            bkc.append({"c": cid, "cn": mt.get("campaign_name", cid), "bud": mt.get("budget"), "st": status, "ld": ld,
                        "sp30": g(x, "cost"), "sl30": g(x, "attributed_sales"), "o30": round(x.get("attributed_conversions", 0)),
                        "sp60": round(g(x, "cost") + g(y, "cost"), 2), "sl60": round(g(x, "attributed_sales") + g(y, "attributed_sales"), 2)})
    camps.sort(key=lambda r: -r["spd_l30"]); bkc.sort(key=lambda r: -r["sp30"])
    json.dump(wrap([{k: v for k, v in r.items() if k != "targeting_type"} for r in camps]), open(os.path.join(acct, "campaigns.json"), "w"))
    json.dump(wrap(bkc), open(os.path.join(acct, "bk_camps.json"), "w"))
    auto_ids = {cid for cid, r in cs.meta.items() if r.get("ad_type") == "SP" and r.get("targeting_type") == "AUTO"}

    # ---------- keywords: alloc, camp_bucket, strategy, targets ----------
    kL, kP, kW = kw_window(raw, "L30"), kw_window(raw, "P30"), kw_window(raw, "lag")
    if kL is None or kP is None or kW is None:
        notes.append("Keyword-level data missing for: " + ", ".join(n for n, k in (("last 30 days", kL), ("prior 30 days", kP), ("conversion-complete window", kW)) if k is None) + ".")
    alloc = []
    for win, kk, cv in (("L30", kL or {}, cl), ("P30", kP or {}, cp)):
        b = collections.defaultdict(lambda: [0.0] * 5)
        for r in kk.values():
            if r["ad_type"] != "SP":
                continue
            name = {"Exact": "Exact", "Phrase": "Phrase", "Broad": "Broad"}.get(bucket_of_kw(r), "Product/Category")
            for i, k in enumerate(MET):
                b[name][i] += float(r.get(k) or 0)
        for cid in auto_ids:
            x = cv.get(cid)
            if x:
                for i, k in enumerate(MET):
                    b["Auto"][i] += x[k]
        for name, v in b.items():
            alloc.append({"kind": "bucket", "win": win, "name": name, "spd": round(v[0], 2), "sls": round(v[1], 2), "ord": round(v[2]), "clk": round(v[3]), "imp": round(v[4])})
    json.dump(wrap(alloc), open(os.path.join(acct, "alloc.json"), "w"))

    cb = collections.defaultdict(float)
    for r in (kL or {}).values():
        if r["ad_type"] == "SP" and float(r.get("cost") or 0) > 0:
            cb[(r["campaign_name"], bucket_of_kw(r))] += float(r["cost"])
    for cid in auto_ids:
        x = cl.get(cid)
        if x and x["cost"] > 0:
            cb[(cs.meta[cid]["campaign_name"], "Auto")] += x["cost"]
    json.dump(wrap([{"campaignName": k[0], "bucket": k[1], "spd": round(v, 2)} for k, v in sorted(cb.items(), key=lambda x: -x[1])]),
              open(os.path.join(acct, "camp_bucket.json"), "w"))

    own = set()
    for w in ("P0L1", "L30", "P30"):
        own |= {k.lower() for k in (prod_window(raw, w) or {})}
    rx = lambda xs: "|".join(re.escape(x.lower()) for x in xs) or "(?!x)x"
    brand_re, comp_re = re.compile(rx(a.brand_terms)), re.compile(rx(a.competitor_terms))
    strat = collections.defaultdict(lambda: {"ids": set(), "v": [0.0] * 5})
    for r in (kL or {}).values():
        t = (r.get("keyword_text") or "").lower()
        mt = r["match_type"] if r["ad_type"] == "SP" else "SB"
        if mt == "TARGETING_EXPRESSION":
            m_ = re.search(r'asin(-expanded)?="?([a-z0-9]{10})', t)
            name = ("Brand Defense (own ASINs)" if m_.group(2) in own else "Competitor Conquest (ASINs)") if m_ else "Category Targeting"
        elif brand_re.search(t):
            name = "Branded Keywords"
        elif comp_re.search(t):
            name = "Competitor Keywords"
        else:
            name = "Generic Keywords"
        if not any(float(r.get(k) or 0) for k in MET):
            continue
        strat[name]["ids"].add(r["keyword_id"])
        for i, k in enumerate(MET):
            strat[name]["v"][i] += float(r.get(k) or 0)
    for cid in auto_ids:
        x = cl.get(cid)
        if x and any(x.values()):
            strat["Auto Discovery"]["ids"].add(cid)
            for i, k in enumerate(MET):
                strat["Auto Discovery"]["v"][i] += x[k]
    json.dump(wrap([{"strategy": k, "targets": len(v["ids"]), "spend": round(v["v"][0], 2), "sales": round(v["v"][1], 2), "orders": round(v["v"][2]),
                     "clicks": round(v["v"][3]), "impressions": round(v["v"][4])} for k, v in sorted(strat.items(), key=lambda x: -x[1]["v"][0])]),
              open(os.path.join(acct, "strategy.json"), "w"))

    tg = []
    for r in (kW or {}).values():
        if float(r.get("cost") or 0) <= 0 and float(r.get("clicks") or 0) <= 0:
            continue
        tg.append({"ad_type": r["ad_type"], "campaignName": r["campaign_name"], "adGroupName": r["ad_group_name"],
                   "ktype": r["match_type"] if r["ad_type"] == "SP" else "SB_" + r["match_type"], "target": r.get("keyword_text"),
                   "spd": round(float(r["cost"]), 2), "sls": round(float(r["attributed_sales"]), 2), "ord": round(float(r["attributed_conversions"])),
                   "clk": round(float(r["clicks"])), "imp": round(float(r["impressions"]))})
    tg.sort(key=lambda r: -r["spd"])
    json.dump(wrap(tg), open(os.path.join(acct, "targets.json"), "w"))

    # ---------- search terms (conversion-complete window) ----------
    per, full_sets = load_search_terms(raw)
    exact_kw = set()
    for kk in (kL, kP, kW):
        for r in (kk or {}).values():
            if r["ad_type"] == "SP" and r["match_type"] == "EXACT" and float(r.get("clicks") or 0) > 0:
                exact_kw.add((r.get("keyword_text") or "").strip().lower())
    st, unsplit = [], 0
    for t, known in per.items():
        single, total, src = solve_term(known)
        if total is None:
            continue
        if total["clicks"] <= 0 and total["cost"] <= 0:
            continue
        row = {"term": t, "cost": round(total["cost"], 2), "sales": round(total["attributed_sales"], 2), "orders": round(total["attributed_conversions"]),
               "clicks": round(total["clicks"]), "impressions": round(total["impressions"])}
        if not all(single.values()):
            unsplit += 1
        for typ, key in (("AUTO", "auto"), ("BROAD", "broad"), ("PHRASE", "phrase"), ("EXACT", "exact"), ("PT", "pt")):
            v = single[typ]
            row["cost_" + key] = round(v["cost"], 2) if v and v["cost"] else None
            row["orders_" + key] = round(v["attributed_conversions"]) if v and (v["cost"] or v["attributed_conversions"]) else None
        row["src_orders"] = round(src["attributed_conversions"]) if src else None
        row.update(campaigns=None, top_campaign="", exact_covered=1 if (t in exact_kw or (single["EXACT"] and single["EXACT"]["clicks"] > 0)) else 0)
        st.append(row)
    st.sort(key=lambda r: -r["cost"])
    if unsplit:
        notes.append(f"Match-type split of search terms is not available for {unsplit} of {len(st)} search terms (only the total was returned for them); their source shows as blank.")
    json.dump(wrap([{k: v for k, v in r.items() if k != "src_orders"} for r in st]), open(os.path.join(acct, "st_top.json"), "w"))

    # waste totals: term grain from search terms, target grain from keywords/targets (auto targets are not listed)
    tterm = [r for r in st]
    g = [(r["spd"], r["ord"], r["clk"]) for r in tg if r["ad_type"] == "SP"]
    wt = [{"grain": "term", "n_all": len(tterm), "spend_all": round(sum(r["cost"] for r in tterm), 2),
           "waste_longtail": round(sum(r["cost"] for r in tterm if r["orders"] == 0), 2), "n_longtail": sum(1 for r in tterm if r["orders"] == 0),
           "waste_actionable": round(sum(r["cost"] for r in tterm if r["orders"] == 0 and r["clicks"] >= 5), 2),
           "n_actionable": sum(1 for r in tterm if r["orders"] == 0 and r["clicks"] >= 5)},
          {"grain": "target", "n_all": len(g), "spend_all": round(sum(x[0] for x in g), 2),
           "waste_longtail": round(sum(x[0] for x in g if x[1] == 0), 2), "n_longtail": sum(1 for x in g if x[1] == 0),
           "waste_actionable": round(sum(x[0] for x in g if x[1] == 0 and (x[2] >= 5 or x[0] >= 5)), 2),
           "n_actionable": sum(1 for x in g if x[1] == 0 and (x[2] >= 5 or x[0] >= 5))}]
    json.dump(wrap(wt), open(os.path.join(acct, "waste_totals.json"), "w"))

    # bulk harvest (no ad-group grain in MerchantSpring search terms: g/c empty)
    bh = []
    for r in st:
        if r["orders"] < 2:
            continue
        known = [r.get("orders_" + k) for k in ("auto", "broad", "phrase")]
        o_src = sum(x or 0 for x in known) or (r.get("src_orders") or 0)
        bh.append({"t": r["term"], "sp": r["cost"], "sl": r["sales"], "o": r["orders"], "k": r["clicks"], "o_src": o_src,
                   "o_ex": r.get("orders_exact") or 0, "g": None, "c": None})
    bh.sort(key=lambda x: -x["sl"])
    json.dump(wrap(bh), open(os.path.join(acct, "bk_harvest.json"), "w"))
    json.dump(wrap([]), open(os.path.join(acct, "bk_neg.json"), "w"))

    # ---------- products ----------
    pL, pP, p60 = prod_window(raw, "L30") or {}, prod_window(raw, "P30") or {}, prod_window(raw, "P0L1")
    prods = []
    for k in set(pL) | set(pP):
        x, y = pL.get(k, {}), pP.get(k, {})
        f = lambda d, m: round(float(d.get(m) or 0), 2)
        if f(x, "cost") + f(y, "cost") <= 0:
            continue
        prods.append({"asin": k, "spd_p30": f(y, "cost"), "sls_p30": f(y, "attributed_sales"), "clk_p30": f(y, "clicks"), "ord_p30": f(y, "attributed_conversions"),
                      "spd_l30": f(x, "cost"), "sls_l30": f(x, "attributed_sales"), "clk_l30": f(x, "clicks"), "ord_l30": f(x, "attributed_conversions")})
    prods.sort(key=lambda r: -r["spd_l30"])
    json.dump(wrap(prods), open(os.path.join(acct, "products.json"), "w"))
    pads = [{"c": None, "g": None, "a": k, "sku": None, "sp": round(float(r.get("cost") or 0), 2), "sl": round(float(r.get("attributed_sales") or 0), 2),
             "o": round(float(r.get("attributed_conversions") or 0)), "ld": iso(L1)} for k, r in (p60 or {}).items() if float(r.get("cost") or 0) > 0]
    json.dump(wrap(pads), open(os.path.join(acct, "bk_pads.json"), "w"))

    # ---------- reconciliation printout ----------
    spL = sum(r["spd_l30"] for r in camps if r["ad_type"] == "SP")
    print("SP spend L30 campaigns", round(spL, 2), "| alloc L30", round(sum(r["spd"] for r in alloc if r["win"] == "L30"), 2),
          "| strategy (SP+SB kw + auto)", round(sum(v["v"][0] for v in strat.values()), 2), "| products L30", round(sum(r["spd_l30"] for r in prods), 2))
    print("search terms lag", len(st), "spend", round(sum(r["cost"] for r in st), 2), "| targets", len(tg), "| harvest cands", len(bh))
    print("daily rows", len(daily), "segments", len(seg_log), "first range", cs.first())
    json.dump({"notes": notes, "segments": seg_log, "ads_first_date": iso(cs.first()) if cs.first() else None},
              open(os.path.join(acct, "ms_adapter_log.json"), "w"), indent=1)
    return notes


# ------------------------------------------------------------------ post steps
def post_compute(a):
    p = os.path.join(a.acct, "findings.json"); f = json.load(open(p))
    f["weekly"] = []                                # MerchantSpring returns window totals, not days: no weekly view
    f["meta"]["ms_unavailable"] = sorted(set(f["meta"].get("ms_unavailable", []) + ["weekly", "placements", "budgets"]))
    f["meta"]["currency"] = a.currency
    for al in f["alerts"]:
        if al["area"] == "Data" and "no spend since" in al["text"]:
            at = al["text"].split(":")[0]
            al["text"] = f"{at}: no spend in the last 30 days (spent in the prior 30 days)."
    sym = SYM.get(a.currency, a.currency + " ")
    for al in f["alerts"]:
        al["text"] = re.sub(r"\$(?=[\d\-])", sym, al["text"])
    f["meta"]["notes"] = [re.sub(r"\$(?=[\d\-])", sym, n) for n in f["meta"]["notes"]]
    json.dump(f, open(p, "w"), indent=1, default=float)
    print("post-compute:", len(f["alerts"]), "alerts")


def post_bulk(a):
    p = os.path.join(a.acct, "bulk.json"); b = json.load(open(p))
    b["live_state"] = "report data only (no live campaign list)"
    b["negatives"]["rule"] = ("Not available for this marketplace: the ads source returns search terms summed across campaigns and ad groups, "
                              "so negative rows cannot be placed in the ad groups where a term spent. " + b["negatives"]["rule"])
    b["budgets"]["rule"] = ("Not available for this marketplace: Amazon budget recommendations (time in budget, suggested budget) are not in the ads source. "
                            + b["budgets"]["rule"])
    b["harvest"]["rule"] += " Source ad groups are not available for this marketplace, so terms without a Brand Analytics top ASIN or product name are listed, not filed."
    b["products"]["rule"] += " Ad spend per ASIN comes from the advertised product report (no ad-group grain for this marketplace)."
    if not any((r.get("ktype") == "TARGETING_EXPRESSION_PREDEFINED") for r in json.load(open(os.path.join(a.acct, "targets.json")))["data"]):
        b["products"]["rule"] += f" Auto-target rows are not in the ads source, so the default bid is the fixed fallback ({b['products'].get('auto_bid')}), not a median Auto CPC."
    for x in b["harvest"].get("excluded", []):
        if x.get("reason") in ("source ad group holds several ASINs", "no product ad found"):
            x["reason"] = "no Brand Analytics top ASIN or product name; source ad group not available for this marketplace"
    sym = SYM.get(a.currency, a.currency + " ")
    for k in ("negatives", "budgets", "harvest", "sqp_harvest", "products"):
        if k in b and "rule" in b[k]:
            b[k]["rule"] = re.sub(r"\$(?=[\d\-])", sym, b[k]["rule"])
    json.dump(b, open(p, "w"), indent=1, default=float)
    print("post-bulk: files", b["files"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["convert", "postcompute", "postbulk"]); ap.add_argument("acct")
    ap.add_argument("--run-date"); ap.add_argument("--currency", default="USD")
    ap.add_argument("--brand-terms", default=""); ap.add_argument("--competitor-terms", default="")
    a = ap.parse_args()
    a.brand_terms = [x.strip() for x in a.brand_terms.split(",") if x.strip()]
    a.competitor_terms = [x.strip() for x in a.competitor_terms.split(",") if x.strip()]
    {"convert": convert, "postcompute": post_compute, "postbulk": post_bulk}[a.cmd](a)
