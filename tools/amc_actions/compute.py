#!/usr/bin/env python3
"""Pack CSVs (A, B, optional C) for one account -> actions.json for build_amc_actions.py.

Every finding carries observation / diagnosis / recommendation text written from rules,
plus the tables the page shows. Rules are the ones in the AMC Query Library notebooks.

Usage: python3 compute.py <run_folder>   (folder holds meta.json, packA.csv, packB.csv[, packC.csv], names.json)
"""
import csv, json, os, re, sys, statistics as st

AD = {"sponsored_products": "SP", "sponsored_brands": "SB", "sponsored_display": "SD"}


def f(x):
    try:
        return float(x) if x not in ("", None) else None
    except ValueError:
        return None


def z(x):
    return f(x) or 0.0


def money(v, d=0):
    return "—" if v is None else (f"${v:,.{d}f}")


def pct(v, d=0):
    return "—" if v is None else f"{v*100:.{d}f}%"


def num(v):
    return "—" if v is None else f"{v:,.0f}"


def load(path):
    if not os.path.exists(path):
        return []
    rows = []
    for r in csv.DictReader(open(path)):
        rows.append({"r": r["report"], "v": r["view_level"], "d1": r["dim_1"], "d2": r["dim_2"],
                     "m": [f(r[f"m{i}"]) for i in range(1, 11)]})
    return rows


def pick(rows, rep, lvl=None):
    return [x for x in rows if x["r"] == rep and (lvl is None or x["v"] == lvl)]


def short(label, n=34):
    t = label.split(" (")[0]
    if len(t) > n:
        t = t[:n].rsplit(" ", 1)[0]
    while t.split(" ")[-1].lower() in ("by", "for", "with", "and", "of", "-", "|", ","):
        t = t.rsplit(" ", 1)[0]
    return t


def nm(names, a):
    n = re.sub(r"\s*\(.*?\)", "", names.get(a, "")).strip()
    return f"{n} ({a})" if n else a


# ------------------------------------------------------------------ 09 funnel --
def r09(rows, names, win):
    pools = {x["d1"]: x["m"] for x in pick(rows, "09", "pool") if x["d1"]}
    stage = {x["d1"]: x["m"] for x in pick(rows, "09", "stage")}
    asins = [x for x in pick(rows, "09", "asin") if x["d1"] and x["d1"] != "zz_other_asins"]
    if not stage:
        return None
    dpv, atc, buy = (stage.get(k, [0] * 10)[0] or 0 for k in ("1_detail_page_view", "2_add_to_cart", "3_purchase"))
    cart = (pools.get("2_cart_no_purchase") or [0] * 10)
    cart_n, cart_spend = cart[0] or 0, cart[5] or 0
    tot_spend = sum((m[5] or 0) for m in pools.values())
    view_spend = (pools.get("4_viewed_only") or [0] * 10)[5] or 0
    atc_buy = (stage.get("2_add_to_cart") or [0] * 10)[4] or 0
    conv = atc_buy / atc if atc else None
    est60 = cart_n * 60 / win["a_days"]
    leaks = [a for a in asins if (a["m"][3] or 0) >= 100 and (a["m"][4] or 0) == 0]
    top_left = sorted(asins, key=lambda a: -(a["m"][6] or 0))[:8]
    obs = (f"{num(dpv)} shoppers viewed a product page, {num(atc)} added to cart, {num(buy)} bought ({win['a']}). "
           f"{num(cart_n)} carted without buying ({money(cart_spend)} of ad spend already on them); "
           f"viewed-only shoppers took {pct(view_spend / tot_spend if tot_spend else None)} of the spend in this funnel.")
    diag = (f"Cart-to-purchase {pct(conv)}. A 60-day cart audience would hold about {num(est60)} shoppers "
            + ("— above the 2,000 minimum." if est60 >= 2000 else "— under the 2,000 minimum for an AMC audience."))
    if leaks:
        diag += " " + ", ".join(nm(names, a["d1"]) for a in leaks[:3]) + " had 100+ carts and zero purchases."
    rec = []
    if leaks:
        rec.append("Check the zero-purchase ASIN listing first (buyable, suppressed, variation, price).")
    if est60 >= 2000:
        rec.append("Build the cart-no-purchase audience on a 60-day window and use it in Sponsored Display (or as an SP audience bid boost).")
    elif cart_n >= 2000:
        rec.append("Build the cart audience on a 90-day window.")
    else:
        rec.append("Cart pool too small for an AMC audience; use Sponsored Display's own views/cart remarketing instead.")
    if conv is not None and conv < 0.5:
        rec.append("Under half of carts convert: review price, coupon and delivery promise on the top carted ASINs.")
    return {"key": "funnel", "title": "Funnel and retargeting pools", "o": obs, "d": diag, "r": " ".join(rec),
            "kpi": [("Product-page shoppers", num(dpv)), ("Added to cart", num(atc)), ("Bought", num(buy)),
                    ("Cart, no purchase", num(cart_n))],
            "pools": [[k.split("_", 1)[1].replace("_", " "), num(m[0]), num(m[1]), money(m[5]), money(m[6])]
                      for k, m in sorted(pools.items())],
            "asins": [[nm(names, a["d1"]), num(a["m"][2]), num(a["m"][3]), num(a["m"][4]), num(a["m"][6]),
                       pct((a["m"][4] or 0) / a["m"][3] if a["m"][3] else None)] for a in top_left],
            "metric": {"cart_pool": cart_n, "cart_60d_est": est60, "leaks": [a["d1"] for a in leaks]}}


# ------------------------------------------------------------- 15 attribution --
def r15(rows, win, cart_ok=True):
    spend = {AD.get(x["d1"], x["d1"]): x["m"][3] or 0 for x in pick(rows, "15", "spend") if x["d1"]}
    mod = {}
    for x in pick(rows, "15", "model"):
        if x["d2"]:
            mod.setdefault(x["d1"], {})[AD.get(x["d2"], x["d2"])] = x["m"]
    ads = [a for a in ("SP", "SB", "SD") if a in spend and spend[a] > 0]
    if len(ads) < 2 or "last_click" not in mod:
        return {"key": "attribution", "title": "Credit by ad type", "o": "Only one ad type ran in the window.",
                "d": "No split to decide.", "r": "No action from this report.", "table": [], "single": True}
    tab = []
    for a in ads:
        lc = (mod.get("last_click", {}).get(a) or [0, 0])[1] or 0
        ft = (mod.get("first_touch", {}).get(a) or [0, 0])[1] or 0
        li = (mod.get("linear", {}).get(a) or [0, 0])[1] or 0
        tab.append({"ad": a, "spend": spend[a], "lc": lc, "ft": ft, "li": li,
                    "c_lc": spend[a] / lc if lc else None, "c_li": spend[a] / li if li else None})
    tot = sum(t["spend"] for t in tab)
    # a budget shift only makes sense for a minority ad type (under 30% of spend)
    openers = sorted([t for t in tab if t["lc"] and t["ft"] / t["lc"] >= 3 and tot and t["spend"] / tot < 0.30],
                     key=lambda t: -(t["ft"] / t["lc"]))
    cheapest = min([t for t in tab if t["c_li"]], key=lambda t: t["c_li"], default=None)
    obs = "; ".join(f"{t['ad']}: {money(t['spend'])} spend, {num(t['lc'])} buyers on last click vs {num(t['ft'])} on first touch "
                    f"({money(t['c_li'], 2)} per buyer, linear)" for t in tab) + f" ({win['a']})."
    if openers:
        o = openers[0]
        diag = (f"{o['ad']} gets {o['ft']/o['lc']:.0f}x more credit when it opens the journey than the console's last click gives it. "
                f"It is {pct(o['spend']/tot)} of Sponsored Ads spend.")
        rec = (f"Test +25% budget on {o['ad']} for 4 weeks ({'pair it with the cart audience' if cart_ok else 'pair it with Sponsored Display views remarketing'}) and judge it on linear cost per buyer, not console ROAS.")
    else:
        diag = "Credit barely moves between models: each ad type mostly closes its own journeys."
        rec = "Keep budgets on last-click ROAS; no reallocation from this report."
    if cheapest and not openers:
        rec += f" Cheapest per buyer (linear): {cheapest['ad']} at {money(cheapest['c_li'], 2)}."
    return {"key": "attribution", "title": "Credit by ad type", "o": obs, "d": diag, "r": rec,
            "table": [[t["ad"], money(t["spend"]), pct(t["spend"] / tot), num(t["lc"]), num(t["ft"]), num(t["li"]),
                       money(t["c_lc"], 2), money(t["c_li"], 2)] for t in tab]}


# ------------------------------------------------------------ 23 brand assist --
def r23(rows, win):
    j = {x["d1"]: x["m"] for x in pick(rows, "23", "journey") if x["d1"]}
    jn = {(x["d1"], x["d2"]): x["m"] for x in pick(rows, "23", "journey_ntb") if x["d1"]}
    if not j:
        return None
    g = lambda k, i=0: (j.get(k) or [0] * 10)[i] or 0
    bo, gtb, go = g("1_brand_only"), g("3_generic_then_brand"), g("2_generic_only")
    bo_ntb = (jn.get(("1_brand_only", "ntb")) or [None])[0]
    bo_bs = g("1_brand_only", 1)
    share = gtb / (bo + gtb) if (bo + gtb) else None
    obs = (f"No buyer clicked a branded term; {num(go)} clicked generic terms only ({win['a']})." if not (bo + gtb) else
           f"{num(bo)} buyers clicked only branded terms ({(num(bo_ntb) + ' new-to-brand') if bo_ntb is not None else 'new-to-brand split withheld by AMC'}; {pct(bo_bs / bo if bo else None)} of them also searched the brand). "
           f"{num(gtb)} clicked a generic term first, then a branded one. {num(go)} clicked generic terms only ({win['a']}).")
    if bo + gtb < 150:
        diag, rec = ("Branded click volume is too small to read.",
                     "No branded test; check the brand term list if the account has meaningful brand search.")
    elif share < 0.10:
        diag = (f"Only {pct(share, 1)} of branded-click buyers came through a generic click first: generic ads are not feeding branded search, "
                "and branded new-to-brand buyers mostly already knew the brand.")
        rec = "Run a 2–4 week bid-down test (−15–25%) on the top branded exact terms and watch branded organic sales; judge generic terms on their own NTB cost."
    elif share >= 0.25:
        diag = f"{pct(share)} of branded-click buyers started on a generic click: generic ads open branded journeys."
        rec = "Protect generic keywords from ACOS-only cuts; their value shows up later on branded terms."
    else:
        diag = f"{pct(share)} of branded-click buyers started on a generic click: some feed, not dominant."
        rec = "No branded test yet; re-read next month."
    return {"key": "brand", "title": "Branded search assist", "o": obs, "d": diag, "r": rec,
            "table": [[k.split("_", 1)[1].replace("_", " "), num(m[0]), num((jn.get((k, "ntb")) or [None])[0]), num(m[1]), money(m[2]),
                       money(m[3]), money(m[4])] for k, m in sorted(j.items())], "metric": {"gtb_share": share}}


# --------------------------------------------------------------- 24 NTB terms --
def r24(rows, patterns, win):
    t = [x for x in pick(rows, "24", "term") if x["d1"] and x["d1"] != "zz_long_tail"]
    lt = [x for x in pick(rows, "24", "term") if x["d1"] == "zz_long_tail"]
    if not t:
        return None
    rx = re.compile("|".join(re.escape(p.lower()) for p in patterns)) if patterns else None
    merged = {}
    for x in t:
        k = (x["d1"], x["d2"] or "")
        if k in merged:
            merged[k]["m"] = [(a or 0) + (b or 0) for a, b in zip(merged[k]["m"], x["m"])]
        else:
            merged[k] = {"d1": x["d1"], "d2": x["d2"] or "", "m": list(x["m"])}
    t = list(merged.values())
    out = []
    for x in t:
        m = x["m"]; b, nb, spend = m[0] or 0, m[1] or 0, m[7] or 0
        cls = "ASIN" if re.fullmatch(r"b0[a-z0-9]{8}", x["d1"]) else ("Branded" if rx and rx.search(x["d1"]) else "Generic")
        out.append({"term": x["d1"], "ad": AD.get(x["d2"], x["d2"] or "all ad types"), "cls": cls, "b": b, "nb": nb, "spend": spend,
                    "sales": m[4] or 0, "cpn": spend / nb if nb else None, "share": nb / b if b else None})
    gen = [o["cpn"] for o in out if o["cls"] == "Generic" and o["cpn"]]
    allc = [o["cpn"] for o in out if o["cpn"]]
    med = st.median(allc) if allc else None
    gmed = st.median(gen) if gen else med
    brc = [o["cpn"] for o in out if o["cls"] == "Branded" and o["cpn"]]
    bmed = st.median(brc) if brc else None
    spends = sorted(o["spend"] for o in out)
    q3 = spends[int(len(spends) * 0.75)] if spends else 0
    for o in out:
        a = "WATCH"
        if o["cls"] == "Generic" and o["b"] >= 25 and o["cpn"] and med and o["cpn"] < med:
            a = "HARVEST"
        elif o["cls"] == "Branded" and o["spend"] >= q3 and ((o["share"] is not None and o["share"] < 0.35)
                                                          or (o["cpn"] and bmed and o["cpn"] >= 2 * bmed)):
            a = "BID DOWN"
        elif o["cls"] == "Generic" and o["cpn"] and med and o["cpn"] >= 2 * med:
            a = "LOWER BID"
        o["action"] = a
    by = lambda a: [o for o in out if o["action"] == a]
    br = [o for o in out if o["cls"] == "Branded"]
    gn = [o for o in out if o["cls"] == "Generic"]
    cp = lambda L: (sum(o["spend"] for o in L) / sum(o["nb"] for o in L)) if sum(o["nb"] for o in L) else None
    obs = (f"{len(out)} named terms (25+ buyers) and a long tail of {num(sum((x['m'][0] or 0) for x in lt))} buyers ({win['a']}). "
           f"Cost per new-to-brand buyer: branded {money(cp(br))}, generic {money(cp(gn))}; median term {money(med)}.")
    worst = sorted(by("BID DOWN"), key=lambda o: -o["spend"])
    diag = (f"{len(by('BID DOWN'))} branded terms spend in the top quartile with under 35% new-to-brand buyers or 2x the branded cost per new customer"
            + (f" (largest: '{worst[0]['term']}' {money(worst[0]['spend'])}, {pct(worst[0]['share'])} NTB)" if worst else "")
            + f"; {len(by('HARVEST'))} generic terms beat the median NTB cost; {len(by('LOWER BID'))} generic terms cost 2x+ the median.")
    rec = []
    if by("HARVEST"):
        rec.append("Harvest to exact: " + ", ".join(list(dict.fromkeys(f"'{o['term']}'" for o in sorted(by('HARVEST'), key=lambda o: o['cpn'])))[:5]) + ".")
    if worst:
        rec.append("Bid down 15–25%: " + ", ".join(f"'{o['term']}' ({o['ad']})" for o in worst[:4]) + ".")
    if by("LOWER BID"):
        rec.append("Lower bids: " + ", ".join(f"'{o['term']}' ({o['ad']})" for o in sorted(by('LOWER BID'), key=lambda o: -o['spend'])[:4]) + ".")
    if not rec:
        rec.append("No term crosses an action rule this window.")
    order = {"BID DOWN": 0, "HARVEST": 1, "LOWER BID": 2, "WATCH": 3}
    out.sort(key=lambda o: (order[o["action"]], -o["spend"]))
    return {"key": "terms", "title": "New-to-brand term actions", "o": obs, "d": diag, "r": " ".join(rec),
            "table": [[o["action"], o["term"], o["ad"], o["cls"], num(o["b"]), num(o["nb"]), pct(o["share"]), money(o["spend"]),
                       money(o["cpn"])] for o in out[:30]],
            "bulk": [o for o in out if o["action"] != "WATCH"]}


# --------------------------------------------------------------- 10 dayparting --
def r10(rows, win):
    sp = {(x["d1"], x["d2"]): x["m"] for x in pick(rows, "10", "band_spend") if x["d2"]}
    sl = {(x["d1"], x["d2"]): x["m"] for x in pick(rows, "10", "band_sales") if x["d2"]}
    if not sp:
        return None
    res, flags = [], []
    for ad in ("sponsored_products", "sponsored_brands", "sponsored_display"):
        bands = sorted(k[1] for k in sp if k[0] == ad)
        both = [b for b in bands if (ad, b) in sl and sl[(ad, b)][6]]
        if not both:
            continue
        S = sum(sp[(ad, b)][3] or 0 for b in both); L = sum(sl[(ad, b)][6] or 0 for b in both)
        avg = S / L if L else None
        tot_sp = sum(sp[(ad, b)][3] or 0 for b in bands)
        for b in bands:
            s = sp[(ad, b)][3] or 0; l = sl.get((ad, b), [None] * 10)[6]
            ac = s / l if l else None
            ratio = ac / avg if (ac and avg) else None
            res.append([AD[ad], b[2:].replace("_", ":00–") + ":59", money(s), pct(s / tot_sp if tot_sp else None), money(l), pct(ac), f"{ratio:.2f}x" if ratio else "—"])
            if ratio and ratio >= 1.3 and tot_sp and s / tot_sp >= 0.05:
                flags.append((AD[ad], b, s, ac, avg, ratio, s / tot_sp))
    if not res:
        return None
    if flags:
        txt = "; ".join(f"{a} {b[2:].replace('_', ':00–')}:59 at {pct(ac)} ACOS vs {pct(avg)} ({r:.2f}x, {pct(sh)} of {a} spend)" for a, b, s, ac, avg, r, sh in flags)
        obs = f"Hour bands well above their ad type's ACOS: {txt} ({win['a']})."
        diag = "Those hours convert worse at the same bids; spread across days of the week is small."
        rec = "Dayparting rule: " + "; ".join(f"{a} {b[2:].replace('_', ':00–')}:59 bid {'−25–40%' if r >= 1.5 else '−15–25%'}" for a, b, s, ac, avg, r, sh in flags) + ". Re-read after the next 60-day window."
    else:
        obs = f"No 4-hour band runs 1.3x+ its ad type's ACOS with a meaningful share of spend ({win['a']})."
        diag = "Conversion is even across the day."
        rec = "No dayparting change."
    return {"key": "daypart", "title": "Dayparting", "o": obs, "d": diag, "r": rec, "table": res}


# ----------------------------------------------------------- 17 replenishment --
GAPS = ["1_00_20d", "2_21_30d", "3_31_45d", "4_46_60d", "5_61_90d", "6_91_180d", "7_181d_plus"]


def r17(rows, names, win):
    asin = {(x["d1"], x["d2"]): x["m"] for x in pick(rows, "17", "asin") if x["d1"]}
    gap = {}
    for x in pick(rows, "17", "gap"):
        if x["d1"] and x["d2"]:
            seg, b = x["d2"].split(" | ")
            gap.setdefault((x["d1"], seg), {})[b] = x["m"][1] or 0
    lap = {}
    for x in pick(rows, "17", "lapsed"):
        if x["d1"] and x["d2"]:
            seg, b = x["d2"].split(" | ")
            lap.setdefault((x["d1"], seg), {})[b] = x["m"][0] or 0
    tops = sorted([k for k in asin if k[1] == "non_sns" and k[0] != "zz_other_asins"], key=lambda k: -(asin[k][0] or 0))[:8]
    if not tops:
        return None
    tab, pool, repl = [], 0, []
    for k in tops:
        c, r = asin[k][0] or 0, asin[k][1] or 0
        g = gap.get(k, {}); tot = sum(g.values()); cum, med = 0, None
        for b in GAPS:
            cum += g.get(b, 0)
            if tot and cum / tot >= 0.5:
                med = b; break
        l = lap.get(k, {})
        past = l.get("3_61_90d", 0) + l.get("4_91_180d", 0) + (l.get("2_31_60d", 0) if med in GAPS[:3] else 0) * 0.5
        share = r / c if c else 0
        if share >= 0.2:
            repl.append(k[0]); pool += past
        tab.append([nm(names, k[0]), num(c), pct(share), (med or "—")[2:].replace("_", "–"), num(l.get("2_31_60d")),
                    num(l.get("3_61_90d")), num(l.get("4_91_180d")), num(l.get("5_181d_plus"))])
    sns = sum((m[0] or 0) for k, m in asin.items() if k[1] == "sns")
    shorts = [short(t[0]) for t in tab[:4]]
    lab = [f"{sname} ({k[0][-4:]})" if shorts.count(sname) > 1 else sname for sname, k in zip(shorts, tops[:4])]
    obs = (f"Top ASINs by buyers ({win['b']}): repeat share (non-SnS) "
           + ", ".join(f"{l} {t[2]}" for l, t in zip(lab, tab[:4])) + f". Subscribe & Save buyers: {num(sns)}.")
    if repl:
        diag = (f"{len(repl)} ASIN(s) behave as replenishment products (20%+ repeat). About {num(pool)} one-time buyers are now past "
                "the typical reorder gap.")
        rec = ("Build a lapsed one-time-buyer audience (no SnS, last order past the median gap) on those ASINs."
               if pool >= 2000 else "Lapsed pool under 2,000: fold these ASINs together or wait for more volume before building the audience.")
    else:
        diag = "No top ASIN repeats at 20%+: the catalogue is mostly one-time purchases in AMC's view."
        rec = "No replenishment audience; acquisition economics drive this account."
    return {"key": "repeat", "title": "Repurchase timing and lapsed buyers", "o": obs, "d": diag, "r": rec, "table": tab,
            "metric": {"lapsed_pool": pool, "asins": repl}}


# ----------------------------------------------------------------- 18 cohorts --
def r18(rows, win):
    cm = [x for x in pick(rows, "18", "cohort_month") if x["d1"]]
    co = {x["d1"]: x["m"] for x in pick(rows, "18", "cohort") if x["d1"]}
    if not co:
        return None
    def rate(rowsel, idx, mind):
        c = sum((x["m"][0] or 0) for x in rowsel if (x["m"][1] or 0) >= mind)
        r = sum((x["m"][idx] or 0) for x in rowsel if (x["m"][1] or 0) >= mind)
        return r / c if c else None
    base = [x for x in cm if x["d2"] == "baseline"]
    tab, cmp = [], []
    for ev in ("bfcm_2025", "prime_day_2026", "pbdd_2026", "bfcm_2026"):
        m = co.get(ev)
        if not m or not m[0]:
            continue
        days = m[1] or 0
        h, idx = (90, 5) if days >= 90 else ((60, 4) if days >= 60 else ((30, 3) if days >= 30 else (None, None)))
        er = (m[idx] or 0) / m[0] if idx else None
        br = rate(base, idx, h) if idx else None
        tab.append([ev.replace("_", " ").upper().replace("PBDD", "Prime Big Deal Days").replace("BFCM", "BFCM").replace("PRIME DAY", "Prime Day"),
                    num(m[0]), money(m[2], 2), f"{h} days" if h else "too recent", pct(er, 1), pct(br, 1),
                    f"{er/br:.2f}x" if (er is not None and br) else "—"])
        if er is not None and br and m[0] >= 200:   # under 200 customers one or two repeaters swing the rate
            cmp.append((ev, er / br, m[0]))
    bm = co.get("baseline") or [0] * 10
    obs = (f"New-to-brand cohorts ({win['b']}): " + "; ".join(f"{t[0]} {t[1]} customers, {t[3]} repeat {t[4]} vs baseline {t[5]}" for t in tab if t[4] != "—") + ".")
    recent = co.get("bfcm_2026")
    if cmp:
        avg = sum(c[1] for c in cmp) / len(cmp)
        diag = (f"Event-acquired customers repeat at {avg:.2f}x the normal-day rate"
                + (" — worth less than a normal-day new customer." if avg < 0.85 else (" — worth more than a normal-day new customer." if avg > 1.15 else " — about the same as normal-day customers.")))
        rec = ("Do not chase event new-to-brand at normal NTB cost" if avg < 0.85 else "Event acquisition holds its value")
        rec += "; " if recent else "."
        rec += ("BFCM 2026 cohort is " + num(recent[0]) + " customers: " + ("build the post-event audience ~3 weeks after the event." if recent[0] >= 2000 else "too small for its own audience (2,000 minimum).")) if recent else ""
    elif not tab:
        b90 = (bm[5] or 0) / bm[0] if bm[0] else None
        obs = (f"New-to-brand cohorts ({win['b']}): only the normal-day cohort clears AMC's privacy floor "
               f"({num(bm[0])} customers, {pct(b90, 1)} repeat within 90 days); each event cohort is under ~100 customers and withheld.")
        diag = "Events bring too few new customers here to read their repeat value."
        rec = "No event-specific action; hold event new-to-brand to the normal cost per new customer."
    else:
        diag, rec = "Event cohorts too small or too recent to compare.", "Re-read after 90 days of follow-up."
    return {"key": "events", "title": "Event cohorts", "o": obs, "d": diag, "r": rec, "table": tab}


# --------------------------------------------------------------- 11 next basket --
def r11(rows, names, win):
    base = {x["d1"]: x["m"][0] or 0 for x in pick(rows, "11", "asin") if x["d1"]}
    nx = [x for x in pick(rows, "11", "next_asin") if x["d1"] and x["d2"]]
    sb = [x for x in pick(rows, "11", "same_basket") if x["d1"] and x["d2"]]
    if not base:
        return None
    tot = sum(base.values())
    pairs = []
    for x in nx:
        c = x["m"][0] or 0; a = base.get(x["d1"])
        if a:
            pairs.append((x["d1"], x["d2"], c, c / a, x["m"][3]))
    pairs.sort(key=lambda p: -p[2])
    good = [p for p in pairs if p[3] >= 0.05 and p[2] >= 100]
    n_pair_buyers = sum(p[2] for p in pairs)
    obs = (f"{num(tot)} ASIN buyers across {len(base)} ASINs ({win['b']}). Top follow-on purchases: "
           + "; ".join(f"{nm(names, a)} → {nm(names, b)} {num(c)} ({pct(r, 1)} of A's buyers)" for a, b, c, r, d in pairs[:3]) + ".")
    if good:
        diag = f"{len(good)} pair(s) attach at 5%+ with 100+ customers: a real cross-sell path."
        rec = "Sponsored Display product targeting: " + "; ".join(f"{nm(names, b)} ad on the {nm(names, a)} page" for a, b, c, r, d in good[:3]) + "."
    else:
        diag = "Follow-on purchases are thin (no pair at 5%+ attach with 100+ customers): buyers mostly buy one product."
        rec = "Cross-sell is low priority for this account."
    return {"key": "basket", "title": "Next purchase and cross-sell", "o": obs, "d": diag, "r": rec,
            "table": [[nm(names, a), nm(names, b), num(c), pct(r, 1), f"{d:.0f}" if d else "—"] for a, b, c, r, d in pairs[:12]],
            "same": [[nm(names, x["d1"]), nm(names, x["d2"]), num(x["m"][0])] for x in sorted(sb, key=lambda x: -(x["m"][0] or 0))[:8]]}


# ------------------------------------------------------------ 13 / 14 paid --
def r13(rows, win):
    mo = [x for x in pick(rows, "13", "month")]
    if not mo:
        return None
    by = {}
    for x in mo:
        if not x["d1"]:
            continue
        by.setdefault(x["d1"], {})[x["d2"]] = x["m"]
    # keep complete months with spend (the window end bleeds a few hours into the next month)
    months = [m for m in sorted(by) if ((by[m].get("ad-exposed") or [0] * 4)[3] or 0) > 0]
    big = sorted(((by[m].get("ad-exposed") or [0] * 4)[2] or 0) for m in months)
    if big:
        floor = big[len(big) // 2] * 0.1
        months = [m for m in months if ((by[m].get("ad-exposed") or [0] * 4)[2] or 0) >= floor]
    tab = []
    for m in months:
        e = (by[m].get("ad-exposed") or [0] * 10); n = (by[m].get("non-ad-exposed") or [None] * 10)
        es, ns = e[2] or 0, n[2]
        share = (ns / (es + ns)) if ns is not None and (es + ns) else None
        tab.append([f"{m[:4]}-{m[4:]}", money(e[3]), money(es), money(ns), pct(share, 1)])
    shares = [(m, by[m]['non-ad-exposed'][2], (by[m].get('ad-exposed') or [0, 0, 0])[2], (by[m].get('ad-exposed') or [0] * 4)[3])
              for m in months if by[m].get('non-ad-exposed')]   # months where AMC withheld the organic row are left out
    if not shares:
        return None
    lo = min(shares, key=lambda s: s[3] or 0); hi = max(shares, key=lambda s: s[3] or 0)
    sh = lambda s: (s[1] or 0) / ((s[1] or 0) + (s[2] or 0)) if ((s[1] or 0) + (s[2] or 0)) else None
    obs = (f"Lowest-spend month {lo[0][:4]}-{lo[0][4:]} ({money(lo[3])}): {pct(sh(lo), 1)} of sales had no ad exposure. "
           f"Highest-spend month {hi[0][:4]}-{hi[0][4:]} ({money(hi[3])}): {pct(sh(hi), 1)}.")
    hs = sh(hi)
    if hs is not None and hs >= 0.15:
        diag = (f"Even in the highest-spend month {pct(hs)} of sales had no ad exposure, and the share rises when spend drops: "
                "the brand has organic demand that console ROAS partly credits to ads. Exposure is not causation.")
    elif sh(lo) is not None and hs is not None and sh(lo) - hs >= 0.10:
        diag = (f"Organic share drops from {pct(sh(lo))} at low spend to {pct(hs)} at peak: at scale ads reach shoppers who were "
                "already coming, so part of peak-season ad sales would have happened anyway. Exposure is not causation.")
    else:
        diag = "At scale, ads reach almost every buyer, including shoppers who were already coming. Exposure is not causation."
    rec = "Use the next low season to hold branded spend down 2–3 weeks and watch total sales against the ad-exposed share."
    return {"key": "organic", "title": "Organic vs ad-exposed sales (paid dataset)", "o": obs, "d": diag, "r": rec, "table": tab}


def r14(rows, win):
    acc = [x for x in pick(rows, "14", "account")]
    if not acc:
        return None
    m = acc[0]["m"]
    cust, rep, sales, s30, s90, s180, s365, spend, ntb = m[0], m[1], m[3], m[4], m[5], m[6], m[7], m[8], m[9]
    cac = spend / ntb if (spend and ntb) else None
    fo = s30 / cust if cust else None
    later = ((s90 or 0) + (s180 or 0) + (s365 or 0)) / s30 if s30 else None
    obs = (f"{num(cust)} customers, {pct(rep / cust if cust else None, 1)} bought again ({win['c']}). First 30 days carry "
           f"{pct(s30 / sales if sales else None)} of their value; days 31–365 add another {pct(later, 1)} on top of the first-30-day spend. Sponsored Ads cost per attributed new customer {money(cac, 2)} "
           f"vs first-order value {money(fo, 2)}.")
    if later is not None and later < 0.1:
        diag = "One-purchase product: payback happens on the first order and repeat adds little."
        rec = "Manage on first-order ACOS / TACoS; no LTV premium on new-customer bids; repeat programmes are low value."
    else:
        diag = "Repeat purchases add meaningful value after the first order."
        rec = "Allow new-customer cost above first-order breakeven up to (12-month value x margin); confirm margin with the client."
    cohorts = sorted([x for x in pick(rows, "14", "cohort") if x["d1"]], key=lambda x: x["d1"])
    tab = [[f"{x['d1'][:4]}-{x['d1'][4:]}", num(x["m"][0]), pct((x["m"][1] or 0) / x["m"][0] if x["m"][0] else None, 1),
            money((x["m"][4] or 0) / x["m"][0] if x["m"][0] else None, 2),
            money(((x["m"][5] or 0) + (x["m"][6] or 0) + (x["m"][7] or 0)) / x["m"][0] if x["m"][0] else None, 2)] for x in cohorts]
    return {"key": "ltv", "title": "Lifetime value and payback (paid dataset)", "o": obs, "d": diag, "r": rec, "table": tab}


def main(d):
    meta = json.load(open(os.path.join(d, "meta.json")))
    names = json.load(open(os.path.join(d, "names.json"))) if os.path.exists(os.path.join(d, "names.json")) else {}
    A = load(os.path.join(d, "packA.csv")); B = load(os.path.join(d, "packB.csv")); C = load(os.path.join(d, "packC.csv"))
    win = meta["windows"]
    f09 = r09(A, names, win)
    F = [f09, r15(A, win, cart_ok=((f09 or {}).get("metric", {}).get("cart_60d_est", 0) >= 2000)), r23(A, win), r24(A, meta.get("brand_patterns", []), win), r10(A, win),
         r17(B, names, win), r18(B, win), r11(B, names, win)]
    if C:
        F += [r13(C, win), r14(C, win)]
    F = [x for x in F if x]
    json.dump({"meta": meta, "findings": F}, open(os.path.join(d, "actions.json"), "w"), indent=1)
    print("[done]", os.path.join(d, "actions.json"), len(F), "findings")


if __name__ == "__main__":
    main(sys.argv[1])
