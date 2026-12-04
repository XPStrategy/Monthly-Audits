#!/usr/bin/env python3
"""run_market.py <key> : config -> adapter -> compute -> bulk -> build for one UK market (all inputs from the saved pulls).
Every number in the notes is computed here from the saved data."""
import collections, json, os, subprocess, sys

sys.path.insert(0, os.path.expanduser("~/mar_M2/scripts")); sys.path.insert(0, os.path.expanduser("~/mar_M2"))
import sql_templates as S  # noqa: E402
import ms_adapter as A     # noqa: E402

RUN = "2026-12-03"; BASE = "/home/claude/runs/2026-12-markets"; SCR = os.path.expanduser("~/mar_M2/scripts")
gbp = lambda v: f"£{v:,.0f}"

M = {
 "nb": dict(slug="nature-blends-uk", display_brand="Nature Blends UK", channel="100722276",
            brand_terms=["nature's blend", "natures blend", "nature blend", "nature’s blend", "natureblend", "nature s blend"],
            product_terms=[], own_brand_names=["nature"],
            competitor_terms=["purely nutrient", "purely ethiopian", "purely black seed", "sabel", "sable best", "evergood", "fable black",
                              "sidr & stone", "bionatal", "resilia", "mother nature remedy", "stronglife"]),
 "sc": dict(slug="smart-cookie-uk", display_brand="Smart Cookie UK", channel="118806711",
            brand_terms=["gout and you", "goutandyou", "gout & you", "nutriurica", "nutri urica", "nutri-urica"],
            product_terms=["nutriurica", "nutri urica", "nutri-urica"], own_brand_names=["gout and you"],
            competitor_terms=["ravea", "lumero", "vitalora", "urisel", "urovital", "renadyl", "uriciplex", "happy harvest", "lifetones",
                              "azo urinary", "hiprex", "bisodol", "cherry active", "cherryactive", "lyra tart", "purely nutrient", "purely tart",
                              "biona", "masadenas", "urimil", "nutrition geeks", "geeks cold", "serene herbs", "urydynox"]),
}

NA = {"placements": "Not available: placement data (Top of Search, Rest of Search, Product Pages) is not in the data source for this account this month.",
      "inventory": "Not available: the FBA inventory planning report (available, inbound and reserved units, weeks of cover, Amazon ship-in recommendations) is not in the data source for this account this month.",
      "sqp": "Not available: Brand Analytics Search Query Performance is not usable for this account this month (whole-month windows only, and October–November 2026 are not loaded yet).",
      "budgets": "Not available: Amazon budget recommendations (time in budget, suggested budget, estimated missed sales) are not in the data source for this account this month."}


def sh(cmd, env=None):
    print("$", " ".join(cmd)); r = subprocess.run(cmd, env=env, capture_output=True, text=True)
    print(r.stdout[-3000:]); print(r.stderr[-3000:])
    if r.returncode:
        raise SystemExit(f"failed: {cmd}")


def main(key):
    m = M[key]; out = f"{BASE}/{m['slug']}"; os.makedirs(out, exist_ok=True)
    cfgp = f"{out}/config.json"
    cfg = S.init_config(cfgp, RUN, slug=m["slug"], display_brand=m["display_brand"], marketplace="UK",
                        ads_account_id=f"channel {m['channel']}", sp_account_id=f"channel {m['channel']}",
                        brand_terms=m["brand_terms"], competitor_terms=m["competitor_terms"], product_terms=m["product_terms"], notes=[])
    cfg["own_brand_names"] = m["own_brand_names"]; json.dump(cfg, open(cfgp, "w"), indent=1)
    info = A.main(key, out, cfg)

    # ---------------- data notes (all values from the saved data)
    raw = os.path.expanduser(f"~/mar_M2/raw/{key}")
    ba = info["by_asin"]; L0, L1 = cfg["l30"]
    tot = sum(x["cur"]["totalSales"] for x in ba.values())
    own = sum(x["cur"]["totalSales"] for x in ba.values() if any(o in (x["brand"] or "").lower() for o in m["own_brand_names"]))
    other = collections.Counter()
    for x in ba.values():
        if not any(o in (x["brand"] or "").lower() for o in m["own_brand_names"]) and x["cur"]["totalSales"] > 0:
            other[x["brand"] or "no brand"] += x["cur"]["totalSales"]
    st = json.load(open(f"{out}/st_top.json"))["data"]
    prod_sp = sum(x["cur"]["adSpend"] for x in ba.values())
    notes = ["Marketplace: UK (amazon.co.uk). Currency: GBP; every money figure on this page is in pounds sterling (£).",
             "This account has no data in the usual reporting connection this month, so every figure comes from the account's Amazon Ads and Seller Central reports held in its alternative reporting connection.",
             "Total sales are ordered product sales including VAT, by GMT day, for the whole seller account; ad figures are by Amazon Ads report date.",
             f"Ad history starts {info['first_ad']}. Before September 2026 ad figures are monthly; from September they are held per week, split at month and window edges, so every window total is exact."]
    if other:
        tops = ", ".join(f"{b} {gbp(v)}" for b, v in other.most_common(3))
        notes.append(f"The seller account also sells other brands: of {gbp(tot)} total sales in the last 30 days, {gbp(own)} ({own/tot*100:.0f}%) is {m['display_brand'].replace(' UK','')} ASINs; largest others: {tops}. Total sales and TACoS cover the whole account; the product-push file covers own-brand ASINs only.")
    early = sorted({r["campaign_name"] for mm in A.MONTHS for r in json.load(open(f"{raw}/camp_M{mm}.json")) if (r["cost"] or 0) > 0 and not r["campaign_name"].startswith("XPS")})
    if early and key == "nb":
        sp_early = sum(r["cost"] for mm in A.MONTHS for r in json.load(open(f"{raw}/camp_M{mm}.json")) if (r["cost"] or 0) > 0 and not r["campaign_name"].startswith("XPS"))
        notes.append(f"Ad spend before March 2026 ({gbp(sp_early)} in total since December 2025) is from {len(early)} older campaigns not named XPS, for other brands in the same seller account.")
    first_sale = min(d for d, v in info["days"].items() if float(v["sales"] or 0) > 0)
    if first_sale > cfg["l30"][0][:4] + "-01-01" or first_sale > "2025-01-31":
        notes.append(f"Seller sales history starts {first_sale}; months before that show no sales, and last-year comparisons cover only the months since then.")
    notes += ["Sponsored Brands video views are not in the source, so Sponsored Brands Video shows no spend and any video campaigns are counted under Sponsored Brands.",
              f"Search terms (Wasted Spend, Harvest): every Sponsored Products search term with a click in the conversion-complete window ({len(st):,} terms). The source does not say which campaign or ad group a term came from, so the campaign columns show '—' and the main source is the match type; match types are separated by pulling each match-type filter.",
              f"Search-term spend in the conversion-complete window is {gbp(info['st_lag'])} vs {gbp(info['sp_lag'])} in Sponsored Products campaign reports for the same days ({(info['st_lag']/info['sp_lag']-1)*100:+.1f}%).",
              "Auto targeting is reported per auto campaign (not per auto target group) in the zero-order target and coverage views. Exact coverage uses Exact keywords with impressions in the last 60 days.",
              f"Advertised-product figures use the ad spend attributed to each SKU: {gbp(prod_sp)} of {gbp(info['sp_l30'])} Sponsored Products spend in the last 30 days.",
              "Not available this month: placements, FBA inventory planning (weeks of cover, inbound, health), Brand Analytics Search Query Performance, Amazon budget recommendations and the live campaign list."]
    cfg["notes"] = notes; json.dump(cfg, open(cfgp, "w"), indent=1)

    env = dict(os.environ, XP_CURRENCY_SYMBOL="£")
    sh(["python3", f"{SCR}/compute_account.py", out], env)
    f = json.load(open(f"{out}/findings.json")); f["meta"]["na"] = NA; f["meta"]["currency"] = "GBP"
    json.dump(f, open(f"{out}/findings.json", "w"), indent=1, default=float)
    sh(["python3", f"{SCR}/bulk_actions.py", out], env)
    b = json.load(open(f"{out}/bulk.json"))
    b["negatives"]["rule"] += (" Not built this month: the search-term source has no campaign or ad-group attribution, so a negative cannot be placed in the ad groups where a term spent."
                               " The zero-order terms are listed in the Wasted Spend tables above.")
    b["harvest"]["rule"] += " ASIN assignment needs the source ad group or a Brand Analytics top ASIN; neither is in the data source for this account this month, so qualifying terms are listed, not filed."
    for x in b["harvest"]["excluded"]:
        if x["reason"] in ("no product ad found", "source ad group holds several ASINs"):
            x["reason"] = "source ad group not in the data source"
    b["sqp_harvest"]["rule"] += " Not built: " + NA["sqp"][len("Not available: "):]
    b["budgets"]["rule"] += " Not built: " + NA["budgets"][len("Not available: "):]
    json.dump(b, open(f"{out}/bulk.json", "w"), indent=1, default=float)
    sh(["python3", f"{SCR}/build_account_review.py", "--findings", f"{out}/findings.json", "--out", f"{out}/{m['slug']}.html"], env)


if __name__ == "__main__":
    main(sys.argv[1])
