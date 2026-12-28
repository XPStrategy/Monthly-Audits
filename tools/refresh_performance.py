#!/usr/bin/env python3
"""Weekly refresh of hub/performance.html without re-pulling history.

The page already holds 24 weeks / 24 months per account. Each Tuesday only these periods change:
  - the last two full weeks (Sun-Sat): the latest is new, the one before may still move (Vendor Central, late ad sales)
  - the last full month and the month before
  - month to date (1st of the month through --mtd-end) and the same days of the month before
Everything else is read back from the current page and kept as is.

Sources
  Ad Spend / Ad Sales: the XP PC's Amazon Ads API pull, history\\ads_daily.json (pc/xp_performance/ads_pull.py).
      A period is taken from the PC only when every day of it is in that file; otherwise the page keeps its value.
      Rows outside the US also have MerchantSpring ads (the per-store calls below): when the PC total is more than
      2% under MerchantSpring the row keeps MerchantSpring, because the PC's Sponsored Brands report (v3 sbCampaigns)
      leaves out legacy single-ad-group campaigns (checked Dec 28, 2026: Smart Cookie CA 893 on the PC, 1,486 in
      MerchantSpring, 1,490 in Amazon's own reports).
  Total Sales: MerchantSpring getSalesByChannels, three calls for all stores (USD, ex tax, Vendor = orderedRevenue):
      ch_week.json (cur = last week, prior = week before), ch_month.json (cur = last full month, prior = month before),
      ch_mtd.json (cur = month to date, prior = same days of the month before). Saved as returned ({"rows": [...]}).
  Accounts the PC pull does not cover (no Ads API profile, partial coverage, or not USD) get sales AND ads from
      getSalesByPeriod per store, three small calls each: <channelId>_W.json (interval w, the two weeks),
      <channelId>_M.json (interval M, the two months), <channelId>_MTD.json (interval M over month to date, custom prior).
      Saved as {"currency", "rows": [{startTime, endTime, sales, priorSales, adSpend, priorAdSpend, adSales, priorAdSales}]}.
  Badass Moto (not in MerchantSpring): MAP files in --raw, same format as build_performance.py, g W / M / D.

    python3 tools/refresh_performance.py --repo . --plan --ads <ads_daily.json> --data-end 2026-11-28 --mtd-end 2026-11-30
    python3 tools/refresh_performance.py --repo . --ads <ads_daily.json> --ms <folder> [--raw <folder>] --data-end ... --mtd-end ...

Targets (--sheet): the XPS PPC Alerts Master Sheet as the .xlsx file Google Drive download_file_content saves
(exportMimeType xlsx; exact call in tools/build_targets.py). Writes tools/targets.json; if the read fails the page
keeps the last snapshot and shows its date.

--plan prints the date windows and the stores that need getSalesByPeriod calls. Without --plan the page is rebuilt and
checked; exit 0 = commit hub/performance.html and hub/index.html, exit 1 = do not publish (reasons printed).
"""
import argparse, calendar, json, os, re, sys
from collections import defaultdict
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_master as M         # noqa: E402
import build_performance as BP   # noqa: E402

PARTIAL_PC = {"altun"}   # PC has only one of Altun's four brands (Zesty Snackz): use MerchantSpring for its ads
MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def windows(data_end, mtd_end):
    wk = data_end - timedelta(days=6)
    nxt = mtd_end + timedelta(days=1)
    lm_end = nxt.replace(day=1) - timedelta(days=1)                      # last full month
    pm_end = lm_end.replace(day=1) - timedelta(days=1)
    m_start = mtd_end.replace(day=1)
    p_end_month = m_start - timedelta(days=1)
    p_end = p_end_month.replace(day=min(mtd_end.day, p_end_month.day))
    return {
        "week": {"cur": [wk, data_end], "prior": [wk - timedelta(days=7), wk - timedelta(days=1)]},
        "month": {"cur": [lm_end.replace(day=1), lm_end], "prior": [pm_end.replace(day=1), pm_end]},
        "mtd": {"cur": [m_start, mtd_end], "prior": [p_end.replace(day=1), p_end]},
    }


def page_data(repo):
    h = open(os.path.join(repo, "hub", "performance.html"), encoding="utf-8").read()
    i = h.index("window.PERF = ") + len("window.PERF = ")
    return json.loads(h[i:h.index(";</script>", i)])


def stores():
    d = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "performance_stores.json")))
    out = {s["channelId"]: s for s in d["stores"]}
    for m in BP.markets()["rows"]:
        for s in m.get("ms", []):
            out.setdefault(s["channelId"], s)
    return out


def row_stores():
    """MerchantSpring channelId -> page row id. US rows: id = hub client (MS_CHANNELS); other markets:
    tools/performance_markets.json (id = client|MKT)."""
    out = dict(BP.MS_CHANNELS)
    for m in BP.markets()["rows"]:
        for s in m.get("ms", []):
            out[s["channelId"]] = m["id"]
    return out


def pc_days(path):
    """-> {client: {iso date: (spend, ad sales)}}"""
    if not path:
        return {}
    h = json.load(open(path, encoding="utf-8"))
    return {c: {d: (v.get("sp") or 0.0, v.get("asl") or 0.0) for d, v in a.get("days", {}).items()}
            for c, a in h.get("accounts", {}).items()}


def pc_sum(days, a, b):
    """Spend and ad sales over [a, b] if every day is in the PC file, else None."""
    n = (b - a).days + 1
    ks = [(a + timedelta(days=i)).isoformat() for i in range(n)]
    if not days or any(k not in days for k in ks):
        return None
    return round(sum(days[k][0] for k in ks), 2), round(sum(days[k][1] for k in ks), 2)


def period_clients(rows, pc):
    """MerchantSpring rows (by row id) that need getSalesByPeriod calls: no PC ads, partial PC coverage, or not USD
    (getSalesByChannels is in USD, so non-US rows take their local-currency sales from the period calls; their ads
    still come from the PC when its pull covers that market, see main)."""
    out = set()
    for r in rows:
        if r.get("src") != "MerchantSpring":
            continue
        if r["id"] not in pc or r["client"] in PARTIAL_PC or r["cur"] != "$":
            out.add(r["id"])
    return out


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def load_channels(msdir):
    """ch_<name>.json -> {name: {storeId: (cur sales, prior sales, currency)}}"""
    out = {}
    for name in ("week", "month", "mtd"):
        f = os.path.join(msdir, f"ch_{name}.json")
        if not os.path.exists(f):
            continue
        d = json.load(open(f, encoding="utf-8"))
        if isinstance(d, list) and d and isinstance(d[0], dict) and "text" in d[0]:   # saved tool result wrapper
            d = json.loads(d[0]["text"])
        out[name] = {str(x["storeId"]): (num(x["sales"]["value"]), num(x["sales"]["priorPeriodValue"]), x.get("currency"))
                     for x in d["rows"]}
    return out


def load_period(msdir, ch):
    """<ch>_W/_M/_MTD.json -> {"W": {sunday iso: {cur...}}, "M": {yyyy-mm: ...}, "MTD": {"cur": ..., "prior": ...}}"""
    out = {}
    for g in ("W", "M", "MTD"):
        f = os.path.join(msdir, f"{ch}_{g}.json")
        if not os.path.exists(f):
            continue
        d = json.load(open(f, encoding="utf-8"))
        rows = d["rows"]
        def vals(r, pre):   # pre "" = current period, "p" = prior period
            f = (lambda n: r.get(n)) if pre == "" else (lambda n: r.get("prior" + n[0].upper() + n[1:]))
            return {"ts": num(f("sales")), "sp": num(f("adSpend")), "asl": num(f("adSales"))}
        if g == "MTD":
            tot = {"cur": defaultdict(float), "prior": defaultdict(float)}
            for r in rows:
                for key, pre in (("cur", ""), ("prior", "p")):
                    for k, v in vals(r, pre).items():
                        tot[key][k] += v
            out["MTD"] = {k: dict(v) for k, v in tot.items()}
            continue
        o = out.setdefault(g, {})
        for r in rows:
            st = r["startTime"]
            if g == "W":
                dd, mm, yy = map(int, st.split("/")); k = date(yy, mm, dd).isoformat()
            elif "/" in st:
                dd, mm, yy = map(int, st.split("/")); k = f"{yy}-{mm:02d}"
            else:
                mo, yy = st.split(); k = f"{yy}-{MON[mo[:3]]:02d}"
            o[k] = vals(r, "")
    return out


def mtd_prior_fix(ch_id, ts, d, ch, W, notes, name):
    """getSalesByPeriod interval M returns the WHOLE prior month's sales as priorSales even with a custom prior window
    (ad spend and ad sales are windowed correctly). When the month-to-date prior sales equal that full month, scale them
    by MerchantSpring's own USD split of the same store: ch_mtd prior (same days) / ch_month (whole month).
    The ratio is currency-free, so it works for non-US stores too."""
    ps, pe = W["mtd"]["prior"]
    if pe.day == calendar.monthrange(pe.year, pe.month)[1]:
        return ts                                             # prior window is the whole month: nothing to fix
    mon = ps.strftime("%Y-%m"); full = ((d.get("M") or {}).get(mon) or {}).get("ts")
    if not ts or not full or abs(ts / full - 1) > 0.001:
        return ts                                             # already windowed (or no month file): leave it
    lm = W["month"]["cur"][0].strftime("%Y-%m")
    m_ = (ch.get("month") or {}).get(ch_id); p_ = (ch.get("mtd") or {}).get(ch_id)
    usd_full = (m_[0] if mon == lm else m_[1]) if m_ else None
    if not p_ or not usd_full:
        notes.append(f"{name}: month-to-date prior sales are the whole of {mon} (no ch_*.json to correct them)")
        return ts
    return round(ts * p_[1] / usd_full, 2)


def cell(k, ts, sp, asl):
    ts = round(ts, 2) if ts else None
    return {"k": k, "ts": ts, "sp": sp, "asl": asl,
            "acos": (sp / asl) if sp is not None and asl else None,
            "tacos": (sp / ts) if sp is not None and ts else None, "pa": False, "pt": False}


def upsert(lst, new):
    for i, x in enumerate(lst):
        if x["k"] == new["k"]:
            lst[i] = new
            return
    lst.append(new)
    lst.sort(key=lambda x: x["k"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ads", help="PC history\\ads_daily.json")
    ap.add_argument("--ms", help="folder with ch_*.json and <channelId>_W/_M/_MTD.json")
    ap.add_argument("--raw", help="MAP folder for Badass Moto (optional)")
    ap.add_argument("--data-end", required=True, help="last Saturday, yyyy-mm-dd")
    ap.add_argument("--mtd-end", required=True, help="yesterday, yyyy-mm-dd")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--sheet", help="XPS PPC Alerts Master Sheet: get_spreadsheet result for Targets, Config, Alerts "
                    "(see tools/build_targets.py); refreshes tools/targets.json. Without it the last snapshot is used.")
    a = ap.parse_args()
    data_end, mtd_end = date.fromisoformat(a.data_end), date.fromisoformat(a.mtd_end)
    if data_end.weekday() != 5:
        sys.exit("--data-end must be a Saturday")
    W = windows(data_end, mtd_end)
    P = page_data(a.repo)
    rows = BP.tag_markets(P["rows"])
    pc = pc_days(a.ads)
    per = period_clients(rows, pc)
    S = stores()

    if a.plan:
        iso = lambda p: {k: [x.isoformat() for x in v] for k, v in p.items()}
        RS = row_stores(); mk = {r["id"]: (r.get("mkt") or "US", r["cur"]) for r in rows}
        need = [dict(S[ch], client=rid.split("|")[0], row=rid, market=mk.get(rid, ("US", "$"))[0])
                for ch, rid in RS.items() if rid in per and ch in S]
        cover = {c: (min(d), max(d), len(d)) for c, d in pc.items() if d}
        print(json.dumps({"windows": {k: iso(v) for k, v in W.items()}, "period_stores": need,
                          "pc_clients": sorted(pc), "pc_coverage": cover}, indent=1, default=str))
        return

    ch = load_channels(a.ms) if a.ms else {}
    fails, notes, changes = [], [], []
    try:   # accounts in tools/perf_skip.json never block the refresh, including a store that is gone from MerchantSpring
        SKIP = json.load(open(os.path.join(a.repo, "tools", "perf_skip.json"), encoding="utf-8")).get("skip", {})
    except FileNotFoundError:
        SKIP = {}
    by_row_stores = defaultdict(list)
    for c_, rid in row_stores().items():
        by_row_stores[rid].append(c_)

    # Badass Moto / other MAP rows
    acc, meta = BP.load(a.raw) if a.raw and os.path.isdir(a.raw) else ({}, {})

    wk, wkp = W["week"]["cur"][0].isoformat(), W["week"]["prior"][0].isoformat()
    lm, pm = W["month"]["cur"][0].strftime("%Y-%m"), W["month"]["prior"][0].strftime("%Y-%m")
    periods = [("W", wk, "week", "cur"), ("W", wkp, "week", "prior"), ("M", lm, "month", "cur"),
               ("M", pm, "month", "prior"), ("MTD", "cur", "mtd", "cur"), ("MTD", "prior", "mtd", "prior")]

    for r in rows:
        s = r.get("s")
        if not s:
            continue
        s.setdefault("MTD", {})
        client, src, rid = r["client"], r.get("src"), r["id"]
        name = r["brand"] + ("" if (r.get("mkt") or "US") == "US" else " " + r["mkt"])
        old = {("W", x["k"]): x for x in s["W"]}
        old.update({("M", x["k"]): x for x in s["M"]})
        old.update({("MTD", k): v for k, v in (s.get("MTD") or {}).items() if v})

        for g, key, win, side in periods:
            a_, b_ = W[win][side]
            prev = old.get((g, key))
            k_out = key if g != "MTD" else ("MTD" if key == "cur" else "MTD-prior")
            ts = sp = asl = None
            if src == "Marketplace Ad Pros":
                rk = r["id"]
                if rk not in acc:
                    continue
                c = acc[rk]["D" if g == "MTD" else g].get(key)
                if not c:
                    continue
                days = (b_ - a_).days + 1
                ts = c["ts"] if c.get("nd_ts", 0) >= days else (prev or {}).get("ts")
                if c.get("nd_ad", 0) >= days:
                    sp, asl = round(c["sp"], 2), round(c["asl"], 2)
                else:
                    sp, asl = (prev or {}).get("sp"), (prev or {}).get("asl")
            elif rid in per:
                agg = defaultdict(float); got = False
                for c_ in by_row_stores[rid]:
                    if not os.path.exists(os.path.join(a.ms or "", f"{c_}_{'MTD' if g == 'MTD' else g}.json")):
                        continue
                    d = load_period(a.ms, c_)
                    v = (d.get("MTD") or {}).get(key) if g == "MTD" else (d.get(g) or {}).get(key)
                    if v:
                        got = True
                        v = dict(v)
                        if g == "MTD" and key == "prior":
                            v["ts"] = mtd_prior_fix(c_, v["ts"], d, ch, W, notes, name)
                        for k, x in v.items():
                            agg[k] += x
                if not got:
                    if g == "W" and key == wk:
                        (notes if client in SKIP else fails).append(f"{name}: no MerchantSpring period file for week {wk}")
                    continue
                ts, sp, asl = agg["ts"], round(agg["sp"], 2), round(agg["asl"], 2)
                if rid in pc and client not in PARTIAL_PC:        # non-US row whose ads the PC pulls: ads from the PC
                    pcv = pc_sum(pc.get(rid), a_, b_)
                    if pcv:
                        # The PC's Sponsored Brands report (Ads API v3 sbCampaigns) leaves out legacy single-ad-group
                        # campaigns, so its total can run short. More than 2% under MerchantSpring: keep MerchantSpring.
                        short = bool(sp) and (sp - pcv[0]) / sp > 0.02
                        if sp and abs(pcv[0] - sp) / sp > 0.02:
                            notes.append(f"{name} {k_out}: PC ad spend {pcv[0]:,.2f} vs MerchantSpring {sp:,.2f} ({(pcv[0] - sp) / sp:+.1%})"
                                         + ("; kept MerchantSpring (PC pull short, legacy Sponsored Brands campaigns)" if short else ""))
                        if not short:
                            sp, asl = pcv
                if (prev or {}).get("sp") is None and not sp and not asl:
                    sp = asl = None                                # no ad data for this row yet: keep showing -
            else:
                cs = ch.get(win)
                if cs is None:
                    fails.append(f"ch_{win}.json missing")
                    continue
                vals = [cs[c_] for c_ in by_row_stores[rid] if c_ in cs]
                if not vals:
                    if g == "W" and key == wk:
                        fails.append(f"{name}: no store in ch_{win}.json")
                    continue
                ts = sum(v[0] if side == "cur" else v[1] for v in vals)
                pcv = pc_sum(pc.get(rid), a_, b_)
                if pcv:
                    sp, asl = pcv
                    if prev and prev.get("sp"):
                        dif = (sp - prev["sp"]) / prev["sp"]
                        if abs(dif) > 0.02:
                            notes.append(f"{name} {k_out}: PC ad spend {sp:,.2f} vs page {prev['sp']:,.2f} ({dif:+.1%})")
                else:
                    sp, asl = (prev or {}).get("sp"), (prev or {}).get("asl")
                    if prev is None or prev.get("sp") is None:
                        notes.append(f"{name} {k_out}: PC ads do not cover {a_}..{b_}; ad columns left empty")
            new = cell(k_out, ts, sp, asl)
            if g == "MTD":
                s["MTD"][key] = new
            else:
                upsert(s[g], new)
            changes.append((rid, k_out))
        s["W"], s["M"] = s["W"][-25:], s["M"][-25:]
        s["Y"] = BP.annual(s["M"])
        if not s["MTD"]:
            s.pop("MTD")

    # refresh AM / PPC / status from the team file
    M.build(a.repo) if hasattr(M, "build") else None
    hubs = {re.sub(r"-[0-9a-f]{8}$", "", h["slug"]): h for h in M.rows(a.repo)}
    for r in rows:
        h = hubs.get(r["client"])
        if h:
            r.update(am=h["am"], ppc=h["ppc"], status=h["status"], note=h["note"])

    # checks (accounts listed in tools/perf_skip.json report as notes, so they never block the refresh)
    try:
        skip = json.load(open(os.path.join(a.repo, "tools", "perf_skip.json"), encoding="utf-8")).get("skip", {})
    except FileNotFoundError:
        skip = {}
    for r in rows:
        if not r.get("s") or r.get("src") not in ("MerchantSpring", "Marketplace Ad Pros"):
            continue
        if r["client"] in skip:
            before = len(fails)
        s = r["s"]; us = (r.get("mkt") or "US") == "US"
        name = r["brand"] + ("" if us else " " + r["mkt"])
        if not s["W"] or s["W"][-1]["k"] != wk:
            fails.append(f"{name}: latest week {s['W'][-1]['k'] if s['W'] else None} (expected {wk})")
        elif s["W"][-1]["ts"] is None:
            (fails if us else notes).append(f"{name}: no sales in week {wk}")
        if r.get("src") == "MerchantSpring":
            if not any(x["k"] == lm for x in s["M"]):
                fails.append(f"{name}: no {lm} row")
            elif not any(x["k"] == lm and x["ts"] is not None for x in s["M"]):
                (fails if us else notes).append(f"{name}: no {lm} sales")
            if not s.get("MTD") or "cur" not in s["MTD"]:
                fails.append(f"{name}: no month to date")
            if r["id"] in pc and r["id"] not in per and s["W"] and s["W"][-1]["sp"] is None:
                fails.append(f"{name}: no ad spend for week {wk} (PC file incomplete?)")
        if r["client"] in skip:
            notes += [f"skipped check ({skip[r['client']]}): {x}" for x in fails[before:]]
            del fails[before:]

    mtd = {"start": W["mtd"]["cur"][0].isoformat(), "end": mtd_end.isoformat(),
           "pstart": W["mtd"]["prior"][0].isoformat(), "pend": W["mtd"]["prior"][1].isoformat()}
    # targets and constraints from the master sheet (a failure keeps the last snapshot, it never blocks the refresh)
    if a.sheet:
        try:
            import build_targets as BT
            _, tg, _ = BT.build(a.repo, a.sheet)
            notes.append(f"targets.json refreshed from the master sheet: {sum(1 for r in tg['rows'].values() if r.get('targets'))} rows with targets")
            notes += [f"targets gap: {g}" for g in tg["gaps"]] + [f"targets unmatched: {u}" for u in tg["unmatched"]]
        except (Exception, SystemExit) as ex:
            notes.append(f"master sheet not read ({ex}); page keeps targets.json as of {BP.load_targets().get('asOf', 'never')}")
    else:
        notes.append(f"no --sheet: page keeps targets.json as of {BP.load_targets().get('asOf', 'never')}")
    p = os.path.join(a.repo, "hub", "performance.html")
    open(p, "w", encoding="utf-8").write(BP.page(BP.tag_markets(rows), data_end, date.today().isoformat(), mtd))
    print(f"[done] {p}: weeks {wkp} and {wk}, months {pm} and {lm}, month to date {mtd['start']}..{mtd['end']}; "
          f"{len({c[0] for c in changes})} rows updated (account x marketplace); PC ads for {len([r for r in rows if r['id'] in pc])} rows, "
          f"MerchantSpring period calls for {len(per)} rows")
    for x in notes:
        print("NOTE:", x)
    if fails:
        print("DO NOT PUBLISH:")
        for x in sorted(set(fails)):
            print("  -", x)
        sys.exit(1)
    print(f"OK to publish: commit hub/performance.html, hub/index.html and tools/targets.json as "
          f"\"Performance Overview: weekly refresh through {data_end} (MTD through {mtd_end})\"")


if __name__ == "__main__":
    main()
