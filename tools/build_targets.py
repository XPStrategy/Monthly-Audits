#!/usr/bin/env python3
"""Targets, constraints and open alerts for hub/performance.html, from the XPS PPC Alerts Master Sheet.

The sheet is owned by Operations (Romiel) and the PPC team; this script only reads it. Three tabs:
  Targets  account- and ASIN-level ACoS / TACoS targets (Current %), proposals waiting for approval (NEW %)
  Config   one row per MerchantSpring channel: Channel ID, currency, status, spend cap, CPA target, mandate notes
  Alerts   what fired (Status OPEN), with the $ over target and the written diagnosis

Input (--sheet), any of, saved as the connector returned it:
  - Google Drive download_file_content(fileId=SHEET_ID, exportMimeType=
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): the connector saves the .xlsx to a file.
    This is what the weekly refresh uses (the scheduled task has the Drive connection).
  - Google Sheets get_spreadsheet(spreadsheetId=SHEET_ID, includeGridData=true,
    ranges=["Targets!A1:O623", "Config!A1:N128", "Alerts!A1:U220"],
    fields=["sheets.properties.title", "sheets.data.rowData.values.formattedValue"]): also saved to a file.
  Both give identical targets.json. Do not use Drive read_file_content: it returns only a sample of each tab.
The script reads by header names, not column letters, so added rows and columns are fine.

Join: Config Channel ID = MerchantSpring channelId -> page row id (MS_CHANNELS in build_performance.py plus the ms
stores in performance_markets.json, plus ALIAS below for rows the page does not get from MerchantSpring).

Output: tools/targets.json (committed, so the repo keeps a dated history of targets). build_performance.page()
embeds it. If the sheet read fails, the last snapshot stays and the page shows its date.

    python3 tools/build_targets.py --repo . --sheet <get_spreadsheet result file> [--rerender]

--rerender also rebuilds hub/performance.html from the data already on the page (no new sales or ads pull).
"""
import argparse, json, os, re, sys
from collections import defaultdict
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SHEET_ID = "1Qzj2fkWHC_pLG4IYF8NVNa1wLLuKU4u7hQV82AIFRUo"
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"
GID = {"Targets": "2020281075", "Alerts": "1115083611", "Config": "1027863510"}
ALERT_MULT = 1.3          # the sheet's alert line: target x 1.3 (e.g. 30% ACoS -> 39%)
# Config channels that are on the page under a row the page does not get from MerchantSpring
ALIAS = {"104485913": "blacksail-eyewear", "15401083": "gryphon", "104193654": "starline-provisions",
         "70740237": "sword-performance"}
SYM = {"USD": "$", "CAD": "CA$", "GBP": "£", "EUR": "€", "AUD": "A$"}
METRIC = {"acos": "acos", "tacos": "tacos"}


def channel_rows(repo):
    """MerchantSpring channelId -> page row id."""
    src = open(os.path.join(repo, "tools", "build_performance.py"), encoding="utf-8").read()
    m = re.search(r"MS_CHANNELS = (\{.*?\n\})", src, re.S)
    out = dict(eval(m.group(1), {}))                                           # literal dict in our own file
    pm = json.load(open(os.path.join(repo, "tools", "performance_markets.json"), encoding="utf-8"))
    for r in pm["rows"]:
        for s in r.get("ms", []):
            out[s["channelId"]] = r["id"]
    out.update(ALIAS)
    return out


def read_text_export(t):
    """Google Drive read_file_content text: '## Sheet name: <tab>' sections, each a CSV block."""
    import csv, io
    tabs = {}
    parts = re.split(r"^## Sheet name: (.+)$", t, flags=re.M)
    for name, body in zip(parts[1::2], parts[2::2]):
        tabs[name.strip()] = [[c.strip() for c in r] for r in csv.reader(io.StringIO(body.strip("\n")))]
    return tabs


def read_xlsx(path):
    """Google Drive download_file_content export (xlsx) -> {tab: [[cell text as the sheet shows it, ...]]}."""
    import datetime as _dt
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=True)
    tabs = {}
    for ws in wb.worksheets:
        if ws.title not in ("Targets", "Config", "Alerts"):
            continue
        rows = []
        for r in ws.iter_rows():
            out = []
            for c in r:
                v, f = c.value, (getattr(c, "number_format", "") or "")
                if v is None:
                    s = ""
                elif isinstance(v, bool):
                    s = str(v)
                elif isinstance(v, (int, float)) and "%" in f:
                    s = f"{round(v * 100, 4):g}%"
                elif isinstance(v, (int, float)) and "$" in f:              # e.g. "$"0"/day" -> $50/day
                    s = "$" + f"{v:,.2f}".rstrip("0").rstrip(".") + ("/day" if "/day" in f else "")
                elif isinstance(v, float) and v.is_integer() and "." not in f:
                    s = str(int(v))
                elif isinstance(v, (_dt.datetime, _dt.date)):
                    s = v.strftime("%b %d")
                else:
                    s = str(v)
                out.append(s.strip())
            rows.append(out)
        tabs[ws.title] = rows
    return tabs


def read_sheet(path):
    """The master sheet, saved as returned by a connector -> {tab: [[cell, ...], ...]}:
    Google Drive download_file_content xlsx export (what the scheduled refresh uses), Google Sheets get_spreadsheet
    (JSON with grid data), or a text export with '## Sheet name:' sections."""
    if open(path, "rb").read(2) == b"PK":
        tabs = read_xlsx(path)
        for need in ("Targets", "Config", "Alerts"):
            if need not in tabs:
                sys.exit(f"sheet file has no {need} tab")
        return tabs
    t = open(path, encoding="utf-8").read()
    try:
        d = json.loads(t)
    except ValueError:
        d = t
    if isinstance(d, list):                                                    # [{"type": "text", "text": "..."}]
        d = d[0]["text"]
        try:
            d = json.loads(d)
        except ValueError:
            pass
    if isinstance(d, dict) and isinstance(d.get("content"), str):
        d = d["content"]
    if isinstance(d, str):
        tabs = read_text_export(d)
        for need in ("Targets", "Config", "Alerts"):
            if need not in tabs:
                sys.exit(f"sheet file has no {need} tab")
        return tabs
    d = d.get("content", d)
    tabs = {}
    for s in d["sheets"]:
        rows = []
        for r in (s.get("data") or [{}])[0].get("rowData", []):
            rows.append([(c.get("formattedValue") or "").strip() for c in r.get("values", [])])
        tabs[s["properties"]["title"]] = rows
    for need in ("Targets", "Config", "Alerts"):
        if need not in tabs:
            sys.exit(f"sheet file has no {need} tab")
    return tabs


def table(rows, first, stop_blank=False):
    """Rows under the header whose first cell is `first`, as dicts. stop_blank: stop at the first fully empty row
    after data (Config has a people roster below its channel table); otherwise blank rows are skipped."""
    for i, r in enumerate(rows):
        if r and r[0] == first:
            hdr = r
            out = []
            for x in rows[i + 1:]:
                if not any(x):
                    if out and stop_blank:
                        break
                    continue
                out.append({h: (x[j] if j < len(x) else "") for j, h in enumerate(hdr)})
            return hdr, out
    sys.exit(f"header starting with '{first}' not found")


def pct(s):
    s = (s or "").strip().rstrip("%").strip()
    try:
        return round(float(s) / 100, 4)
    except ValueError:
        return None


def money(s):
    try:
        return float(re.sub(r"[^0-9.\-]", "", s or ""))
    except ValueError:
        return None


def build(repo, sheet_path):
    tabs = read_sheet(sheet_path)
    ch2row = channel_rows(repo)
    _, cfg = table(tabs["Config"], "Client", stop_blank=True)
    _, tg = table(tabs["Targets"], "Client")
    _, al = table(tabs["Alerts"], "Alert ID")
    cfg = [c for c in cfg if c.get("Channel")]
    by_channel = {c["Channel"]: c for c in cfg}
    pm = json.load(open(os.path.join(repo, "tools", "performance_markets.json"), encoding="utf-8"))
    h = open(os.path.join(repo, "hub", "performance.html"), encoding="utf-8").read()
    i = h.index("window.PERF = ") + len("window.PERF = ")
    page_rows = [r["id"] for r in json.loads(h[i:h.index(";</script>", i)])["rows"]]

    rows = defaultdict(lambda: {"targets": {}, "byChannel": [], "pending": [], "other": [], "asin": 0,
                                "channels": [], "notes": [], "cap": [], "cpa": [], "alerts": [], "monitor": []})
    unmatched = set()

    def row_of(channel):
        c = by_channel.get(channel)
        if not c:
            unmatched.add(f"{channel} (not in Config)")
            return None, None
        rid = ch2row.get(c.get("Channel ID", ""))
        if not rid:
            unmatched.add(f"{channel} (Channel ID {c.get('Channel ID') or '-'}, {c.get('Status')}: no Performance Overview row)")
            return None, c
        return rid, c

    # Config: channel facts
    for c in cfg:
        rid = ch2row.get(c.get("Channel ID", ""))
        if not rid:
            continue
        R = rows[rid]
        R["channels"].append({"name": c["Channel"], "type": c.get("Type", ""), "status": c.get("Status", ""),
                              "cur": c.get("Currency", "USD")})
        if c.get("Spend cap $/day"):
            R["cap"].append(f"{c['Channel']}: {c['Spend cap $/day']}")
        if c.get("CPA target $ (pending SB/SD)"):
            R["cpa"].append(f"{c['Channel']}: {c['CPA target $ (pending SB/SD)']}")
        note = c.get("Notes", "")
        if note and c.get("Status") in ("Active",) and not note.lower().startswith(("store is in merchantspring", "connected in merchantspring")):
            R["notes"].append(f"{c['Channel']}: {note}")

    # Targets
    acct = defaultdict(lambda: defaultdict(list))       # rid -> metric -> [(value, channel, asins)]
    for t in tg:
        if not t.get("Channel"):
            continue
        rid, c = row_of(t["Channel"])
        if not rid:
            continue
        R = rows[rid]
        scope, metric = t.get("Scope", ""), t.get("Metric", "")
        key = METRIC.get(metric.strip().lower())
        cur, new = pct(t.get("Current %")), pct(t.get("NEW % (propose here)"))
        if scope == "ASIN":
            R["asin"] += 1
            continue
        if scope != "Account":
            continue
        if new is not None and new != cur and (t.get("Status") or "").lower().startswith("pending"):
            R["pending"].append({"metric": metric, "new": new, "note": t.get("Notes (reason for change)", ""),
                                 "channel": t["Channel"]})
        if cur is None:
            continue
        if not key:
            R["other"].append({"metric": metric, "value": cur, "channel": t["Channel"]})
            continue
        try:
            n = int(c.get("Active ASINs (wk Sep 7-13)") or 0)
        except ValueError:
            n = 0
        live = (c.get("Status") or "") not in ("OFFBOARDED",)
        acct[rid][key].append((cur, t["Channel"], n, live))
        prevv = pct(t.get("Previous %"))
        R["byChannel"].append({"channel": t["Channel"], "metric": metric, "value": cur, "prev": prevv,
                               "note": t.get("Notes (reason for change)", ""), "am": t.get("AM Owner", ""),
                               "ppc": t.get("PPC Owner", "")})

    for rid, mets in acct.items():
        for key, vals in mets.items():
            use = [v for v in vals if v[3]] or vals
            distinct = sorted({v[0] for v in use})
            main = max(use, key=lambda v: v[2])                    # channel with the most active ASINs
            rows[rid]["targets"][key] = {"v": main[0], "mixed": len(distinct) > 1, "range": distinct}

    # Alerts: open only
    for a in al:
        if (a.get("Status") or "").upper() != "OPEN":
            continue
        rid, c = row_of(a.get("Channel", ""))
        if not rid:
            continue
        rows[rid]["alerts"].append({
            "id": a.get("Alert ID"), "date": a.get("Date"), "metric": a.get("Metric"),
            "scope": "account" if a.get("Product ID") == "(account)" else a.get("Product ID"),
            "tier": a.get("Tier"), "value": a.get("Fresh Value"), "target": a.get("Target"),
            "trend": a.get("Trend (prior 7d -> settled 7d)") or a.get("Trend (prior 7d → settled 7d)", ""),
            "sev": money(a.get("Severity ($)")) or 0.0, "cur": SYM.get((c or {}).get("Currency", "USD"), "$"),
            "diag": a.get("Diagnosis", ""), "channel": a.get("Channel"), "owner": a.get("PPC Owner", ""),
            "sales": a.get("Sales (WoW)", ""), "mix": a.get("Organic vs Ad", "")})

    out = {}
    for rid, R in rows.items():
        live = {k: v["v"] for k, v in R["targets"].items()}           # a proposal equal to the live target is stale
        R["pending"] = [p for p in R["pending"] if live.get(METRIC.get(p["metric"].lower())) != p["new"]]
        R["alerts"].sort(key=lambda x: -x["sev"])
        R["alertN"] = len(R["alerts"])
        R["alertSev"] = round(sum(x["sev"] for x in R["alerts"]), 2)
        R["alertCur"] = R["alerts"][0]["cur"] if R["alerts"] else ""
        R["alerts"] = R["alerts"][:5]
        out[rid] = {k: v for k, v in R.items() if v not in ([], {}, 0, "") or k in ("targets", "alertN")}

    gaps = []
    for rid in page_rows:
        t = out.get(rid, {}).get("targets", {})
        miss = [m for m in ("acos", "tacos") if m not in t]
        if miss:
            gaps.append(f"{rid}: no {' / '.join(x.upper().replace('ACOS', 'ACoS').replace('TACOS', 'TACoS') for x in miss)} target")
    res = {"_note": "Generated by tools/build_targets.py from the XPS PPC Alerts Master Sheet (Targets, Config, Alerts). "
                    "Do not edit by hand: change the sheet; the weekly Performance Overview refresh rewrites this file.",
           "asOf": date.today().isoformat(), "sheet": SHEET_URL, "gid": GID, "alertMult": ALERT_MULT,
           "rows": {k: out[k] for k in sorted(out)}, "gaps": gaps, "unmatched": sorted(unmatched)}
    p = os.path.join(repo, "tools", "targets.json")
    json.dump(res, open(p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return p, res, page_rows


def rerender(repo):
    import build_performance as BP
    h = open(os.path.join(repo, "hub", "performance.html"), encoding="utf-8").read()
    i = h.index("window.PERF = ") + len("window.PERF = ")
    D = json.loads(h[i:h.index(";</script>", i)])
    import html as _h
    rows = D["rows"]
    for r in rows:                                        # page() escapes these again
        for k in ("brand", "note", "mnote"):
            if isinstance(r.get(k), str):
                r[k] = _h.unescape(r[k])
    wk = max(r["s"]["W"][-1]["k"] for r in rows if r.get("s") and r["s"].get("W"))
    data_end = date.fromisoformat(wk) + timedelta(days=6)
    p = os.path.join(repo, "hub", "performance.html")
    open(p, "w", encoding="utf-8").write(BP.page(BP.tag_markets(rows), data_end, date.today().isoformat(), D.get("mtd")))
    return p, data_end


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=".")
    ap.add_argument("--sheet", required=True, help="get_spreadsheet result file (Targets, Config, Alerts)")
    ap.add_argument("--rerender", action="store_true", help="rebuild hub/performance.html from the data already on it")
    a = ap.parse_args()
    p, res, page_rows = build(a.repo, a.sheet)
    with_t = sum(1 for r in page_rows if res["rows"].get(r, {}).get("targets"))
    n_al = sum(r.get("alertN", 0) for r in res["rows"].values())
    print(f"[done] {p}: {with_t} of {len(page_rows)} page rows have targets; {n_al} open alerts on page rows")
    for g in res["gaps"]:
        print("GAP:", g)
    for u in res["unmatched"]:
        print("UNMATCHED:", u)
    if a.rerender:
        hp, de = rerender(a.repo)
        print(f"[done] {hp} rebuilt from page data (data through {de})")
