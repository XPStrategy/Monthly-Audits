#!/usr/bin/env python3
"""XP Monthly Account Review, local scheduled runner (no Claude tokens).

Per account x market:
  1. Seller Central data from MerchantSpring (ms_sc.py): sc_monthly, sc_windows, ly_q4, inventory, sqp, bk_* files.
  2. Every ad report from the Amazon Ads API (reporting v3 + campaign lists + budget recommendations), loaded into a
     local DuckDB under the MAP table/column names, so the review's SQL runs unchanged.
  3. The review scripts: compute_account.py -> bulk_actions.py -> build_account_review.py -> qa_whitelabel.py.
  4. Account data sheet (sheet/data_sheet.py): full tables + formula tabs pushed to the account's Google Sheet.
  5. Page trimmed (first 10 rows, links to the sheet tabs), published to the hub (publish.py), one commit per batch.
  6. Slack: XP Performance Bot posts each new review in the client alert channel and a batch summary in #xps-alerts.

Windows are pinned to the 3rd of the month (window_day in review_config.json), so the 5th/10th/15th batches all
cover the same L30 (the last full month), like the Claude runs.

Usage (PowerShell, from C:\\XP\\xp_monthly_review):
  .\\run_review.bat --batch 1                                full scheduled batch (5th: 1, 10th: 2, 15th: 3)
  .\\run_review.bat --only "Advanced Bionutritionals"       one account (all its markets: --only "Badass Moto*")
  .\\run_review.bat --only "Advanced Bionutritionals" --no-publish --dry-slack     build only, Slack text to the log
  .\\run_review.bat --only "Advanced Bionutritionals" --skip-fetch                rebuild from the files already pulled
  .\\run_review.bat --windows                                print the date windows and stop
Read-only on Amazon: it never changes anything in an account.
"""
import argparse
import datetime as dt
import gzip
import json
import logging
import os
import re
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ms_sc          # noqa: E402
import notify         # noqa: E402
import publish        # noqa: E402
from sheet import data_sheet as DSH   # noqa: E402

HERE = Path(__file__).resolve().parent
REVIEW_CONFIG = HERE / "review_config.json"


def _repo_scripts():
    """Use the review scripts from the hub repo clone (always the latest), synced before anything runs.
    Falls back to the local scripts/ copy when the clone or the token is not set up."""
    try:
        rc = json.load(open(REVIEW_CONFIG, encoding="utf-8"))
        repo = Path(rc["github"]["repo_dir"])
        if (repo / "compute_account.py").exists():
            import publish as _P
            try:
                try:
                    tok = _P.token(rc["github"])
                except RuntimeError:
                    tok = None          # public repo: fetch works without a token
                _P.sync(repo, tok)
            except Exception as ex:   # offline or no token: build with the clone as it is
                print(f"[warn] hub repo not synced ({str(ex)[:160]}); using the clone as it is")
            return repo
    except Exception:
        pass
    return HERE / "scripts"


SCRIPTS = _repo_scripts()
PROSPECT = HERE / "prospect" / "scripts"
BOT_CONFIG = HERE.parent / "xp_budget_bot" / "config.json"
RUNS = HERE / "runs"
HISTORY = HERE / "history"
SEEDS = HERE / "history_seed"
TACOS_CONFIG = HERE.parent / "xp_tacos_bot" / "config.json"
LOG_PATH = HERE / "monthly_review.log"

sys.path.insert(0, str(SCRIPTS))
import sql_templates as S          # noqa: E402  (same windows and SQL as the MAP run)
import bulk_actions as BA          # noqa: E402

TOKEN_URL = "https://api.amazon.com/auth/o2/token"
API_BASE = {"NA": "https://advertising-api.amazon.com", "EU": "https://advertising-api-eu.amazon.com",
            "FE": "https://advertising-api-fe.amazon.com"}
REPORT_CT = "application/vnd.createasyncreportrequest.v3+json"
MAX_DAYS = 31            # Amazon: daily reports cover at most 31 days per request
RETENTION_DAYS = 93      # Amazon keeps ~95 days of report data
SC_FILES = ["sc_monthly", "sc_windows", "inventory", "sqp", "ly_q4", "bk_sc", "bk_sqp", "bk_skus"]   # from MerchantSpring
ADS_QUERIES = ["daily", "st_top", "waste_totals", "targets", "alloc", "campaigns", "products", "camp_bucket"]
BULK_QUERIES = ["bk_harvest", "bk_neg", "bk_pads", "bk_camps"]

# Local tables = MAP table names. Columns = Amazon Ads reporting v3 column names (MAP stores them as-is).
TEXT, NUM, DATE = "VARCHAR", "DOUBLE", "DATE"
TABLES = {
    "sponsored_products_campaigns": {
        "adProduct": "SPONSORED_PRODUCTS", "reportTypeId": "spCampaigns", "groupBy": ["campaign"], "history": True,
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "campaignStatus": TEXT,
                 "campaignBudgetAmount": NUM, "cost": NUM, "sales14d": NUM, "purchases14d": NUM, "clicks": NUM,
                 "impressions": NUM}},
    "sponsored_products_campaign_placements": {
        "adProduct": "SPONSORED_PRODUCTS", "reportTypeId": "spCampaigns", "groupBy": ["campaign", "campaignPlacement"],
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "placementClassification": TEXT,
                 "cost": NUM, "sales14d": NUM, "purchases14d": NUM, "clicks": NUM, "impressions": NUM}},
    "sponsored_products_search_terms": {
        "adProduct": "SPONSORED_PRODUCTS", "reportTypeId": "spSearchTerm", "groupBy": ["searchTerm"],
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "adGroupId": TEXT, "adGroupName": TEXT,
                 "keywordId": TEXT, "keyword": TEXT, "keywordType": TEXT, "matchType": TEXT, "targeting": TEXT,
                 "searchTerm": TEXT, "keywordBid": NUM, "cost": NUM, "sales14d": NUM, "purchases14d": NUM,
                 "clicks": NUM, "impressions": NUM}},
    "sponsored_products_product_ads": {
        "adProduct": "SPONSORED_PRODUCTS", "reportTypeId": "spAdvertisedProduct", "groupBy": ["advertiser"],
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "adGroupId": TEXT, "adGroupName": TEXT,
                 "advertisedAsin": TEXT, "advertisedSku": TEXT, "cost": NUM, "sales14d": NUM, "purchases14d": NUM,
                 "clicks": NUM, "impressions": NUM, "sales7d": NUM, "purchases7d": NUM, "unitsSoldClicks7d": NUM}},
    "sponsored_brands_campaigns": {
        "adProduct": "SPONSORED_BRANDS", "reportTypeId": "sbCampaigns", "groupBy": ["campaign"], "history": True,
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "campaignStatus": TEXT,
                 "campaignBudgetAmount": NUM, "cost": NUM, "sales": NUM, "purchases": NUM, "clicks": NUM,
                 "impressions": NUM, "video5SecondViews": NUM, "videoFirstQuartileViews": NUM}},
    "sponsored_brands_keywords": {
        "adProduct": "SPONSORED_BRANDS", "reportTypeId": "sbTargeting", "groupBy": ["targeting"],
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "adGroupId": TEXT, "adGroupName": TEXT,
                 "keywordId": TEXT, "keywordText": TEXT, "matchType": TEXT, "cost": NUM, "sales": NUM,
                 "purchases": NUM, "clicks": NUM, "impressions": NUM}},
    "sponsored_display_campaigns": {
        "adProduct": "SPONSORED_DISPLAY", "reportTypeId": "sdCampaigns", "groupBy": ["campaign"], "history": True,
        "cols": {"date": DATE, "campaignId": TEXT, "campaignName": TEXT, "campaignStatus": TEXT,
                 "campaignBudgetAmount": NUM, "cost": NUM, "sales": NUM, "purchases": NUM, "clicks": NUM,
                 "impressions": NUM}},
}
# Columns Amazon may refuse on some accounts: dropped and retried, filled as NULL locally.
OPTIONAL_COLS = {"keywordType", "keywordBid", "video5SecondViews", "videoFirstQuartileViews", "campaignBudgetAmount",
                 "advertisedSku", "targeting", "keyword", "sales7d", "purchases7d", "unitsSoldClicks7d"}

LIVE_LISTS = [  # (endpoint, media type, response key, output file, state filter)
    ("/sp/campaigns/list", "spCampaign", "campaigns", "live_campaigns", ["ENABLED", "PAUSED"]),
    ("/sp/adGroups/list", "spAdGroup", "adGroups", "live_ad_groups", ["ENABLED", "PAUSED"]),
    ("/sp/keywords/list", "spKeyword", "keywords", "live_keywords", ["ENABLED"]),
    ("/sp/negativeKeywords/list", "spNegativeKeyword", "negativeKeywords", "live_negatives", ["ENABLED"]),
    ("/sp/campaignNegativeKeywords/list", "spCampaignNegativeKeyword", "campaignNegativeKeywords", "live_negatives", ["ENABLED"]),
    ("/sp/negativeTargets/list", "spNegativeTargetingClause", "negativeTargetingClauses", "live_neg_targets", ["ENABLED"]),
    ("/sp/targets/list", "spTargetingClause", "targetingClauses", "live_targets", ["ENABLED"]),
    ("/sp/productAds/list", "spProductAd", "productAds", "live_product_ads", ["ENABLED", "PAUSED"]),
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler(LOG_PATH, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
log = logging.getLogger("monthly_review")


def load_json(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def dump_json(obj, p):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, default=str)


# ------------------------------------------------------------------ Amazon Ads API
class Ads:
    def __init__(self, amazon, profile, region=None):
        self.a, self.profile = amazon, str(profile)
        self.base = API_BASE[region or amazon.get("region", "NA")]
        self.token, self.token_at, self.last = None, 0, 0.0

    def _token(self):
        if not self.token or time.time() - self.token_at > 3000:
            r = requests.post(TOKEN_URL, timeout=30, data={
                "grant_type": "refresh_token", "refresh_token": self.a["refresh_token"],
                "client_id": self.a["client_id"], "client_secret": self.a["client_secret"]})
            r.raise_for_status()
            self.token, self.token_at = r.json()["access_token"], time.time()
        return self.token

    def call(self, method, path, body=None, ctype=None, accept=None, ok=(200,), gap=1.0):
        for attempt in range(10):
            wait = gap - (time.time() - self.last)
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            h = {"Authorization": "Bearer " + self._token(), "Amazon-Advertising-API-ClientId": self.a["client_id"],
                 "Amazon-Advertising-API-Scope": self.profile}
            if ctype:
                h["Content-Type"] = ctype
            if accept:
                h["Accept"] = accept
            try:
                r = requests.request(method, self.base + path, json=body, headers=h, timeout=120)
            except requests.exceptions.RequestException as ex:
                pause = min(20 * (attempt + 1), 120)
                log.warning("    network error (%s), retrying in %ds", type(ex).__name__, pause)
                time.sleep(pause)
                continue
            if r.status_code in ok:
                return r
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(min(int(r.headers.get("Retry-After", 0) or 0) or 5 * (attempt + 1), 60))
                continue
            return r   # caller decides (400 invalid column, 425 duplicate, 401 access)
        raise RuntimeError(f"{path}: too many retries")


def chunks(d0, d1, size=MAX_DAYS):
    out, s = [], d0
    while s <= d1:
        e = min(s + dt.timedelta(days=size - 1), d1)
        out.append((s, e)); s = e + dt.timedelta(days=1)
    return out


def request_report(api, table, spec, d0, d1, cols):
    body = {"name": f"xp-mr {table} {d0}..{d1}", "startDate": d0.isoformat(), "endDate": d1.isoformat(),
            "configuration": {"adProduct": spec["adProduct"], "groupBy": spec["groupBy"], "columns": cols,
                              "reportTypeId": spec["reportTypeId"], "timeUnit": "DAILY", "format": "GZIP_JSON"}}
    while True:
        r = api.call("POST", "/reporting/reports", body, ctype=REPORT_CT, ok=(200, 202))
        if r.status_code in (200, 202):
            return r.json()["reportId"], cols
        if r.status_code == 425:     # duplicate of a report already queued: reuse it
            m = re.search(r"[0-9a-f]{8}-[0-9a-f-]{27}", r.text)
            if m:
                return m.group(0), cols
        if r.status_code == 400 and "retention start date" in r.text:
            m = re.search(r"retention start date \((\d{4}-\d{2}-\d{2})\)", r.text)
            if m:
                keep = dt.date.fromisoformat(m.group(1))
                if keep > d1:
                    log.info("    %s %s..%s is older than Amazon keeps for this report (from %s), skipped", table, d0, d1, keep)
                    return None, cols
                log.info("    %s: Amazon keeps data from %s, starting there", table, keep)
                d0 = keep
                body["startDate"] = d0.isoformat()
                continue
        if r.status_code == 400:
            bad = [c for c in cols if c in OPTIONAL_COLS and c in r.text]
            if bad:
                log.warning("    %s: Amazon refused column(s) %s, retrying without them", table, bad)
                cols = [c for c in cols if c not in bad]
                body["configuration"]["columns"] = cols
                continue
        raise RuntimeError(f"report {table} {d0}..{d1}: {r.status_code} {r.text[:400]}")


def fetch_reports(api, raw_dir, W, run_date, refresh=False):
    """Queue every report chunk, then poll and download. Cached per chunk in raw_dir."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    L1 = dt.date.fromisoformat(W["L1"])
    main0 = min(dt.date.fromisoformat(W["P0"]), dt.date.fromisoformat(W["W0"]))
    hist0 = max(dt.date.fromisoformat(W["H0"]), today - dt.timedelta(days=RETENTION_DAYS))
    pending = []
    for table, spec in TABLES.items():
        d0 = min(main0, hist0) if spec.get("history") else main0
        d0 = max(d0, today - dt.timedelta(days=RETENTION_DAYS))
        for c0, c1 in chunks(d0, L1):
            f = raw_dir / f"{table}__{c0}__{c1}.json.gz"
            if f.exists() and not refresh:
                continue
            rid, cols = request_report(api, table, spec, c0, c1, list(spec["cols"]))
            if rid is None:
                f.write_bytes(gzip.compress(b"[]"))      # nothing Amazon can return for this range
                continue
            pending.append({"table": table, "id": rid, "file": f, "cols": cols, "range": f"{c0}..{c1}"})
            log.info("    queued %-40s %s", table, f"{c0}..{c1}")
    t_start = time.time()
    while pending:
        time.sleep(15)
        for p in list(pending):
            r = api.call("GET", f"/reporting/reports/{p['id']}", accept=REPORT_CT, gap=0.5)
            if r.status_code != 200:
                raise RuntimeError(f"report status {p['table']}: {r.status_code} {r.text[:300]}")
            j = r.json(); st = j.get("status")
            if st == "COMPLETED":
                data = requests.get(j["url"], timeout=300).content
                p["file"].write_bytes(data)
                n = len(json.loads(gzip.decompress(data) or b"[]"))
                log.info("    done   %-40s %s  %d rows", p["table"], p["range"], n)
                pending.remove(p)
            elif st == "FAILURE":
                raise RuntimeError(f"report {p['table']} {p['range']} failed: {j.get('failureReason')}")
        if pending and time.time() - t_start > 3600:
            raise RuntimeError(f"{len(pending)} reports still pending after 60 minutes; re-run later (finished chunks are cached)")
        if pending:
            log.info("    waiting on %d report(s)...", len(pending))


def list_all(api, path, media, key, states):
    ct = f"application/vnd.{media}.v3+json"
    body, out = {"maxResults": 1000, "stateFilter": {"include": states}}, []
    while True:
        r = api.call("POST", path, body, ctype=ct, accept=ct, gap=0.6)
        if r.status_code != 200:
            raise RuntimeError(f"{path}: {r.status_code} {r.text[:300]}")
        j = r.json(); out += j.get(key, [])
        if not j.get("nextToken"):
            return out
        body["nextToken"] = j["nextToken"]


def fetch_live(api, acct):
    """Live SP state for the bulk files (same shape as MAP list_resources)."""
    merged = {}
    try:
        for path, media, key, name, states in LIVE_LISTS:
            items = list_all(api, path, media, key, states)
            merged.setdefault(name, []).extend(items)
            log.info("    live %-26s %6d", name, len(items))
    except RuntimeError as ex:
        log.warning("    live campaign lists not available (%s). Bulk files are checked against report data only.", ex)
        return False
    for name, items in merged.items():
        dump_json(items, acct / f"{name}.json")
    return True


def fetch_budget_recs(api, acct, camps, L1):
    """Budget-constrained campaigns: top 50 enabled SP campaigns by L30 spend still serving."""
    recent = (dt.date.fromisoformat(L1) - dt.timedelta(days=3)).isoformat()
    top = [c for c in camps if c["ad_type"] == "SP" and c.get("status") == "ENABLED" and str(c.get("last_date", ""))[:10] >= recent]
    ids = [str(c["campaign_id"]) for c in sorted(top, key=lambda c: -(c["spd_l30"] or 0))[:50]]
    out = {"window": None, "checked": len(ids), "constrained": []}
    if not ids:
        dump_json(out, acct / "budget_recs.json"); return out
    ct = "application/vnd.budgetrecommendation.v3+json"
    r = api.call("POST", "/sp/campaigns/budgetRecommendations", {"campaignIds": ids}, ctype=ct, accept=ct, ok=(200, 207))
    if r.status_code not in (200, 207):
        log.warning("    budget recommendations not available (%s %s)", r.status_code, r.text[:200])
        out["checked"] = 0; dump_json(out, acct / "budget_recs.json"); return out
    j = r.json(); dump_json(j, acct / "budget_recs_api_raw.json")
    for x in j.get("budgetRecommendationsSuccessResults", []):
        m = x.get("sevenDaysMissedOpportunities") or {}
        tib = m.get("percentTimeInBudget")
        if tib is None:
            continue
        tib = tib / 100 if tib > 1 else tib           # Amazon reports 0-100; the review uses 0-1
        if out["window"] is None and m.get("startDate"):
            out["window"] = f"{m['startDate']} to {m.get('endDate')}"
        if 0 <= tib < 1:
            out["constrained"].append({
                "campaign_id": str(x.get("campaignId")), "suggested": x.get("suggestedBudget"), "tib": tib,
                "missed_clicks_lo": m.get("estimatedMissedClicksLower") or 0, "missed_clicks_hi": m.get("estimatedMissedClicksUpper") or 0,
                "missed_sales_lo": m.get("estimatedMissedSalesLower") or 0, "missed_sales_hi": m.get("estimatedMissedSalesUpper") or 0})
    dump_json(out, acct / "budget_recs.json")
    log.info("    budget recs: %d checked, %d constrained", out["checked"], len(out["constrained"]))
    return out


# ------------------------------------------------------------------ local database
def build_db(raw_dir, db_path):
    import duckdb
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    for table, spec in TABLES.items():
        cols = spec["cols"]
        nd = raw_dir / f"_{table}.ndjson"
        n = 0
        with open(nd, "w", encoding="utf-8") as out:
            for f in sorted(raw_dir.glob(f"{table}__*.json.gz")):
                for row in json.loads(gzip.decompress(f.read_bytes()) or b"[]"):
                    rec = {}
                    for c, t in cols.items():
                        v = row.get(c)
                        rec[c] = (str(v) if v is not None else None) if t == TEXT else v
                    if rec.get("date"):
                        rec["date"] = str(rec["date"])[:10]
                    if table == "sponsored_products_search_terms" and not rec.get("keywordType"):
                        rec["keywordType"] = rec.get("matchType")      # same values when keywordType is refused
                    out.write(json.dumps(rec) + "\n"); n += 1
        colspec = "{" + ", ".join(f"'{c}': '{t}'" for c, t in cols.items()) + "}"
        if n:
            con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_json('{nd.as_posix()}', format='newline_delimited', columns={colspec})")
        else:
            con.execute(f"CREATE TABLE {table} ({', '.join(f'{c} {t}' for c, t in cols.items())})")
        nd.unlink()
        log.info("    table %-40s %8d rows", table, n)
    return con


def query(con, sql):
    cur = con.execute(sql)
    names = [d[0] for d in cur.description]
    rows = []
    for rec in cur.fetchall():
        r = {}
        for k, v in zip(names, rec):
            if k == "pad":
                continue
            if isinstance(v, Decimal):
                v = float(v)
            elif isinstance(v, (dt.date, dt.datetime)):
                v = v.isoformat()[:10] if isinstance(v, dt.date) and not isinstance(v, dt.datetime) else v.isoformat()
            r[k] = v
        rows.append(r)
    return rows


def term_regex(terms):
    return "|".join(re.escape(t.lower()).replace("'", "''") for t in terms if t.strip()) or "^$"


def platform_scripts():
    """The repo scripts use strftime('%-d') (Linux). On Windows run patched copies ('%#d'); the scripts folder stays identical to the repo."""
    if os.name != "nt":
        return SCRIPTS
    out = HERE / "_scripts_win"
    out.mkdir(exist_ok=True)
    for f in SCRIPTS.glob("*.py"):
        (out / f.name).write_text(f.read_text(encoding="utf-8").replace("%-d", "%#d"), encoding="utf-8")
    return out


def hist_key(acfg):
    mk = acfg.get("marketplace") or "US"
    return acfg["client"] + ("" if mk == "US" else "-" + mk.lower())


def seed_rows(seed_file, before):
    """Monthly ad totals from the last Claude-built page (history_seed/<key>.json), spread evenly over each month's days,
    for dates before the first day the Ads API returns. Used once, when the account has no history file yet."""
    if not seed_file.exists():
        return []
    rows = []
    for m in load_json(seed_file)["months"]:
        y, mo = int(m["month"][:4]), int(m["month"][5:7])
        d0 = dt.date(y, mo, 1); d1 = (d0.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        n = (d1 - d0).days
        d = d0
        while d < d1 and d.isoformat() < before:
            rows.append({"ad_type": "SP", "date": d.isoformat(), "cost": m["cost"] / n, "sales": m["sales"] / n,
                         "orders": m["orders"] / n, "clicks": m["clicks"] / n, "impressions": m["impressions"] / n})
            d += dt.timedelta(days=1)
    return rows


def merge_history(key, daily_rows, H0, L1):
    """24-month ad trend: Amazon keeps ~95 days, so each run's daily rows are added to a local history file.
    First run: seeded from the monthly totals of the last published page. Dates covered by this run replace older rows."""
    hdir = HISTORY / key; hdir.mkdir(parents=True, exist_ok=True)
    hp = hdir / "daily.json"
    fam = lambda t: "SB" if t in ("SB", "SBV") else t     # SB / SB Video share one report
    first_local = {}
    for r in daily_rows:
        k = fam(r["ad_type"]); first_local[k] = min(first_local.get(k, "9999"), r["date"])
    old = []
    if hp.exists():
        old = load_json(hp)
        old = old.get("data", []) if isinstance(old, dict) else old
    # months older than anything on file come from the seed (monthly totals of the last Claude-built page)
    first_known = min([r["date"] for r in old] + list(first_local.values()) + ["9999"])
    seeded = seed_rows(SEEDS / f"{key}.json", first_known)
    if seeded:
        old = seeded + old
        log.info("    history: %d months before %s seeded from the last published page", len({r['date'][:7] for r in seeded}), first_known)
    keep = [r for r in old if r["date"] < first_local.get(fam(r["ad_type"]), "9999")]
    merged = sorted(keep + daily_rows, key=lambda r: (r["date"], r["ad_type"]))
    dump_json(merged, hp)
    log.info("    history: %d days on file (%s to %s)", len({r['date'] for r in merged}),
             merged[0]["date"] if merged else "-", merged[-1]["date"] if merged else "-")
    return [r for r in merged if H0 <= r["date"] <= L1]


def find_profile(amazon, region, country, name):
    """Ads profile id by marketplace and account name, from the profiles this login can see."""
    r = requests.post(TOKEN_URL, timeout=30, data={"grant_type": "refresh_token", "refresh_token": amazon["refresh_token"],
                                                   "client_id": amazon["client_id"], "client_secret": amazon["client_secret"]})
    r.raise_for_status()
    h = {"Authorization": "Bearer " + r.json()["access_token"], "Amazon-Advertising-API-ClientId": amazon["client_id"]}
    p = requests.get(API_BASE[region] + "/v2/profiles", headers=h, timeout=60)
    p.raise_for_status()
    want = {"UK": ("UK", "GB")}.get(country, (country,))
    hits = [x for x in p.json() if x.get("countryCode") in want and x.get("accountInfo", {}).get("type") != "agency"
            and name.lower() in (x.get("accountInfo", {}).get("name") or "").lower()]
    return str(hits[0]["profileId"]) if len(hits) == 1 else None, [x.get("accountInfo", {}).get("name") for x in hits]


def resolve_profile(key, acfg, bot):
    if acfg.get("profile_id"):
        return str(acfg["profile_id"]), None
    mk = acfg.get("marketplace") or "US"
    if mk == "US" and acfg.get("bot_name") and bot["accounts"].get(acfg["bot_name"]):
        return str(bot["accounts"][acfg["bot_name"]][0]), None
    if acfg.get("profile_name"):
        try:
            pid, names = find_profile(bot["amazon"], acfg.get("ads_region") or "NA", mk, acfg["profile_name"])
        except Exception as ex:
            return None, f"Ads profile lookup failed ({str(ex)[:120]})"
        if pid:
            return pid, None
        return None, (f"no Ads profile named like '{acfg['profile_name']}' in {mk}" if not names else
                      f"{len(names)} Ads profiles match '{acfg['profile_name']}' in {mk}: set profile_id")
    return None, "no Ads profile (set profile_id in review_config.json)"


def day_label(d):
    return f"{d:%b} {d.day}"


# ------------------------------------------------------------------ run one account
def run_account(key, acfg, amazon, profile, run_date, a, ms, gcfg):
    W = S.windows(run_date)
    month = run_date[:7]
    hk = hist_key(acfg)
    mk = acfg.get("marketplace") or "US"
    acct = RUNS / month / hk
    raw = acct / "raw"
    acct.mkdir(parents=True, exist_ok=True)
    log.info("== %s  (%s, profile %s, windows from %s, L30 %s..%s)", key, mk, profile, run_date, W["L0"], W["L1"])
    res = {"account": acfg.get("bot_name") or key.split("|")[0], "key": key, "marketplace": mk, "client": acfg["client"],
           "brand": acfg["display_brand"], "status": "error", "run_date": run_date, "month": month}

    # 1. Seller Central data from MerchantSpring
    ms_sum, ms_err = None, None
    if acfg.get("merchantspring") and ms:
        log.info("  1/6 Seller Central data (MerchantSpring)")
        try:
            ms_sum = ms_sc.run(acct, acfg["merchantspring"], W, ms, marketplace=mk, raw_cache=a.skip_fetch)
            log.info("    MerchantSpring: %s calls, %s days, %s ASINs, SQP %s ASINs", ms_sum.get("calls"), ms_sum.get("days"),
                     ms_sum.get("asins"), ms_sum.get("sqp_asins"))
        except Exception as ex:
            ms_err = str(ex)[:300]
            log.warning("    MerchantSpring pull failed (%s); the review is ads-only", ms_err)
    brand_terms = list(acfg.get("brand_terms", []))
    if acfg.get("auto_brand_terms") and (acct / "ms_raw" / "products_l30.json").exists():
        for x in load_json(acct / "ms_raw" / "products_l30.json").values():
            b = (x.get("brand") or "").strip().lower()
            if len(b) >= 3 and b not in brand_terms:
                brand_terms.append(b)
    notes = list(acfg.get("notes", []))
    if ms_sum and not ms_sum.get("vendor"):
        notes.append("Total sales, units, sessions, stock and Search Query Performance come from MerchantSpring (Seller Central data). "
                     "Sessions by ASIN, inbound and reserved stock and FBA health are not in that feed, so they are blank.")
    elif ms_sum and ms_sum.get("vendor"):
        notes.append("Vendor Central account: total sales and units come from MerchantSpring (vendor sales); sessions, stock and SQP are not available.")

    cfg = S.init_config(str(acct / "config.json"), run_date, slug=hk, marketplace=mk, display_brand=acfg["display_brand"],
                        ads_account_id=profile, sp_account_id=None, brand_terms=brand_terms,
                        competitor_terms=acfg.get("competitor_terms", []), product_terms=acfg.get("product_terms", []), notes=notes)
    if mk != "US":
        cfg["currency"] = acfg.get("currency")
    seed_p = SEEDS / f"{hk}.json"
    ad_src = (load_json(seed_p).get("ad_source") or "") if seed_p.exists() else ""
    if "Amazon Marketing Cloud (" in ad_src:     # earlier months came from AMC: say so under the 24-month ad chart
        cfg["ad_history_note"] = "Ad metrics by month: " + ad_src[ad_src.index("Amazon Marketing Cloud ("):].rstrip(".") + "."
    json.dump(cfg, open(acct / "config.json", "w"), indent=1)
    api = Ads(amazon, profile, acfg.get("ads_region"))

    # 2. Amazon Ads reports + local database + review queries
    if not a.skip_fetch:
        log.info("  2/6 Amazon Ads reports")
        fetch_reports(api, raw, W, run_date, refresh=a.refresh)
    con = build_db(raw, acct / "ads.duckdb")
    for q in ADS_QUERIES:
        rows = query(con, S.render(q, pad=1, big=1, w=W))
        if q == "daily":
            rows = merge_history(hk, rows, W["H0"], W["L1"])
        dump_json({"status": "success", "data": rows}, acct / f"{q}.json")
        log.info("    %-14s %6d rows", q, len(rows))
    rows = query(con, S.render_strategy(term_regex(cfg["brand_terms"]), term_regex(cfg["competitor_terms"]), W))
    dump_json({"status": "success", "data": rows}, acct / "strategy.json")
    for q in BULK_QUERIES:
        rows = query(con, BA.BULK_SQL[q].format(ASINS="''", **W))
        dump_json({"status": "success", "data": rows}, acct / f"{q}.json")
    con.close()
    if not a.skip_fetch:
        log.info("  3/6 budget recommendations + live campaign lists")
        fetch_budget_recs(api, acct, load_json(acct / "campaigns.json")["data"], W["L1"])
        fetch_live(api, acct)
    missing_sc = [f for f in SC_FILES if not (acct / f"{f}.json").exists()]

    # 3. review scripts
    log.info("  4/6 compute, bulk files, page")
    env = dict(os.environ, PYTHONUTF8="1", XP_AUDIT_SCRIPTS=str(PROSPECT))
    sdir = platform_scripts()
    py = sys.executable
    html = acct / f"{acfg['display_brand'].replace(' ', '_')}_Monthly_Account_Review.html"
    steps = [[py, str(sdir / "compute_account.py"), str(acct)],
             [py, str(sdir / "bulk_actions.py"), str(acct)],
             [py, str(sdir / "build_account_review.py"), "--findings", str(acct / "findings.json"), "--out", str(html)],
             [py, str(PROSPECT / "qa_whitelabel.py"), str(html)]]
    qa_ok = True
    for cmd in steps:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        (acct / f"log_{Path(cmd[1]).stem}.txt").write_text(r.stdout + r.stderr, encoding="utf-8")
        if r.returncode != 0:
            if "qa_whitelabel" in cmd[1]:
                qa_ok = False
                log.warning("    QA failed, see %s", acct / "log_qa_whitelabel.txt")
                continue
            log.error("    %s failed:\n%s", Path(cmd[1]).name, (r.stdout + r.stderr)[-2500:])
            res.update(step=Path(cmd[1]).name, error=f"{Path(cmd[1]).name} failed")
            return res

    f = load_json(acct / "findings.json")
    lv = {k: sum(1 for x in f["alerts"] if x["level"] == k) for k in ("high", "watch", "info")}
    page_file = f"{month}.html" if acfg.get("page", "month") == "month" else f"{month}-{mk.lower()}.html"
    page_url = f"{publish.PAGES_BASE}/accounts/{acfg['slug']}/{page_file}"

    # 4. account data sheet workbook (full tables). publish_mode "claude": Claude uploads it as the month's Google Sheet,
    #    trims and links the page and publishes. publish_mode "pc": pushed here with a service account.
    sheet_url, sheet_err, xlsx = None, None, None
    if ms_sum and ms_sum.get("sheet") and not a.no_sheet:
        log.info("  5/6 account data sheet")
        try:
            meta = {"brand": acfg["display_brand"], "label": f"{acfg['display_brand']} {mk}", "marketplace": mk,
                    "currency": acfg.get("currency") or "USD", "month": month, "page_url": page_url, "lcm": W["LCM"],
                    "run_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M") + " (scheduled)"}
            xp, counts = DSH.build(acct, html, meta, ms_sum)
            xlsx = str(xp)
            log.info("    workbook %s  %s", xp.name, counts)
            if gcfg["mode"] == "pc" and not a.no_publish and acfg.get("sheet_id"):
                gids, how = DSH.push(gcfg["service_account_file"], acfg["sheet_id"], xp)
                publish.patch_page(gcfg["repo_dir"], html, acfg["sheet_id"], gids)
                sheet_url = f"https://docs.google.com/spreadsheets/d/{acfg['sheet_id']}/edit"
                log.info("    sheet updated (%s); page trimmed and linked", how)
        except Exception as ex:
            sheet_err = str(ex)[:300]
            log.warning("    data sheet step failed (%s); the page keeps its full tables", sheet_err)
    elif not (ms_sum and ms_sum.get("sheet")):
        sheet_err = "no data sheet (no Seller Central data this run)"

    rec = f["reconciliation"]
    bulk = load_json(acct / "bulk.json") if (acct / "bulk.json").exists() else {}
    L0, L1 = dt.date.fromisoformat(W["L0"]), dt.date.fromisoformat(W["L1"])
    res.update({"status": "ok", "slug": acfg["slug"], "html": str(html), "qa_passed": qa_ok, "seller_central": not missing_sc,
                "missing_sc_files": missing_sc, "ms_error": ms_err, "alerts": lv,
                "lead_alert": f["alerts"][0]["text"] if f["alerts"] else None, "reconciliation": rec,
                "bulk_files": sorted(p.name for p in (acct / "bulk").glob("*.xlsx")) if (acct / "bulk").exists() else [],
                "bulk_rows": {k: len(v["included"]) for k, v in bulk.items() if isinstance(v, dict) and "included" in v},
                "sheet_url": sheet_url, "sheet_error": sheet_err, "xlsx": xlsx, "bulk_dir": str(acct / "bulk"),
                "page_url": page_url, "page_file": page_file, "page": acfg.get("page", "month"),
                "sheet_title": f"[DATA] {acfg['display_brand']} {mk} {month} - XP Strategy",
                "drive_folder": acfg.get("drive_folder"), "l30": f"{day_label(L0)} – {day_label(L1)}, {L1.year}",
                "note": f"Run {day_label(dt.date.today())}, {dt.date.today().year} · L30 {day_label(L0)} – {day_label(L1)} · scheduled"})
    dump_json(res, acct / "status.json")
    log.info("    alerts High %d / Watch %d / Info %d | QA %s | SC %s | sheet %s", lv["high"], lv["watch"], lv["info"],
             "pass" if qa_ok else "FAIL", "yes" if not missing_sc else "no", "yes" if sheet_url else "no")
    return res


def pick(rc, a):
    acc = {k: v for k, v in rc["accounts"].items() if v.get("enabled", True)}
    if a.all:
        return list(acc)
    if a.batch:
        return [k for k, v in acc.items() if v.get("batch") == a.batch]
    out = []
    for n in [n.strip() for n in (a.only or "").split(",") if n.strip()]:
        if n.endswith("*"):
            out += [k for k in acc if k == n[:-1] or k.startswith(n[:-1] + "|")]
        elif n in acc:
            out.append(n)
        else:
            log.error("%s is not in review_config.json", n)
    return out


def post_slack(rc, bot, tacos, results, batch, month_label, dry):
    """XP Performance Bot: one message per account in its client alert channel + one batch summary in #xps-alerts."""
    token = (tacos.get("slack") or {}).get("bot_token")
    if not token and not dry:
        log.warning("No XP Performance Bot token in %s: Slack skipped", TACOS_CONFIG); return
    sl = notify.Slack(token, dry=dry)
    chans = bot.get("channels") or {}; fb = bot.get("fallback_channels") or {}
    by_acct = {}
    for r in results:
        if r.get("status") == "ok" and r.get("url"):
            by_acct.setdefault(r["account"], []).append(r)
    for acct_name, rows in by_acct.items():
        ch = chans.get(acct_name) or fb.get(acct_name)
        if ch:
            sl.post(ch, notify.client_message(rows[0]["brand"], month_label, rows))
        else:
            log.info("    %s: no client alert channel in the budget bot config; summary only", acct_name)
    sl.post(rc["slack"]["alerts_channel"], notify.batch_message(batch, month_label, results, dry=dry))


def outbox_path(month, tag):
    return RUNS / month / f"outbox_{tag}.json"


def notify_published(rc, bot, tacos, month, tag, dry):
    """After Claude published the batch (it writes outbox_<tag>_published.json next to the outbox), post to Slack once."""
    ob, pub, done = outbox_path(month, tag), RUNS / month / f"outbox_{tag}_published.json", RUNS / month / f"outbox_{tag}_notified.json"
    if not ob.exists():
        log.info("No outbox for %s %s yet: nothing to post", month, tag); return
    if done.exists():
        log.info("Batch %s %s already posted to Slack (%s)", month, tag, done.name); return
    if not pub.exists():
        log.warning("Batch %s %s is built but not published yet (no %s): Slack waits for the next check", month, tag, pub.name); return
    box, p = load_json(ob), load_json(pub)
    by_key = {x["key"]: x for x in p.get("published", [])}
    failed = {x["key"]: x.get("error") for x in p.get("failed", [])}
    results = []
    for r in box["results"]:
        r = dict(r)
        if r["key"] in by_key:
            r["url"] = by_key[r["key"]].get("url"); r["sheet_url"] = by_key[r["key"]].get("sheet_url")
        elif r.get("status") == "ok":
            r["status"], r["error"] = "error", failed.get(r["key"], "not published")
        results.append(r)
    post_slack(rc, bot, tacos, results, box.get("batch") or "manual", box["month_label"], dry)
    if not dry:
        dump_json({"posted_at": dt.datetime.now().isoformat(timespec="seconds"), "accounts": len(by_key)}, done)
    log.info("Slack posted for %s %s: %d published, %d not", month, tag, len(by_key), len(results) - len(by_key))


def main():
    ap = argparse.ArgumentParser(description="XP Monthly Account Review, scheduled local run")
    ap.add_argument("--only", help='account key(s) as in review_config.json, comma separated; "Name*" = all its markets')
    ap.add_argument("--batch", type=int, choices=[1, 2, 3], help="scheduled batch (1 = 5th, 2 = 10th, 3 = 15th)")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--run-date", help="date the windows are computed from (default: this month's window_day)")
    ap.add_argument("--skip-fetch", action="store_true", help="rebuild from the reports already pulled")
    ap.add_argument("--refresh", action="store_true", help="pull every report again, ignoring the cache")
    ap.add_argument("--no-sheet", action="store_true", help="skip the account data sheet workbook")
    ap.add_argument("--no-publish", action="store_true", help="build only: no outbox for Claude, no Slack")
    ap.add_argument("--notify", action="store_true", help="post the batch to Slack once Claude has published it")
    ap.add_argument("--dry-slack", action="store_true", help="write the Slack messages to the log instead of posting")
    ap.add_argument("--windows", action="store_true", help="print the date windows and stop")
    a = ap.parse_args()
    rc = load_json(REVIEW_CONFIG)
    run_date = a.run_date or dt.date.today().replace(day=int(rc.get("window_day", 3))).isoformat()
    if a.windows:
        print(json.dumps(S.windows(run_date), indent=1)); return
    bot = load_json(BOT_CONFIG)
    tacos = load_json(TACOS_CONFIG) if TACOS_CONFIG.exists() else {}
    month = run_date[:7]
    month_label = dt.date.fromisoformat(run_date).strftime("%B %Y")
    tag = f"b{a.batch}" if a.batch else "manual"
    if a.batch and month < rc.get("first_month", "0000-00"):
        log.info("Scheduled batches start in %s (review_config.json first_month); nothing to do for %s", rc["first_month"], month); return
    if a.notify:
        notify_published(rc, bot, tacos, month, tag, a.dry_slack); return
    keys = pick(rc, a)
    if not keys:
        sys.exit('Pick accounts: --batch 1, --only "Advanced Bionutritionals" or --all')
    ms_key = os.environ.get("MS_API_KEY") or (tacos.get("merchantspring") or {}).get("api_key")
    ms = ms_sc.MS(ms_key) if ms_key else None
    if not ms:
        log.warning("No MerchantSpring API key (MS_API_KEY or xp_tacos_bot config): reviews will be ads-only")
    gcfg = {"mode": rc.get("publish_mode", "claude"), "service_account_file": (rc.get("google") or {}).get("service_account_file"),
            "repo_dir": rc["github"]["repo_dir"]}
    log.info("Monthly reviews: %d account-market(s), windows from %s%s, publish by %s", len(keys), run_date,
             f", batch {a.batch}" if a.batch else "", gcfg["mode"])

    results = []
    for k in keys:
        acfg = rc["accounts"][k]
        profile, why = resolve_profile(k, acfg, bot)
        if not profile:
            log.error("%s skipped: %s", k, why)
            results.append({"account": acfg.get("bot_name") or k.split("|")[0], "key": k, "marketplace": acfg.get("marketplace"),
                            "status": "skipped", "error": why}); continue
        try:
            results.append(run_account(k, acfg, bot["amazon"], profile, run_date, a, ms, gcfg))
        except Exception as ex:   # one account failing never stops the batch
            log.exception("%s failed: %s", k, ex)
            results.append({"account": acfg.get("bot_name") or k.split("|")[0], "key": k, "marketplace": acfg.get("marketplace"),
                            "status": "error", "error": str(ex)[:300]})
    for r in results:
        if r.get("status") == "ok" and not r.get("qa_passed"):
            r["status"], r["error"] = "held", "white-label QA failed; not published (see log_qa_whitelabel.txt)"
    dump_json(results, RUNS / f"last_run_{dt.date.today().isoformat()}_{tag}.json")

    if a.no_publish:
        for r in results:
            r.setdefault("url", r.get("page_url"))
        if a.dry_slack:
            post_slack(rc, bot, tacos, results, tag, month_label, dry=True)
    elif gcfg["mode"] == "claude":
        # hand-off for the Claude publish task: everything it needs, with absolute paths on this PC
        box = {"month": month, "month_label": month_label, "batch": a.batch, "tag": tag, "run_date": run_date,
               "built_at": dt.datetime.now().isoformat(timespec="seconds"), "finished": True,
               "repo_note": "Claude: create each sheet from xlsx in drive_folder (title sheet_title), patch html with tools/link_data_sheet.py + "
                            "tools/trim_review_tables.py using the new sheet's tab ids, publish with tools/publish_monthly.py, then write "
                            f"outbox_{tag}_published.json here.",
               "results": results}
        for name in (f"outbox_{tag}_published.json", f"outbox_{tag}_notified.json"):
            if (RUNS / month / name).exists():      # a rebuild starts a new hand-off
                (RUNS / month / name).replace(RUNS / month / (name + ".old"))
        dump_json(box, outbox_path(month, tag))
        log.info("Hand-off written for Claude: %s (%d ready to publish)", outbox_path(month, tag),
                 sum(1 for r in results if r.get("status") == "ok"))
    else:   # publish_mode "pc": GitHub token + Google service account on this PC
        items = [{"key": r["key"], "client": r["client"], "brand": r["brand"], "month": month, "month_label": month_label,
                  "marketplace": "US" if r["page"] == "month" else r["marketplace"], "html": r["html"], "note": r["note"],
                  "drive_folder": r.get("drive_folder")} for r in results if r.get("status") == "ok"]
        urls = {}
        if items:
            try:
                urls = publish.publish_batch(rc["github"], items, PROSPECT, month)
            except Exception as ex:
                log.exception("publish failed: %s", ex)
        for r in results:
            if r.get("status") == "ok":
                r["url"] = urls.get(r["key"]) and r["page_url"]
                if not r["url"]:
                    r["status"], r["error"] = "error", "publish failed"
        post_slack(rc, bot, tacos, results, tag, month_label, dry=a.dry_slack)
    log.info("Finished: %s", ", ".join(f"{r['key']}={r['status']}" for r in results))


if __name__ == "__main__":
    main()
