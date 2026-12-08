#!/usr/bin/env python3
"""Monthly Account Review: follow-up against the last review(s).

Usage: python3 review_followup.py <account_dir> --repo <Monthly-Audits clone> [--suffix ca]

Runs after compute_account.py and bulk_actions.py, before build_account_review.py. It answers two questions
for Wasted Spend and Harvest, using only what is already published for the account (no extra history pull):
  1. How many reviews in a row has this term been flagged?  (this review + the account's last two reviews)
  2. Was it applied?  Applied / Not applied, checked against the account as it is now:
       negatives -> the term is negated in every enabled ad group where it spent (exact, or a phrase negative
                    contained in it; ad-group or campaign level)
       harvest   -> an Exact keyword with that text exists (live keyword list, else keywords with impressions)
It also checks what happened to the files of the last review (negatives, harvest, budgets).

Reads  findings.json, bulk.json, config.json, live_*.json in <account_dir>; accounts/<slug>-<hex>/ in the repo.
Writes findings.json (adds status + reviews to the term lists, a "followup" block and alerts) and
       bulk/flags.json (what this review flagged; the next review reads it instead of parsing the page).
"""
import argparse, glob, html, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bulk_actions as BA   # noqa: E402

ASIN_RE = re.compile(r"^b0[a-z0-9]{8}$")
MON = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def label(month):
    y, m = month[:7].split("-")
    return f"{MON[int(m)]} {y}"


def tables(section):
    out = []
    for t in re.findall(r"<table.*?</table>", section, re.S):
        rows = [[html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
                for r in re.findall(r"<tr.*?</tr>", t, re.S)]
        if rows:
            out.append(rows)
    return out


def flags_from_page(path):
    """Flagged terms printed on a published review page (top tables + the bulk-file blocks)."""
    h = open(path, encoding="utf8").read()
    sec = lambda i: (re.search(rf'<section id="{i}">.*?</section>', h, re.S) or [""])[0]
    waste, harvest, sqp = set(), set(), set()
    for t in tables(sec("wasted")):
        if t[0] and t[0][0] == "Search Term":
            waste |= {r[0].lower() for r in t[1:] if r and r[0]}
    for t in tables(sec("harvest")):
        if not t[0]:
            continue
        if t[0][0] == "Search Term":
            harvest |= {r[0].lower() for r in t[1:] if r and r[0]}
        elif t[0][0] == "Search Query" and "Bid Basis" in t[0]:
            sqp |= {r[0].lower() for r in t[1:] if r and r[0]}
    return {"waste": sorted(waste), "harvest": sorted(harvest), "sqp": sorted(sqp), "source": "published page"}


def files_from_xlsx(folder):
    """Rows of the bulk files published with a review."""
    out = {}
    try:
        import openpyxl
    except ImportError:
        return out
    for p in glob.glob(os.path.join(folder, "*.xlsx")):
        kind = next((k for k in ("negatives", "harvest_search_terms", "harvest_sqp", "product_push", "budgets") if f"_{k}_" in os.path.basename(p)), None)
        if not kind:
            continue
        ws = openpyxl.load_workbook(p, read_only=True).active
        it = ws.iter_rows(values_only=True); H = list(next(it))
        rows = [dict(zip(H, r)) for r in it]
        if kind == "negatives":
            out[kind] = [{"c": str(r["Campaign ID"]), "g": str(r["Ad Group ID"]),
                          "t": (r.get("Keyword Text") or re.sub(r'asin="?([a-z0-9]+)"?', r"\1", (r.get("Product Targeting Expression") or "").lower())).lower()} for r in rows]
        elif kind in ("harvest_search_terms", "harvest_sqp"):
            out[kind] = {"campaign": next((r["Campaign Name"] for r in rows if r["Entity"] == "Campaign"), None),
                         "keywords": [(r.get("Keyword Text") or "").lower() for r in rows if r["Entity"] == "Keyword"]}
        elif kind == "budgets":
            out[kind] = [{"c": str(r["Campaign ID"]), "name": r.get("Campaign Name (Informational only)"), "budget": r["Daily Budget"]} for r in rows if r["Entity"] == "Campaign"]
        elif kind == "product_push":
            out[kind] = {"campaign": next((r["Campaign Name"] for r in rows if r["Entity"] == "Campaign"), None),
                         "asins": [r.get("ASIN (Informational only)") for r in rows if r["Entity"] == "Product Ad"]}
    return out


def prior_reviews(acct_repo, month, suffix="", keep=2):
    """The account's last reviews before this one, newest first: [{month, label, waste, harvest, sqp, files}]."""
    pat = re.compile(r"^(\d{4}-\d{2})" + (re.escape("-" + suffix) if suffix else "") + r"\.html$")
    months = sorted({m.group(1) for f in os.listdir(acct_repo) for m in [pat.match(f)] if m and m.group(1) < month}, reverse=True)[:keep]
    out = []
    for m in months:
        key = m + ("-" + suffix if suffix else "")
        fj = os.path.join(acct_repo, "bulk", key, "flags.json")
        fl = json.load(open(fj)) if os.path.exists(fj) else flags_from_page(os.path.join(acct_repo, key + ".html"))
        out.append({"month": m, "label": label(m), "waste": set(fl.get("waste", [])), "harvest": set(fl.get("harvest", [])),
                    "sqp": set(fl.get("sqp", [])), "source": fl.get("source", "flags.json"), "files": files_from_xlsx(os.path.join(acct_repo, "bulk", key))})
    return out


def streak(term, prior, key):
    n = 1
    for p in prior:
        if term in p[key]:
            n += 1
        else:
            break
    return n


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("acct"); ap.add_argument("--repo", required=True); ap.add_argument("--suffix", default="")
    a = ap.parse_args(); D = a.acct
    F = json.load(open(os.path.join(D, "findings.json"))); bulk = json.load(open(os.path.join(D, "bulk.json")))
    cfg = json.load(open(os.path.join(D, "config.json"))); slug = cfg["slug"]; month = bulk["month"]
    cand = glob.glob(os.path.join(a.repo, "accounts", slug + "-" + "[0-9a-f]" * 8))
    prior = prior_reviews(cand[0], month, a.suffix) if cand else []
    live = BA.load_live(D)
    live_ok = bool(live)
    exact_now = set(bulk.get("exact_now", [])); neg_status = bulk.get("neg_status", {})
    neg_exact_any = {t for (_, t, m) in (live["neg_ag"] | live["neg_c"]) if "exact" in m} if live else set()
    neg_pt_any = {e for (_, e) in live["neg_pt"]} if live else set()
    own_cls = {"Own brand"}

    # ---------------------------------------------------------------- wasted spend
    def waste_status(t):
        s = neg_status.get(t)
        if s and s["rows"]:
            return "Applied" if s["negated"] >= s["ad_groups"] else "Not applied"      # nothing enabled left to negate counts as applied
        if ASIN_RE.match(t):
            return "Applied" if f'asin="{t}"' in neg_pt_any else "Not applied"
        return "Applied" if t in neg_exact_any else "Not applied"

    W = F["waste"]; terms = W.get("all_terms") or W["top_terms"]
    for w in terms:
        w["reviews"] = streak(w["term"], prior, "waste")
        w["status"] = None if w["class"] in own_cls else (waste_status(w["term"]) if live_ok else "Not checked")
        ns_ = neg_status.get(w["term"])
        w["paused_source"] = bool(w["status"] == "Applied" and ns_ and ns_["rows"] and ns_["ad_groups"] == 0)
    rank = lambda w: (0 if (w["status"] == "Not applied" and w["reviews"] >= 2) else 1 if w["status"] == "Not applied" else 2 if w["status"] is None else 3,
                      -w["reviews"] if w["status"] == "Not applied" else 0, -w["spend"])
    terms.sort(key=rank)
    rep_w = [w for w in terms if w["status"] == "Not applied" and w["reviews"] >= 2]
    W["top_terms"] = terms[:max(25, min(len(rep_w), 40))]
    W["followup"] = {"repeat_n": len(rep_w), "repeat_spend": sum(w["spend"] for w in rep_w), "repeat3_n": sum(1 for w in rep_w if w["reviews"] >= 3),
                     "not_applied_n": sum(1 for w in terms if w["status"] == "Not applied"), "not_applied_spend": sum(w["spend"] for w in terms if w["status"] == "Not applied"),
                     "applied_paused_n": sum(1 for w in terms if w.get("paused_source")), "applied_n": sum(1 for w in terms if w["status"] == "Applied"), "applied_spend": sum(w["spend"] for w in terms if w["status"] == "Applied"),
                     "own_n": sum(1 for w in terms if w["status"] is None), "listed": len(terms)}
    W.pop("all_terms", None)

    # ---------------------------------------------------------------- harvest
    Hv = F["harvest"]; rows = Hv.get("all_rows") or Hv["rows"]
    for r in rows:
        r["reviews"] = streak(r["term"], prior, "harvest")
        r["status"] = "Applied" if r["term"] in exact_now else "Not applied"
    rows.sort(key=lambda r: (0 if (r["status"] == "Not applied" and r["reviews"] >= 2) else 1 if r["status"] == "Not applied" else 2,
                             -r["reviews"] if r["status"] == "Not applied" else 0, -r["sales"]))
    rep_h = [r for r in rows if r["status"] == "Not applied" and r["reviews"] >= 2]
    Hv["rows"] = rows[:max(30, min(len(rep_h), 45))]
    Hv["followup"] = {"repeat_n": len(rep_h), "repeat_sales": sum(r["sales"] for r in rep_h), "repeat3_n": sum(1 for r in rep_h if r["reviews"] >= 3),
                      "not_applied_n": sum(1 for r in rows if r["status"] == "Not applied"), "applied_n": sum(1 for r in rows if r["status"] == "Applied"),
                      "exact_source": bulk.get("live_state") if (live and live["exact"]) else "Amazon Ads keyword reports (Exact keywords with impressions)"}
    openr = [r for r in rows if r["status"] == "Not applied"]            # headline counts cover terms still without an Exact keyword
    Hv["n"] = len(openr); Hv["sales"] = sum(r["sales"] for r in openr); Hv["spend"] = sum(r["spend"] for r in openr)
    Hv["sales_share_of_sp"] = Hv["sales"] / Hv["sp_sales_l30"] if Hv.get("sp_sales_l30") else None
    tiers = {}
    for r in openr:
        t_ = tiers.setdefault(r["tier"], {"n": 0, "sales": 0.0, "spend": 0.0}); t_["n"] += 1; t_["sales"] += r["sales"]; t_["spend"] += r["spend"]
    Hv["tiers"] = tiers
    F["alerts"] = [x for x in F["alerts"] if not (x.get("area") == "Harvest" and "PRIME" in x.get("text", ""))]
    if tiers.get("PRIME", {}).get("n"):
        F["alerts"].append({"level": "info", "area": "Harvest", "tab": "harvest", "text": f"{tiers['PRIME']['n']} PRIME search terms (30+ clicks, ACoS 40% or lower) converting outside Exact: {F['meta'].get('currency_symbol', '$')}{tiers['PRIME']['sales']:,.0f} sales."})
    Hv.pop("all_rows", None)

    # ---------------------------------------------------------------- what happened to the last review's files
    last = prior[0] if prior else None; files = {}
    if last and last["files"]:
        fx = last["files"]
        names = {(c.get("name") or "").strip().lower() for c in (BA.load(D, "live_campaigns.json", []) or [])}
        names |= {r["cn"].strip().lower() for r in (BA.load(D, "bk_camps.json", []) or [])}
        if fx.get("negatives") and live_ok:
            by = {}
            for r in fx["negatives"]:
                by.setdefault(r["t"], []).append(r)
            idx = {}
            for g_, t_, m_ in live["neg_ag"]:
                idx.setdefault(("g", g_), []).append((t_, m_))
            for c_, t_, m_ in live["neg_c"]:
                idx.setdefault(("c", c_), []).append((t_, m_))

            def row_done(r):
                if r["g"] not in live["ad_groups"]:
                    return True
                if ASIN_RE.match(r["t"]):
                    return (r["g"], f'asin="{r["t"]}"') in live["neg_pt"]
                return any(("exact" in m and x == r["t"]) or ("phrase" in m and x and f" {x} " in f" {r['t']} ")
                           for k in (("g", r["g"]), ("c", r["c"])) for x, m in idx.get(k, []))
            st = {t: all(row_done(r) for r in rs) for t, rs in by.items()}
            now = {w["term"] for w in terms}
            files["negatives"] = {"terms": len(st), "rows": len(fx["negatives"]), "applied": sum(st.values()),
                                  "not_applied": sorted(t for t, v in st.items() if not v),
                                  "still_flagged": sorted(t for t, v in st.items() if not v and t in now)}
        for kind in ("harvest_search_terms", "harvest_sqp"):
            if fx.get(kind):
                kws = fx[kind]["keywords"]; done = [k for k in kws if k in exact_now]
                files[kind] = {"keywords": len(kws), "applied": len(done), "not_applied": sorted(set(kws) - set(done)),
                               "campaign": fx[kind]["campaign"], "campaign_exists": (fx[kind]["campaign"] or "").strip().lower() in names}
        if fx.get("budgets") and live_ok:
            bl = []
            for r in fx["budgets"]:
                cur = (live["campaigns"].get(r["c"]) or {}).get("Daily Budget")
                bl.append({"campaign": r["name"], "file_budget": r["budget"], "budget_now": cur, "applied": cur is not None and cur >= r["budget"] - 0.01})
            files["budgets"] = {"campaigns": len(bl), "applied": sum(1 for b in bl if b["applied"]), "rows": bl}
        if fx.get("product_push"):
            files["product_push"] = {"asins": len(fx["product_push"]["asins"]), "campaign": fx["product_push"]["campaign"],
                                     "campaign_exists": (fx["product_push"]["campaign"] or "").strip().lower() in names}
    F["followup"] = {"prior": [{"month": p["month"], "label": p["label"], "source": p["source"]} for p in prior],
                     "last": last["label"] if last else None, "files": files, "live_checked": live_ok,
                     "live_state": bulk.get("live_state")}

    # ---------------------------------------------------------------- alerts (repeat items lead)
    al = [x for x in F["alerts"] if x.get("area") != "Follow-up"]
    sym = F["meta"].get("currency_symbol", "$"); fm = lambda v: f"{sym}{v:,.0f}"
    fw, fh = W["followup"], Hv["followup"]
    if fw["repeat_n"]:
        al.append({"level": "high" if fw["repeat3_n"] else "watch", "area": "Follow-up", "tab": "wasted",
                   "text": f"{fw['repeat_n']} zero-order search term{'s' if fw['repeat_n'] != 1 else ''} flagged in 2+ reviews in a row {'are' if fw['repeat_n'] != 1 else 'is'} still not negated ({fw['repeat3_n']} in 3 reviews): {fm(fw['repeat_spend'])} spent with no orders in this window."})
    if fh["repeat_n"]:
        al.append({"level": "high" if fh["repeat3_n"] else "watch", "area": "Follow-up", "tab": "harvest",
                   "text": f"{fh['repeat_n']} converting search term{'s' if fh['repeat_n'] != 1 else ''} flagged in 2+ reviews in a row {'are' if fh['repeat_n'] != 1 else 'is'} still not on Exact ({fh['repeat3_n']} in 3 reviews): {fm(fh['repeat_sales'])} sales in this window."})
    if files:
        bits = []
        if "negatives" in files:
            bits.append(f"negatives {files['negatives']['applied']} of {files['negatives']['terms']} terms applied")
        hk = [files[k] for k in ("harvest_search_terms", "harvest_sqp") if k in files]
        if hk:
            bits.append(f"harvest {sum(x['applied'] for x in hk)} of {sum(x['keywords'] for x in hk)} keywords on Exact")
        if "budgets" in files:
            bits.append(f"budgets {files['budgets']['applied']} of {files['budgets']['campaigns']} applied")
        all_done = all(x.get("applied") == x.get("terms", x.get("keywords", x.get("campaigns"))) for x in files.values() if "applied" in x)
        al.append({"level": "info" if all_done else "watch", "area": "Follow-up", "tab": "wasted",
                   "text": f"Files from the {last['label']} review: " + "; ".join(bits) + "."})
    lv = {"high": 0, "watch": 1, "info": 2}
    al.sort(key=lambda x: (lv[x["level"]], 0 if x.get("area") == "Follow-up" else 1))
    F["alerts"] = al
    json.dump(F, open(os.path.join(D, "findings.json"), "w"), indent=1, default=float)

    # ---------------------------------------------------------------- ledger for the next review
    os.makedirs(os.path.join(D, "bulk"), exist_ok=True)
    led = {"month": month, "run_date": bulk["run_date"], "source": "flags.json",
           "waste": sorted({w["term"] for w in terms}), "harvest": sorted({r["term"] for r in rows}),
           "sqp": sorted({x["term"] for x in bulk.get("sqp_harvest", {}).get("included", [])}),
           "waste_not_applied": sorted(w["term"] for w in terms if w["status"] == "Not applied"),
           "harvest_not_applied": sorted(r["term"] for r in rows if r["status"] == "Not applied")}
    json.dump(led, open(os.path.join(D, "bulk", "flags.json"), "w"), indent=0)
    print("prior reviews", [(p["month"], p["source"], len(p["waste"]), len(p["harvest"])) for p in prior])
    print("waste", fw); print("harvest", {k: v for k, v in fh.items()}); print("files", json.dumps(files)[:1500])


if __name__ == "__main__":
    main()
