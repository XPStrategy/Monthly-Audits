#!/usr/bin/env python3
"""Account data sheet for a scheduled monthly review: build the workbook, push it to the account's Google Sheet,
return the tab ids the review page links to.

Layout (same as the Dec 2026 sheets, account-data-sheet/README.md in the Internal Audits project):
  Full Performance, ASIN Review, Monthly (24 months), Weekly (13 weeks), Campaigns (L30), Wasted Spend, Harvest,
  Search Query Performance, Products, Budgets, Data (hidden), Data Sources.
  Formula tabs + Products + Data come from build_account_sheet.py; the review tabs are the full tables of the
  review page, read from the untrimmed page before it is trimmed to 10 rows.

Google access: a service account (JSON key, path in review_config.json "google.service_account_file") that has
Editor access to the "XP Strategy - Internal Audits" Drive folder. It replaces the content of the existing sheet
(same file, same link); it cannot create new files (service accounts have no Drive storage), so a new account
needs its sheet created once (see SETUP.md).
"""
import datetime as dt
import html
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as CL

log = logging.getLogger("monthly_review")
HERE = Path(__file__).resolve().parent
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOMAIN = {"US": "amazon.com", "CA": "amazon.ca", "MX": "amazon.com.mx", "UK": "amazon.co.uk", "DE": "amazon.de",
          "FR": "amazon.fr", "AU": "amazon.com.au"}
SYMBOL = {"USD": "$", "CAD": "CA$", "GBP": "£", "EUR": "€", "AUD": "A$", "MXN": "MX$"}

# ------------------------------------------------------------------ review tables (from move_tables.py)
TABS = [
    ("Monthly (24 months)", ["Monthly Detail"]),
    ("Weekly (13 weeks)", ["Weekly Detail"]),
    ("Campaigns (L30)", ["Campaigns with Spend"]),
    ("Wasted Spend", ["Zero-order search terms", "Top zero-order search terms", "Top zero-order keywords"]),
    ("Harvest", ["Converting search terms"]),
    ("Search Query Performance", ["Search Query Performance"]),
    ("Budgets", ["Campaigns reaching their daily budget", "Budget-constrained campaigns"]),
]
ORDER = ["Full Performance", "ASIN Review", "Monthly (24 months)", "Weekly (13 weeks)", "Campaigns (L30)", "Wasted Spend",
         "Harvest", "Search Query Performance", "Products", "Budgets", "Data", "Data Sources"]
FONT = "Arial"
HDR_FILL = PatternFill("solid", fgColor="1F3864"); HDR_FONT = Font(name=FONT, bold=True, color="FFFFFF", size=10)
BASE = Font(name=FONT, size=10); TITLE = Font(name=FONT, size=12, bold=True); H3 = Font(name=FONT, size=11, bold=True)
NOTE = Font(name=FONT, size=9, italic=True, color="595959"); GRID = Side(style="thin", color="BFBFBF")
BOX = Border(left=GRID, right=GRID, top=GRID, bottom=GRID)


def text(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"(?s)<[^>]+>", " ", x))).strip()


def card_bounds(s, i):
    c = s.rfind('<div class="card', 0, i)
    depth = 0
    for m in re.finditer(r"<(/?)div\b", s[c:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return c, c + s[c:].find(">", m.start()) + 1
    raise ValueError("unclosed card")


def _table(t):
    head = [text(h) for h in re.findall(r"(?s)<th[^>]*>(.*?)</th>", t.split("</thead>")[0])]
    body = t.split("<tbody", 1)[1] if "<tbody" in t else t
    rows = [[text(c) for c in re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)] for tr in re.findall(r"(?s)<tr[^>]*>(.*?)</tr>", body)]
    return head, [r for r in rows if r]


def find_card(s, prefix):
    i = s.find("<h3>" + prefix)
    if i < 0:
        return None
    a, b = card_bounds(s, i)
    card = s[a:b]
    title = text(re.search(r"(?s)<h3>(.*?)</h3>", card).group(1))
    t0, t1 = card.find("<table"), card.find("</table>") + 8
    if t0 < 0:
        return None
    head, rows = _table(card[t0:t1])
    notes = [text(p) for p in re.findall(r'(?s)<p class="(?:sub|note|src)"[^>]*>(.*?)</p>', card[:t0] + card[t1:])]
    extra = []
    for d in re.finditer(r"(?s)<details[^>]*>(.*?)</details>", card[t1:]):
        dt_ = d.group(1); summ = re.search(r"(?s)<summary[^>]*>(.*?)</summary>", dt_)
        if "<table" not in dt_:
            continue
        eh, er = _table(dt_)
        extra.append(dict(title=(text(summ.group(1)) if summ else "").replace(" — show", ""), head=eh, rows=er, notes=[]))
    return dict(title=title, head=head, rows=rows, notes=list(dict.fromkeys(n for n in notes if n)), extra=extra)


def extract(s):
    out = {}
    for tab, prefixes in TABS:
        cards = [c for c in (find_card(s, p) for p in prefixes) if c]
        cards = [x for c in cards for x in [c] + c.get("extra", [])]
        if cards:
            out[tab] = cards
    return out


NUM = re.compile(r"^([+-]?)(CA\$|A\$|MX\$|\$|£|€)?([+-]?)([\d,]+(?:\.\d+)?)(%|x)?$")


def value(v):
    v = v.strip()
    if v in ("", "—", "–", "-", "n/a"):
        return None, None
    m = NUM.match(v.replace(" ", ""))
    if not m or (m.group(4).count(",") and not re.fullmatch(r"\d{1,3}(,\d{3})*(\.\d+)?", m.group(4))):
        return v, None
    sign = -1 if "-" in (m.group(1) + m.group(3)) else 1
    n = float(m.group(4).replace(",", "")) * sign
    dec = len(m.group(4).split(".")[1]) if "." in m.group(4) else 0
    z = "0" + ("." + "0" * dec if dec else "")
    if m.group(5) == "%":
        return n / 100, z + "%"
    if m.group(5) == "x":
        return v, None
    if m.group(2):
        q = "$" if m.group(2) == "$" else f'"{m.group(2)}"'
        d = ("." + "0" * dec if dec else "")
        return n, f"{q}#,##0{d};-{q}#,##0{d}"
    return (int(n) if dec == 0 else n), ("#,##0" if dec == 0 else "#,##0." + "0" * dec)


def write_tab(ws, label, cards, note_txt):
    ws.cell(row=1, column=1, value=f"{cards[0]['title'] if len(cards) == 1 else ws.title}: {label}").font = TITLE
    ws.cell(row=2, column=1, value=note_txt).font = NOTE
    r, widths = 4, {}
    for ci, c in enumerate(cards):
        if len(cards) > 1:
            ws.cell(row=r, column=1, value=c["title"]).font = H3; r += 1
        for n in c["notes"]:
            ws.cell(row=r, column=1, value=n).font = NOTE; r += 1
        for j, h in enumerate(c["head"], start=1):
            cell = ws.cell(row=r, column=j, value=h); cell.font = HDR_FONT; cell.fill = HDR_FILL; cell.border = BOX
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[r].height = 30
        if ci == 0:
            ws.freeze_panes = ws.cell(row=r + 1, column=2)
        r += 1
        for row in c["rows"]:
            for j, v in enumerate(row, start=1):
                val, fmt = value(v)
                cell = ws.cell(row=r, column=j, value=val); cell.font = BASE; cell.border = BOX
                if fmt:
                    cell.number_format = fmt
                widths[j] = max(widths.get(j, 0), min(60, len(v) + 2))
            r += 1
        r += 2
    for j, w in widths.items():
        ws.column_dimensions[CL(j)].width = max(11, w)


# ------------------------------------------------------------------ inputs from the run folder
def ads_daily_from_db(db_path, E):
    """SP advertised-product rows by ASIN, bucketed like gen3.py (daily E-13..E, one row E-14, one row E-30). 7-day attribution."""
    import duckdb
    con = duckdb.connect(str(db_path), read_only=True)
    cols = {r[0] for r in con.execute("DESCRIBE sponsored_products_product_ads").fetchall()}
    has7 = "sales7d" in cols and con.execute("SELECT COUNT(sales7d) FROM sponsored_products_product_ads").fetchone()[0] > 0
    s7 = "sales7d" if has7 else "sales14d"
    u7 = "unitsSoldClicks7d" if has7 and "unitsSoldClicks7d" in cols else "NULL"
    p7 = "purchases7d" if has7 else "purchases14d"
    e = f"DATE '{E}'"
    sql = (f"WITH x AS (SELECT advertisedAsin AS asin, advertisedSku AS sku, CASE WHEN date >= {e} - 13 THEN date WHEN date >= {e} - 29 "
           f"THEN {e} - 14 ELSE {e} - 30 END AS d, cost, {s7} AS s7, {u7} AS u7, {p7} AS p7, impressions, clicks "
           f"FROM sponsored_products_product_ads WHERE date BETWEEN {e} - 59 AND {e}) "
           "SELECT asin, arg_max(sku, cost) AS sku, CAST(d AS VARCHAR) AS d, SUM(cost) AS spend, SUM(s7) AS ad_sales7, "
           "SUM(u7) AS ad_units7, SUM(p7) AS ad_orders7, SUM(impressions) AS impressions, SUM(clicks) AS clicks FROM x "
           "GROUP BY 1,3 HAVING SUM(cost) > 0 OR SUM(impressions) > 0 ORDER BY 1,3")
    cur = con.execute(sql); names = [d[0] for d in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    con.close()
    for r in rows:
        for k in ("spend", "ad_sales7"):
            r[k] = float(r[k] or 0)
        for k in ("ad_units7", "ad_orders7", "impressions", "clicks"):
            r[k] = int(r[k] or 0)
    return rows, s7 == "sales7d"


def build(acct, review_html, meta, ms_summary):
    """acct: run folder (sheet/raw written by ms_sc.run). meta: {label, marketplace, currency, month, page_url, run_at}.
    Returns (xlsx path, review tab row counts)."""
    acct = Path(acct); sd = acct / "sheet"; raw = sd / "raw"
    E = ms_summary["sheet"]["window"][1]
    ads, is7 = ads_daily_from_db(acct / "ads.duckdb", E)
    json.dump({"status": "success", "truncated": False, "data": ads}, open(raw / "ads_daily.json", "w"), default=float)
    json.dump({"status": "success", "truncated": False, "data": []}, open(raw / "ads_agg.json", "w"))
    mk = meta["marketplace"]; sym = SYMBOL.get(meta.get("currency") or "USD", "$"); run = meta["run_at"]
    W0, W1 = ms_summary["sheet"]["window"]
    attr = "7-day" if is7 else "14-day (7-day not available for this account)"
    cfg = {"display_name": meta["brand"], "marketplace": mk, "amazon_domain": DOMAIN.get(mk, "amazon.com"), "cur": sym,
           "window_start": W0, "window_end": W1, "last_complete_month": meta["lcm"], "run_at": run,
           "partial_ly_month": ms_summary["sheet"]["partial_ly_month"], "partial_ly_week": ms_summary["sheet"]["partial_ly_week"],
           "file_name": "data_sheet",
           "data_note": (f"Source: MerchantSpring salesByProduct (units, sales by ASIN; sessions by ASIN are not in the feed) and the Amazon Ads "
                         f"API Sponsored Products advertised product report (ad columns, {attr}). Days 1-30 before the end date are grouped into "
                         f"two rows per ASIN (dated E-30 and E-14); the last 14 days are daily. Window {W0} to {W1}. Scheduled run {run}."),
           "products_note": f"Source: MerchantSpring salesByProduct, available quantity per SKU on {W1}. Inbound and reserved are not in the feed. Scheduled run {run}.",
           "health_note": "FBA health status is not in the MerchantSpring feed; left blank.",
           "sources": [
               ["Data!A1:L", "MerchantSpring", f"salesByProduct ({mk})", "REST API", "Units and sales by SKU, merged per ASIN, per day (last 14 days) and two buckets",
                f"{W0} to {W1}", run, "Scheduled run (PC)", "", "Joined with ads on ASIN and date; rows with no activity dropped", "Sessions by ASIN not available"],
               ["Data!A1:L", "Amazon Ads API", f"spAdvertisedProduct report ({mk})", "Reporting API v3", "Cost, sales, units, orders, impressions, clicks by advertised ASIN and day",
                f"{W0} to {W1}; {attr}", run, "Scheduled run (PC)", str(len(ads)), "Joined on ASIN and date", "Sponsored Brands and Display are not reported by ASIN"],
               ["Products!A1:I", "MerchantSpring", "salesByProduct quantity", "REST API", "Available units per ASIN (SKUs summed)", f"As of {W1}", run,
                "Scheduled run (PC)", "", "SKUs joined into one cell per ASIN", "Products J:AB are formulas over Data"]],
           "readme": []}
    json.dump(cfg, open(sd / "config.json", "w"), indent=1)
    r = subprocess.run([sys.executable, str(HERE / "build_account_sheet.py"), str(sd), str(sd / "config.json")],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("build_account_sheet failed: " + (r.stdout + r.stderr)[-1500:])
    xp = sd / "data_sheet.xlsx"
    wb = load_workbook(xp)
    for t in ("Monthly (24 months)", "Weekly (24 weeks)", "Data Sources"):
        if t in wb.sheetnames:
            del wb[t]
    page = open(review_html, encoding="utf-8").read()
    tabs = extract(page)
    note = (f"Full table from the {meta['month']} monthly review ({meta['page_url']}). The review page shows the first 10 rows; "
            "monthly, weekly and campaign tables are only here. Refreshed by the scheduled monthly run.")
    for tab, cards in tabs.items():
        write_tab(wb.create_sheet(tab), meta["label"], cards, note)
    ds = wb.create_sheet("Data Sources")
    ds.cell(row=1, column=1, value="Data sources").font = TITLE
    scols = ["Written to", "Source", "Object", "Obtained via", "Query or request", "Parameters", "Run at", "Requested by", "Row count",
             "Changes after retrieval", "Notes"]
    for j, h in enumerate(scols, start=1):
        c_ = ds.cell(row=3, column=j, value=h); c_.font = HDR_FONT; c_.fill = HDR_FILL
        c_.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    srcs = cfg["sources"] + [[", ".join(f"'{x}'" for x in tabs), "XP Strategy monthly account review", meta["month"], "Read from the built page",
                              meta["page_url"], "As published", run, "Scheduled run (PC)",
                              "; ".join(f"{x}: {sum(len(c['rows']) for c in cs)}" for x, cs in tabs.items()),
                              "Numbers as shown on the page; no formulas", "These tabs refresh with each monthly review."]]
    for i, row in enumerate(srcs):
        for j, v in enumerate(row, start=1):
            c_ = ds.cell(row=4 + i, column=j, value=v); c_.font = BASE; c_.alignment = Alignment(wrap_text=True, vertical="top")
    readme = ["Tab order follows the review page: Full Performance, ASIN Review, Monthly, Weekly, Campaigns, Wasted Spend, Harvest, Search Query Performance, Products, Budgets.",
              "Full Performance, ASIN Review and Products J:AB are formulas over the hidden Data tab; Full Performance B2:B5 set the 60-day window from the latest date in Data.",
              "Monthly, Weekly, Campaigns, Wasted Spend, Harvest, Search Query Performance and Budgets are the review page tables and update with each monthly review.",
              "Per-ASIN ad figures are Sponsored Products. Monthly and Weekly ad figures follow the review page (SP, SB and SD combined)."]
    r0 = 5 + len(srcs)
    ds.cell(row=r0, column=1, value="How the tabs connect").font = Font(name=FONT, size=10, bold=True)
    for i, line in enumerate(readme):
        ds.cell(row=r0 + 1 + i, column=1, value=line).font = BASE
    for j, w in zip(range(1, 12), [24, 20, 28, 16, 70, 24, 18, 14, 10, 30, 40]):
        ds.column_dimensions[CL(j)].width = w
    wb._sheets = [wb[t] for t in ORDER if t in wb.sheetnames]
    wb["Data"].sheet_state = "hidden"
    wb.active = 0
    wb.save(xp)
    return xp, {t: sum(len(c["rows"]) for c in cs) for t, cs in tabs.items()}


# ------------------------------------------------------------------ Google: replace the sheet's content
def session(sa_file):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    cred = service_account.Credentials.from_service_account_file(
        sa_file, scopes=["https://www.googleapis.com/auth/drive", "https://www.googleapis.com/auth/spreadsheets"])
    return AuthorizedSession(cred)


def tab_ids(gs, sheet_id):
    r = gs.get(f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}", params={"fields": "sheets.properties(sheetId,title,index,hidden)"})
    r.raise_for_status()
    return {s["properties"]["title"]: s["properties"]["sheetId"] for s in r.json()["sheets"]}


def push_import(gs, sheet_id, xlsx):
    """Replace the whole spreadsheet with the workbook (Drive converts it; same file id and link)."""
    r = gs.patch(f"https://www.googleapis.com/upload/drive/v3/files/{sheet_id}",
                 params={"uploadType": "media", "supportsAllDrives": "true", "fields": "id,mimeType,modifiedTime"},
                 data=open(xlsx, "rb").read(), headers={"Content-Type": XLSX})
    if r.status_code != 200:
        raise RuntimeError(f"Drive update {r.status_code}: {r.text[:300]}")
    if r.json().get("mimeType") != "application/vnd.google-apps.spreadsheet":
        raise RuntimeError(f"Drive update changed the file type to {r.json().get('mimeType')}")


def _cell_value(c):
    v = c.value
    if v is None:
        return ""
    if isinstance(v, (dt.date, dt.datetime)):
        return v.strftime("%Y-%m-%d")
    return v


def push_values(gs, sheet_id, xlsx):
    """Fallback when Drive will not import over the file: rebuild each tab's values and formulas with the Sheets API
    (existing formatting stays; new tabs are plain)."""
    wb = load_workbook(xlsx)
    ids = tab_ids(gs, sheet_id)
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}"
    reqs = [{"addSheet": {"properties": {"title": t}}} for t in wb.sheetnames if t not in ids]
    if reqs:
        gs.post(base + ":batchUpdate", json={"requests": reqs}).raise_for_status()
        ids = tab_ids(gs, sheet_id)
    gs.post(base + "/values:batchClear", json={"ranges": [f"'{t}'" for t in wb.sheetnames]}).raise_for_status()
    for ws in wb.worksheets:
        rows = [[_cell_value(c) for c in row] for row in ws.iter_rows()]
        for i in range(0, len(rows), 5000):
            gs.put(base + f"/values/'{ws.title}'!A{i + 1}", params={"valueInputOption": "USER_ENTERED"},
                   json={"values": rows[i:i + 5000]}).raise_for_status()
    reqs = [{"deleteSheet": {"sheetId": sid}} for t, sid in ids.items() if t not in wb.sheetnames]
    for i, t in enumerate(wb.sheetnames):
        reqs.append({"updateSheetProperties": {"properties": {"sheetId": ids[t], "index": i, "hidden": t == "Data"}, "fields": "index,hidden"}})
    gs.post(base + ":batchUpdate", json={"requests": reqs}).raise_for_status()


def push(sa_file, sheet_id, xlsx):
    gs = session(sa_file)
    try:
        push_import(gs, sheet_id, xlsx); how = "import"
    except Exception as e:
        log.warning("    sheet import refused (%s); writing values tab by tab", str(e)[:200])
        push_values(gs, sheet_id, xlsx); how = "values"
    return tab_ids(gs, sheet_id), how
