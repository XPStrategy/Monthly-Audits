#!/usr/bin/env python3
"""Build the per-account data workbook (Kensington layout, generic accounts).

Usage: python3 build_account_sheet.py <account_dir> <config.json>
<account_dir>/raw holds the MAP pulls (sc_daily_*.json, ads_daily*.json, inv_*.json,
catalog.json, sc_agg.json, ads_agg.json). Writes <account_dir>/<file_name>.xlsx.
Every calculated cell is a formula over the Data, Products, Monthly and Weekly inputs.
"""
import json, sys, glob, os, datetime as dt
from collections import defaultdict
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter as CL
from openpyxl.comments import Comment

acct, cfg_path = sys.argv[1], sys.argv[2]
cfg = json.load(open(cfg_path))
raw = os.path.join(acct, "raw")


def rows(pattern):
    out = []
    for f in sorted(glob.glob(os.path.join(raw, pattern))):
        d = json.load(open(f))
        assert d["status"] == "success" and not d["truncated"], f
        for r in d["data"]:
            r.pop("pad", None)
            out.append(r)
    return out


W0 = dt.date.fromisoformat(cfg["window_start"]); W1 = dt.date.fromisoformat(cfg["window_end"])
days = [(W0 + dt.timedelta(days=i)) for i in range((W1 - W0).days + 1)]
dkeys = {d.isoformat() for d in days}

# ---------------------------------------------------------------- raw data
data = defaultdict(lambda: defaultdict(float))  # (asin, date) -> metrics
for r in rows("sc_daily_*.json"):
    if r["d"] in dkeys:
        k = data[(r["asin"], r["d"])]; k["units"] += r["units"] or 0; k["sales"] += r["sales"] or 0; k["sessions"] += r["sessions"] or 0
ad_sku = {}
for r in rows("ads_daily*.json"):
    if r["d"] in dkeys:
        k = data[(r["asin"], r["d"])]
        k["spend"] += r["spend"] or 0; k["ad_sales"] += r["ad_sales7"] or 0; k["ad_units"] += r["ad_units7"] or 0
        k["impr"] += r["impressions"] or 0; k["clicks"] += r["clicks"] or 0
        k["ad_orders"] += r.get("ad_orders7") or 0
        ad_sku.setdefault(r["asin"], r["sku"])
for r in rows("ads_orders*.json"):  # older pulls kept SP orders in a separate file
    if r["d"] in dkeys:
        data[(r["asin"], r["d"])]["ad_orders"] += r["ad_orders7"] or 0
for r in rows("inv_*.json"):
    if r["d"] in dkeys:
        data[(r["asin"], r["d"])]["inv"] = r["eod_sellable"] or 0
catalog = {r["asin"]: r for r in rows("catalog.json")}
health = {r["asin"]: " / ".join(x for x in (r["health"] or "").split(" / ") if x.strip()) for r in rows("health.json")}

tot = defaultdict(lambda: defaultdict(float))
for (a, d), m in data.items():
    for k, v in m.items():
        if k != "inv":
            tot[a][k] += v
active = {a for a in tot if tot[a]["sales"] or tot[a]["spend"] or tot[a]["units"] or tot[a]["sessions"]}
stock_only = {a for a, c in catalog.items() if (c["fulfillable"] or 0) > 0} - active
asins = sorted(active | (stock_only if len(active) + len(stock_only) <= 300 else set()), key=lambda a: -tot[a]["sales"])
asin_set = set(asins)


def sku(a):
    c = catalog.get(a)
    if a in ad_sku and ad_sku[a]:
        return ad_sku[a]
    return (c["skus"].split(" | ")[0] if c and c["skus"] else "")


def name(a):
    c = catalog.get(a)
    return (c["name"] if c else "") or ""


# ---------------------------------------------------------------- styling
FONT = "Arial"
HDR_FILL = PatternFill("solid", fgColor="1F3864"); HDR_FONT = Font(name=FONT, bold=True, color="FFFFFF", size=10)
TOT_FILL = PatternFill("solid", fgColor="D9E1F2"); TOT_FONT = Font(name=FONT, bold=True, size=10)
BASE = Font(name=FONT, size=10); BOLD = Font(name=FONT, size=10, bold=True)
TITLE = Font(name=FONT, size=12, bold=True); NOTE = Font(name=FONT, size=9, italic=True, color="595959")
GRID = Side(style="thin", color="BFBFBF")
SYM = cfg.get("cur", "$"); Q = "$" if SYM == "$" else f'"{SYM}"'
CUR, CUR2 = f'{Q}#,##0;({Q}#,##0);"-"', f'{Q}#,##0.00;({Q}#,##0.00);"-"'
PCT, INT, DATE, DEC1, X = '0.0%;(0.0%);"-"', '#,##0;(#,##0);"-"', "mmm d, yyyy", '0.0;(0.0);"-"', '0.00"x"'
SDAY = "mmm d"

wb = Workbook(); wb.remove(wb.active)


def sheet(title):
    ws = wb.create_sheet(title); ws.sheet_properties.outlinePr.summaryBelow = False
    return ws


def put(ws, r, c, v, fmt=None, font=BASE, fill=None, align=None):
    cell = ws.cell(row=r, column=c, value=v)
    cell.font = font
    if fmt: cell.number_format = fmt
    if fill: cell.fill = fill
    if align: cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=False)
    return cell


def header(ws, r, labels, c0=1, fmts=None):
    for i, h in enumerate(labels):
        cell = put(ws, r, c0 + i, h, font=HDR_FONT, fill=HDR_FILL, align="center")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if fmts and fmts[i]: cell.number_format = fmts[i]
    ws.row_dimensions[r].height = 30


def note(cell, text):
    cell.comment = Comment(text, "XP Strategy"); cell.comment.width = 360; cell.comment.height = 140


def borders(ws, r0, r1, c0, c1):
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            ws.cell(row=r, column=c).border = Border(left=GRID, right=GRID, top=GRID, bottom=GRID)


FP = "'Full Performance'"
S, E, L7, P7 = f"{FP}!$B$2", f"{FP}!$B$3", f"{FP}!$B$4", f"{FP}!$B$5"
COL = {"units": "C", "sales": "D", "spend": "E", "ad_sales": "F", "ad_units": "G", "impr": "H", "clicks": "I", "inv": "J", "sessions": "K", "ad_orders": "L"}


def sumifs(metric, asin_ref, lo=None, hi=None, eq=None):
    c = COL[metric]
    f = f"SUMIFS(Data!${c}:${c}"
    if asin_ref:
        f += f",Data!$A:$A,{asin_ref}"
    if eq:
        f += f",Data!$B:$B,{eq}"
    if lo:
        f += f',Data!$B:$B,">="&{lo}'
    if hi:
        f += f',Data!$B:$B,"<="&{hi}'
    return f + ")"


def ratio(n, d):
    return f'=IF({d}=0,"",{n}/{d})'


def lookup(asin_ref, col):
    return f'=IFERROR(INDEX(Products!${col}:${col},MATCH({asin_ref},Products!$A:$A,0)),"")'


def link(asin_ref):
    return f'=HYPERLINK("https://{cfg["amazon_domain"]}/dp/"&{asin_ref},{asin_ref})'


ND = len(days)
acct_label = f'{cfg["display_name"]} ({cfg["marketplace"]})'

# ================================================================ Full Performance
fp = sheet("Full Performance")
put(fp, 1, 1, f"Performance report: {acct_label}", font=TITLE)
for r, (lab, f) in enumerate([("Window start", "=B3-%d" % (ND - 1)), ("Window end (latest Seller Central day)", "=MAX(Data!B:B)"),
                              ("Last 7 days start", "=B3-6"), ("Prior 7 days start", "=B3-13")], start=2):
    put(fp, r, 1, lab, font=BOLD); put(fp, r, 2, f, DATE, align="right")
note(fp.cell(row=3, column=2), "The window ends on the latest day in the Data tab. Every tab in this file reads these dates, so replacing the Data tab moves the whole report.")
cols = ["ASIN", "SKU", "Product", "Current inventory", "Inbound", "Weeks of cover", f"Units ({ND}d)", f"Total sales ({ND}d)",
        f"Ad spend ({ND}d)", f"Ad sales ({ND}d)", f"Organic sales ({ND}d)", f"TACoS ({ND}d)", f"ACoS ({ND}d)", "Units last 7d",
        "Sales last 7d", "Ad spend last 7d", "TACoS last 7d", f"Sessions ({ND}d)", f"Unit session % ({ND}d)", "Notes"]
fmts = [None, None, None, INT, INT, DEC1, INT, CUR, CUR, CUR, CUR, PCT, PCT, INT, CUR, CUR, PCT, INT, PCT, None]
header(fp, 7, cols)
R0 = 12; R1 = R0 + len(asins) - 1
put(fp, 8, 1, "TOTAL", font=TOT_FONT, fill=TOT_FILL)
for c in range(2, len(cols) + 1):
    put(fp, 8, c, None, fill=TOT_FILL, font=TOT_FONT)
for c, L in [(4, "D"), (5, "E"), (7, "G"), (8, "H"), (9, "I"), (10, "J"), (11, "K"), (14, "N"), (15, "O"), (16, "P"), (18, "R")]:
    put(fp, 8, c, f"=SUM({L}{R0}:{L}{R1})", fmts[c - 1], TOT_FONT, TOT_FILL)
put(fp, 8, 6, '=IF(G8=0,"",D8/(G8/%d*7))' % ND, DEC1, TOT_FONT, TOT_FILL)
put(fp, 8, 12, ratio("I8", "H8"), PCT, TOT_FONT, TOT_FILL); put(fp, 8, 13, ratio("I8", "J8"), PCT, TOT_FONT, TOT_FILL)
put(fp, 8, 17, ratio("P8", "O8"), PCT, TOT_FONT, TOT_FILL); put(fp, 8, 19, ratio("G8", "R8"), PCT, TOT_FONT, TOT_FILL)
put(fp, 10, 1, "By ASIN", font=BOLD)
header(fp, 11, cols)
note(fp.cell(row=11, column=10), "Sponsored Products ad sales, 7-day attribution, by advertised ASIN (same basis as the Kensington sheet). Sponsored Brands and Display are not split by ASIN, so they are not in this tab; the Monthly and Weekly tabs include them.")
note(fp.cell(row=11, column=4), "FBA fulfillable units from the latest FBA inventory snapshot (Products tab).")
note(fp.cell(row=11, column=6), "Current inventory plus inbound, divided by the average weekly units over the window.")
for i, a in enumerate(asins):
    r = R0 + i; A = f"$A{r}"
    put(fp, r, 1, a); put(fp, r, 2, sku(a)); put(fp, r, 3, name(a))
    put(fp, r, 4, lookup(A, "D"), INT); put(fp, r, 5, lookup(A, "E"), INT)
    put(fp, r, 6, f'=IF(N(G{r})=0,"",(N(D{r})+N(E{r}))/(G{r}/{ND}*7))', DEC1)
    put(fp, r, 7, "=" + sumifs("units", A, S, E), INT); put(fp, r, 8, "=" + sumifs("sales", A, S, E), CUR)
    put(fp, r, 9, "=" + sumifs("spend", A, S, E), CUR); put(fp, r, 10, "=" + sumifs("ad_sales", A, S, E), CUR)
    put(fp, r, 11, f"=H{r}-J{r}", CUR); put(fp, r, 12, ratio(f"I{r}", f"H{r}"), PCT); put(fp, r, 13, ratio(f"I{r}", f"J{r}"), PCT)
    put(fp, r, 14, "=" + sumifs("units", A, L7, E), INT); put(fp, r, 15, "=" + sumifs("sales", A, L7, E), CUR)
    put(fp, r, 16, "=" + sumifs("spend", A, L7, E), CUR); put(fp, r, 17, ratio(f"P{r}", f"O{r}"), PCT)
    put(fp, r, 18, "=" + sumifs("sessions", A, S, E), INT); put(fp, r, 19, ratio(f"G{r}", f"R{r}"), PCT)
borders(fp, 7, 8, 1, len(cols)); borders(fp, 11, R1, 1, len(cols))
fp.freeze_panes = "D12"
for c, w in zip(range(1, 21), [13, 20, 46] + [12] * 16 + [30]):
    fp.column_dimensions[CL(c)].width = w

# ================================================================ ASIN Review
ar = sheet("ASIN Review"); wb.move_sheet(ar, offset=-1)
order = sorted(asins, key=lambda a: -(tot[a]["spend"] / tot[a]["sales"] if tot[a]["sales"] else (9 if tot[a]["spend"] else -1)))
cols = ["ASIN", "Product", f"Revenue ({ND}d)", f"Ad spend ({ND}d)", f"Ad sales ({ND}d)", f"Organic ({ND}d)", f"Units ({ND}d)", "Inventory",
        f"TACoS ({ND}d)", "Prior 7d revenue", "Prior 7d spend", "Prior 7d TACoS", "Latest 7d revenue", "Latest 7d spend", "Latest 7d TACoS", "Change (pp)"]
header(ar, 1, cols)
note(ar.cell(row=1, column=16), "Latest 7-day TACoS minus prior 7-day TACoS, in percentage points. Negative means TACoS improved.")
DC = len(cols) + 1
for j in range(14):
    c = put(ar, 1, DC + j, f"={E}-{13 - j}", SDAY, HDR_FONT, HDR_FILL, "center")
note(ar.cell(row=1, column=DC), "Daily TACoS (ad spend / total sales) for the last 14 days of the window. Blank means no sales that day.")
P7E = f"({E}-7)"
for i, a in enumerate(order):
    r = 2 + i; A = f"$A{r}"
    put(ar, r, 1, a); put(ar, r, 2, name(a))
    put(ar, r, 3, "=" + sumifs("sales", A, S, E), CUR); put(ar, r, 4, "=" + sumifs("spend", A, S, E), CUR)
    put(ar, r, 5, "=" + sumifs("ad_sales", A, S, E), CUR); put(ar, r, 6, f"=C{r}-E{r}", CUR)
    put(ar, r, 7, "=" + sumifs("units", A, S, E), INT); put(ar, r, 8, lookup(A, "D"), INT)
    put(ar, r, 9, ratio(f"D{r}", f"C{r}"), PCT)
    put(ar, r, 10, "=" + sumifs("sales", A, P7, P7E), CUR); put(ar, r, 11, "=" + sumifs("spend", A, P7, P7E), CUR)
    put(ar, r, 12, ratio(f"K{r}", f"J{r}"), PCT)
    put(ar, r, 13, "=" + sumifs("sales", A, L7, E), CUR); put(ar, r, 14, "=" + sumifs("spend", A, L7, E), CUR)
    put(ar, r, 15, ratio(f"N{r}", f"M{r}"), PCT)
    put(ar, r, 16, f'=IF(OR(L{r}="",O{r}=""),"",(O{r}-L{r})*100)', DEC1)
    for j in range(14):
        hc = f"{CL(DC + j)}$1"
        put(ar, r, DC + j, f'=IF({sumifs("sales", A, eq=hc)}=0,"",{sumifs("spend", A, eq=hc)}/{sumifs("sales", A, eq=hc)})', PCT)
borders(ar, 1, 1 + len(order), 1, DC + 13)
ar.freeze_panes = "C2"
for c, w in zip(range(1, DC + 14), [13, 46] + [12] * 14 + [8] * 14):
    ar.column_dimensions[CL(c)].width = w

# ================================================================ Monthly / Weekly (imported + formulas)
sc_agg = rows("sc_agg.json"); ad_agg = rows("ads_agg.json")
scm = {r["k"]: r for r in sc_agg if r["grain"] == "month"}; scw = {r["k"]: r for r in sc_agg if r["grain"] == "week"}
adm = {r["k"]: r for r in ad_agg if r["grain"] == "month"}; adw = {r["k"]: r for r in ad_agg if r["grain"] == "week"}


def period_tab(title, label_cols, periods, sc, ad, ly_key, intro, partial_ly=None):
    ws = sheet(title)
    put(ws, 1, 1, f"{intro}: {acct_label}", font=TITLE)
    base = ["Days", "Total sales", "Total sales LY", "YoY %", "Units", "Sessions", "Unit session %", "Avg price", "Ad spend",
            "Ad sales", "ACoS", "TACoS", "Ad sales % of total", "ROAS", "CPC", "CTR", "Ad CVR", "Ad orders", "Clicks", "Impressions"]
    cols = label_cols + base
    header(ws, 3, cols); n0 = len(label_cols)
    c = lambda name: CL(n0 + base.index(name) + 1)
    note(ws.cell(row=3, column=n0 + 2), "Seller Central ordered product sales (Sales and Traffic report), all ASINs.")
    note(ws.cell(row=3, column=n0 + 9), "Sponsored Products, Brands and Display combined; 14-day attribution for SP (same basis as the monthly account review). Blank before ads data is available in the source.")
    for i, (labels, key, ndays) in enumerate(periods):
        r = 4 + i; s = sc.get(key, {}); a = ad.get(key)
        for j, v in enumerate(labels):
            put(ws, r, 1 + j, v, DATE if isinstance(v, dt.date) else None)
        put(ws, r, n0 + 1, ndays, INT)
        put(ws, r, n0 + 2, round(s.get("total_sales") or 0, 2) if s else None, CUR)
        ly = sc.get(ly_key(key))
        ly_v = round(ly["total_sales"], 2) if ly else None
        if i == len(periods) - 1 and partial_ly is not None:  # partial period: same days last year
            ly_v = partial_ly
        put(ws, r, n0 + 3, ly_v, CUR)
        put(ws, r, n0 + 4, f'=IF(N({c("Total sales LY")}{r})=0,"",{c("Total sales")}{r}/{c("Total sales LY")}{r}-1)', PCT)
        put(ws, r, n0 + 5, s.get("units") if s else None, INT); put(ws, r, n0 + 6, s.get("sessions") if s else None, INT)
        put(ws, r, n0 + 7, ratio(f'{c("Units")}{r}', f'N({c("Sessions")}{r})'), PCT)
        put(ws, r, n0 + 8, ratio(f'{c("Total sales")}{r}', f'N({c("Units")}{r})'), CUR2)
        if a:
            put(ws, r, n0 + 9, round(a["spend"], 2), CUR); put(ws, r, n0 + 10, round(a["ad_sales"], 2), CUR)
            put(ws, r, n0 + 18, a["ad_orders"], INT); put(ws, r, n0 + 19, a["clicks"], INT); put(ws, r, n0 + 20, a["impressions"], INT)
        sp, sl, ts = f'{c("Ad spend")}{r}', f'{c("Ad sales")}{r}', f'{c("Total sales")}{r}'
        g = lambda f: f'=IF({sp}="","",{f})'
        put(ws, r, n0 + 11, g(f'IF({sl}=0,"",{sp}/{sl})'), PCT); put(ws, r, n0 + 12, g(f'IF(N({ts})=0,"",{sp}/{ts})'), PCT)
        put(ws, r, n0 + 13, g(f'IF(N({ts})=0,"",{sl}/{ts})'), PCT); put(ws, r, n0 + 14, g(f'IF({sp}=0,"",{sl}/{sp})'), X)
        cl, im, od = f'{c("Clicks")}{r}', f'{c("Impressions")}{r}', f'{c("Ad orders")}{r}'
        put(ws, r, n0 + 15, g(f'IF({cl}=0,"",{sp}/{cl})'), CUR2); put(ws, r, n0 + 16, g(f'IF({im}=0,"",{cl}/{im})'), '0.00%')
        put(ws, r, n0 + 17, g(f'IF({cl}=0,"",{od}/{cl})'), PCT)
        if i == len(periods) - 1:  # month to date / current week
            for cc in range(1, len(cols) + 1):
                ws.cell(row=r, column=cc).font = Font(name=FONT, size=10, italic=True)
    borders(ws, 3, 3 + len(periods), 1, len(cols))
    ws.freeze_panes = ws.cell(row=4, column=n0 + 1)
    for cc in range(1, len(cols) + 1):
        ws.column_dimensions[CL(cc)].width = 13 if cc > n0 else 14
    return ws, 4 + len(periods)


end_m = dt.date.fromisoformat(cfg["last_complete_month"] + "-01")
months = []
for i in range(23, -1, -1):
    y, m = end_m.year, end_m.month - i
    while m <= 0:
        m += 12; y -= 1
    k = f"{y}-{m:02d}"
    months.append(([dt.date(y, m, 1).strftime("%b %Y")], k, (scm.get(k) or {}).get("ndays")))
cur = (end_m + dt.timedelta(days=32)).replace(day=1); ck = cur.strftime("%Y-%m")
months.append(([cur.strftime("%b %Y") + " (MTD)"], ck, (scm.get(ck) or {}).get("ndays")))
ly_m = lambda k: f"{int(k[:4]) - 1}{k[4:]}"
mws, mend = period_tab("Monthly (24 months)", ["Month"], months, scm, adm, ly_m, "Monthly overview, last 24 complete months plus month to date", cfg.get("partial_ly_month"))
put(mws, mend + 1, 1, f"Last row is month to date through {W1.strftime('%b %d, %Y')}.", font=NOTE)

last_mon = W1 - dt.timedelta(days=W1.weekday())  # Monday of the window-end week
weeks = []
for i in range(24, 0, -1):
    ws_ = last_mon - dt.timedelta(weeks=i)
    weeks.append(([ws_, ws_ + dt.timedelta(days=6)], ws_.isoformat(), (scw.get(ws_.isoformat()) or {}).get("ndays")))
weeks.append(([last_mon, W1], last_mon.isoformat(), (scw.get(last_mon.isoformat()) or {}).get("ndays")))
ly_w = lambda k: (dt.date.fromisoformat(k) - dt.timedelta(weeks=52)).isoformat()
wws, wend = period_tab("Weekly (24 weeks)", ["Week start", "Week end"], weeks, scw, adw, ly_w, "Weekly overview, last 24 complete weeks (Monday to Sunday) plus current week", cfg.get("partial_ly_week"))
put(wws, wend + 1, 1, "Last row is the current week to date. Total sales LY is the same Monday-to-Sunday week 52 weeks earlier.", font=NOTE)

# ================================================================ Master (built, then dropped unless cfg daily_tabs is true)
ms = sheet("Master")
fixed = ["ASIN", "LINK", "SKU", "TITLE", f"TACoS ({ND}d)", f"Total units ({ND}d)", "Current inventory"]
nF = len(fixed)
header(ms, 3, fixed)
for j in range(ND):
    c1 = nF + 1 + 2 * j
    put(ms, 1, c1, "Units", font=BOLD, align="center"); put(ms, 1, c1 + 1, "TACoS", font=BOLD, align="center")
    put(ms, 3, c1, f"={S}+{j}", SDAY, HDR_FONT, HDR_FILL, "center"); put(ms, 3, c1 + 1, f"={CL(c1)}3", SDAY, HDR_FONT, HDR_FILL, "center")
R0, R1 = 4, 3 + len(asins)
put(ms, 2, 1, "TOTAL", font=TOT_FONT, fill=TOT_FILL)
for c in range(2, nF + 1 + 2 * ND):
    put(ms, 2, c, None, fill=TOT_FILL, font=TOT_FONT)
put(ms, 2, 5, f'=IF({sumifs("sales", None, S, E)}=0,"",{sumifs("spend", None, S, E)}/{sumifs("sales", None, S, E)})', PCT, TOT_FONT, TOT_FILL)
put(ms, 2, 6, f"=SUM(F{R0}:F{R1})", INT, TOT_FONT, TOT_FILL); put(ms, 2, 7, f"=SUM(G{R0}:G{R1})", INT, TOT_FONT, TOT_FILL)
for j in range(ND):
    c1 = nF + 1 + 2 * j; L1 = CL(c1); hc = f"{L1}$3"
    put(ms, 2, c1, f"=SUM({L1}{R0}:{L1}{R1})", INT, TOT_FONT, TOT_FILL)
    put(ms, 2, c1 + 1, f'=IF({sumifs("sales", None, eq=hc)}=0,"",{sumifs("spend", None, eq=hc)}/{sumifs("sales", None, eq=hc)})', PCT, TOT_FONT, TOT_FILL)
for i, a in enumerate(asins):
    r = R0 + i; A = f"$A{r}"
    put(ms, r, 1, a); put(ms, r, 2, link(A)); put(ms, r, 3, sku(a)); put(ms, r, 4, name(a))
    put(ms, r, 5, f'=IF({sumifs("sales", A, S, E)}=0,"",{sumifs("spend", A, S, E)}/{sumifs("sales", A, S, E)})', PCT)
    put(ms, r, 6, "=" + sumifs("units", A, S, E), INT); put(ms, r, 7, lookup(A, "D"), INT)
    for j in range(ND):
        c1 = nF + 1 + 2 * j; hc = f"{CL(c1)}$3"
        put(ms, r, c1, "=" + sumifs("units", A, eq=hc), INT)
        put(ms, r, c1 + 1, f'=IF({sumifs("sales", A, eq=hc)}=0,"",{sumifs("spend", A, eq=hc)}/{sumifs("sales", A, eq=hc)})', PCT)
borders(ms, 2, R1, 1, nF + 2 * ND)
ms.freeze_panes = ms.cell(row=4, column=nF + 1)
for c, w in zip(range(1, nF + 1), [13, 13, 20, 40, 10, 10, 10]):
    ms.column_dimensions[CL(c)].width = w
for c in range(nF + 1, nF + 1 + 2 * ND):
    ms.column_dimensions[CL(c)].width = 8


# ================================================================ daily grids
def daily_tab(title, metric, fixed_label, fixed_formula, fixed_fmt, fmt, title_row=None):
    ws = sheet(title)
    off = 2 if title_row else 0
    if title_row:
        put(ws, 1, 1, title_row, font=TITLE)
    hr, tr = 2 + off, 1 + off
    if title_row:  # ASIN Performances: header first, TOTAL under it (Kensington layout)
        hr, tr = 1 + off, 2 + off
    fixed = ["ASIN", "LINK", "SKU", "PRODUCT", fixed_label]
    header(ws, hr, fixed)
    for j in range(ND):
        put(ws, hr, len(fixed) + 1 + j, f"={S}+{j}", SDAY, HDR_FONT, HDR_FILL, "center")
    R0 = max(hr, tr) + 1; R1 = R0 + len(asins) - 1
    put(ws, tr, 1, "TOTAL", font=TOT_FONT, fill=TOT_FILL)
    for c in range(2, len(fixed) + 1 + ND):
        L = CL(c)
        v = f"=SUM({L}{R0}:{L}{R1})" if c >= len(fixed) else None
        put(ws, tr, c, v, fmt if c > len(fixed) else fixed_fmt, TOT_FONT, TOT_FILL)
    for i, a in enumerate(asins):
        r = R0 + i; A = f"$A{r}"
        put(ws, r, 1, a); put(ws, r, 2, link(A)); put(ws, r, 3, sku(a)); put(ws, r, 4, name(a))
        put(ws, r, 5, fixed_formula(A), fixed_fmt)
        for j in range(ND):
            hc = f"{CL(len(fixed) + 1 + j)}${hr}"
            put(ws, r, len(fixed) + 1 + j, "=" + sumifs(metric, A, eq=hc), fmt)
    borders(ws, min(hr, tr), R1, 1, len(fixed) + ND)
    ws.freeze_panes = ws.cell(row=R0, column=len(fixed) + 1)
    for c, w in zip(range(1, 6), [13, 13, 20, 40, 12]):
        ws.column_dimensions[CL(c)].width = w
    for c in range(6, 6 + ND):
        ws.column_dimensions[CL(c)].width = 9 if fmt == INT else 10
    return ws


us = daily_tab("Units Sold", "units", f"Units ({ND}d)", lambda A: "=" + sumifs("units", A, S, E), INT, INT)
inv = daily_tab("Inventory", "inv", "Inventory today", lambda A: lookup(A, "D"), INT, INT)
note(inv.cell(row=2, column=5), "FBA fulfillable units from the latest FBA inventory snapshot.")
note(inv.cell(row=2, column=6), "Daily columns: end-of-day sellable units on hand across all fulfillment centers (FBA inventory ledger).")
ap = daily_tab("ASIN Performances", "sales", f"Total sales ({ND}d)", lambda A: "=" + sumifs("sales", A, S, E), CUR, CUR,
               title_row=f"Daily total sales by ASIN ({cfg['marketplace']})")
ap.cell(row=4, column=1).value = "TOTAL SALES"

# ================================================================ Data
dws = sheet("Data")
dcols = ["ASIN", "Date", "Total units ordered", f"Total ordered sales ({SYM})", f"Ad spend ({SYM})", f"Ad sales, 7-day ({SYM})", "Ad units, 7-day",
         "Impressions", "Clicks", "End-of-day inventory (units)", "Sessions", "Ad orders, 7-day"]
header(dws, 1, dcols)
note(dws.cell(row=1, column=1), cfg.get("data_note") or f"Source: Marketplace Ad Pros (MAP) report tables, {acct_label}: sp_sales_traffic (units, sales, sessions), sponsored_products_product_ads (ad columns). Days 1-30 before the end date are grouped into two rows per ASIN (dated E-30 and E-14); the last 14 days are daily. Current inventory comes from sp_fba_inventory on the Products tab. Window {W0.isoformat()} to {W1.isoformat()}. Run by Claude {cfg['run_at']}. Full queries on the Data Sources tab.")
r = 2; n_rows = 0
for a in asins:
    for d in days:
        m = data.get((a, d.isoformat()))
        if not m or not any(m.values()):
            continue
        vals = [a, d, int(m["units"]), round(m["sales"], 2), round(m["spend"], 2), round(m["ad_sales"], 2), int(m["ad_units"]),
                int(m["impr"]), int(m["clicks"]), int(m["inv"]) if "inv" in m else None, int(m["sessions"]), int(m["ad_orders"])]
        for c, v in enumerate(vals, start=1):
            put(dws, r, c, v, [None, DATE, INT, CUR2, CUR2, CUR2, INT, INT, INT, INT, INT, INT][c - 1])
        r += 1; n_rows += 1
dws.freeze_panes = "A2"
for c, w in zip(range(1, 13), [13, 13] + [14] * 10):
    dws.column_dimensions[CL(c)].width = w
dws.auto_filter.ref = f"A1:L{r - 1}"
dws.sheet_state = "hidden"  # engine tab: every other tab reads it

# ================================================================ Products
pws = sheet("Products")
pcols = ["ASIN", "SKUs", "Product", "FBA fulfillable", "Inbound", "Reserved", "Total FBA quantity", "Price"]
header(pws, 1, pcols)
note(pws.cell(row=1, column=1), cfg.get("products_note") or f"Source: Marketplace Ad Pros (MAP), sp_fba_inventory (FBA Manage Inventory report, latest snapshot in MAP), {len(catalog)} ASINs. Run by Claude {cfg['run_at']}.")
for i, (a, c) in enumerate(sorted(catalog.items(), key=lambda x: -(x[1]["total_q"] or 0))):
    rr = 2 + i
    for cc, v in enumerate([a, c["skus"], c["name"], c["fulfillable"], c["inbound"], c["reserved"], c["total_q"],
                            float(c["price"]) if c.get("price") else None], start=1):
        put(pws, rr, cc, v, [None, None, None, INT, INT, INT, INT, CUR2][cc - 1])
L30 = f'Data!$B:$B,">="&({E}-29),Data!$B:$B,"<="&{E}'
P30 = f'Data!$B:$B,">="&({E}-59),Data!$B:$B,"<="&({E}-30)'
def sw(metric, win, r=None):
    c = COL[metric]
    return f"SUMIFS(Data!${c}:${c}" + (f",Data!$A:$A,$A{r}" if r else "") + f",{win})"
ph = ["FBA health (per SKU)", "Ad spend (prior 30d)", "Ad spend (last 30d)", "Spend share (last 30d)", "Ad sales (prior 30d)", "Ad sales (last 30d)",
      "Ad sales vs prior", "ACoS (prior 30d)", "ACoS (last 30d)", "Ad CVR (prior 30d)", "Ad CVR (last 30d)", "Total sales (prior 30d)",
      "Total sales (last 30d)", "Avg price (prior 30d)", "Avg price (last 30d)", "Unit session % (prior 30d)", "Unit session % (last 30d)",
      "Ad sales % of total (last 30d)", "Spend share / sales share", "Flag"]
header(pws, 1, ph, c0=9)
note(pws.cell(row=1, column=9), cfg.get("health_note") or "Source: Marketplace Ad Pros (MAP), sp_fba_inventory_planning, latest snapshot. One status per SKU when an ASIN has several SKUs.")
note(pws.cell(row=1, column=10), "Last 30 days and prior 30 days end on the window end date in Full Performance B3, read from the Data tab. Ad columns are Sponsored Products by advertised ASIN, 7-day attribution. Ad CVR is SP ad orders / clicks.")
for i, a in enumerate(sorted(catalog, key=lambda x: -(catalog[x]["total_q"] or 0))):
    r = 2 + i
    pf = [health.get(a, ""), "=" + sw("spend", P30, r), "=" + sw("spend", L30, r),
          f'=IF({sw("spend", L30)}=0,"",K{r}/{sw("spend", L30)})', "=" + sw("ad_sales", P30, r), "=" + sw("ad_sales", L30, r),
          f'=IF(M{r}=0,"",N{r}/M{r}-1)', f'=IF(M{r}=0,"",J{r}/M{r})', f'=IF(N{r}=0,"",K{r}/N{r})',
          f'=IF({sw("clicks", P30, r)}=0,"",{sw("ad_orders", P30, r)}/{sw("clicks", P30, r)})',
          f'=IF({sw("clicks", L30, r)}=0,"",{sw("ad_orders", L30, r)}/{sw("clicks", L30, r)})',
          "=" + sw("sales", P30, r), "=" + sw("sales", L30, r),
          f'=IF({sw("units", P30, r)}=0,"",T{r}/{sw("units", P30, r)})', f'=IF({sw("units", L30, r)}=0,"",U{r}/{sw("units", L30, r)})',
          f'=IF({sw("sessions", P30, r)}=0,"",{sw("units", P30, r)}/{sw("sessions", P30, r)})',
          f'=IF({sw("sessions", L30, r)}=0,"",{sw("units", L30, r)}/{sw("sessions", L30, r)})',
          f'=IF(U{r}=0,"",N{r}/U{r})', f'=IF(OR(L{r}="",U{r}=0),"",L{r}/(U{r}/{sw("sales", L30)}))',
          f'=IF(U{r}=0,"",IF(K{r}=0,"Not advertised",IF(AND(AA{r}<>"",AA{r}<$AF$1),"Under-invested",IF(Z{r}<$AF$2,"Ad sales below "&TEXT($AF$2,"0%")&" of total",""))))']
    pfm = [None, CUR, CUR, PCT, CUR, CUR, PCT, PCT, PCT, PCT, PCT, CUR, CUR, CUR2, CUR2, PCT, PCT, PCT, '0.00"x"', None]
    for j, (v, fm) in enumerate(zip(pf, pfm)):
        put(pws, r, 9 + j, v, fm, BOLD if j == 19 else BASE)
borders(pws, 1, 1 + len(catalog), 1, 28)
put(pws, 1, 31, "Flag Under-invested when spend share / sales share is below", font=BOLD); put(pws, 1, 32, cfg.get("underinvested_below", 0.7), "0.00", Font(name=FONT, size=10, color="0000FF"))
put(pws, 2, 31, "Flag when ad sales are below this share of total sales", font=BOLD); put(pws, 2, 32, cfg.get("ad_share_below", 0.5), "0%", Font(name=FONT, size=10, color="0000FF"))
put(pws, 3, 31, "Blue values are inputs. Change them to re-flag every ASIN.", font=NOTE)
pws.freeze_panes = "B2"
for c, w in zip(range(1, 29), [13, 34, 60, 12, 10, 10, 12, 10] + [15] * 19 + [26]):
    pws.column_dimensions[CL(c)].width = w
pws.column_dimensions["AE"].width = 54

# ================================================================ Data Sources (last)
src = sheet("Data Sources")
put(src, 1, 1, "Data sources", font=TITLE)
scols = ["Written to", "Source", "Object", "Obtained via", "Query or request", "Parameters", "Run at", "Requested by", "Row count", "Changes after retrieval", "Notes"]
header(src, 3, scols)
for i, s_ in enumerate(cfg["sources"]):
    for c, v in enumerate(s_, start=1):
        cell = put(src, 4 + i, c, v); cell.alignment = Alignment(wrap_text=True, vertical="top")
put(src, 5 + len(cfg["sources"]), 1, "How the tabs connect", font=BOLD)
for i, t in enumerate(cfg["readme"]):
    put(src, 6 + len(cfg["sources"]) + i, 1, t)
for c, w in zip(range(1, 12), [24, 20, 28, 16, 70, 24, 18, 14, 10, 30, 40]):
    src.column_dimensions[CL(c)].width = w

order_tabs = ["ASIN Review", "Full Performance", "Monthly (24 months)", "Weekly (24 weeks)", "Products", "Data", "Data Sources"]
if cfg.get("daily_tabs"):
    order_tabs[5:5] = ["Master", "Units Sold", "Inventory", "ASIN Performances"]
else:
    for t in ("Master", "Units Sold", "Inventory", "ASIN Performances"):
        del wb[t]
wb._sheets = [wb[t] for t in order_tabs]
for ws in wb.worksheets:
    ws.sheet_view.showGridLines = True
out = os.path.join(acct, cfg["file_name"] + ".xlsx")
wb.save(out)
json.dump({"asins": asins, "data_rows": n_rows, "window": [W0.isoformat(), W1.isoformat()],
           "check": {"units": sum(tot[a]["units"] for a in asins), "sales": round(sum(tot[a]["sales"] for a in asins), 2),
                     "spend": round(sum(tot[a]["spend"] for a in asins), 2), "ad_sales": round(sum(tot[a]["ad_sales"] for a in asins), 2),
                     "excluded_asins": sorted(set(tot) - asin_set)}}, open(os.path.join(acct, "build_summary.json"), "w"), indent=1)
print(out, n_rows, len(asins))
