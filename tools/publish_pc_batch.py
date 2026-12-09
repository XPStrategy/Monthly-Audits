#!/usr/bin/env python3
"""Publish a batch of monthly reviews built on the XP PC (pc/xp_monthly_review, publish_mode "claude").

The PC writes runs/<yyyy-mm>/outbox_<tag>.json with absolute Windows paths. Claude stages those files from the PC,
creates each account's data sheet in Drive from its xlsx (Google Drive create_file with the xlsx file reference,
title = sheet_title, parent = drive_folder), reads the new sheet's tab ids (Google Sheets get_spreadsheet), writes
them to a sheets.json, and then runs:

    python3 tools/publish_pc_batch.py --repo . --outbox <outbox json> --staged /mnt/user-data/uploads/XP \
        --sheets sheets.json --out published.json

sheets.json: {"<key>": {"sheet_id": "...", "gids": {"Products": 123, "Monthly (24 months)": 456, ...}}}
Keys without a sheet publish with their full tables (no trimming). The script patches each page (Data sheet
button, Products link card, long tables cut to 10 rows with links), publishes it (US: month page; other markets:
<yyyy-mm>-<mkt> page), copies its bulk files, and writes published.json for the PC (Slack step). Commit and push
are left to the caller, so one commit covers the batch.
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
MKT_NAME = {"CA": "Canada", "UK": "United Kingdom", "DE": "Germany", "FR": "France", "AU": "Australia", "MX": "Mexico"}


def staged(win_path, staged_root, pc_root="C:\\XP"):
    rel = PureWindowsPath(win_path).relative_to(PureWindowsPath(pc_root))
    return Path(staged_root, *rel.parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--outbox", required=True)
    ap.add_argument("--staged", required=True, help="folder where C:\\XP was staged (e.g. /mnt/user-data/uploads/XP)")
    ap.add_argument("--sheets", help="sheets.json (key -> sheet_id + gids)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", help="comma-separated keys")
    a = ap.parse_args()
    import publish_monthly as PM
    import link_data_sheet as LDS
    import trim_review_tables as TRT
    box = json.load(open(a.outbox, encoding="utf-8"))
    sheets = json.load(open(a.sheets)) if a.sheets and os.path.exists(a.sheets) else {}
    only = {k.strip() for k in (a.only or "").split(",") if k.strip()}
    month, out = box["month"], {"month": box["month"], "tag": box.get("tag"), "published": [], "failed": []}
    for r in box["results"]:
        if r.get("status") != "ok" or (only and r["key"] not in only):
            continue
        try:
            src = staged(r["html"], a.staged)
            work = Path(tempfile.mkdtemp(prefix="pcpub_"))
            html = work / "review.html"
            s = src.read_text(encoding="utf-8")
            sh = sheets.get(r["key"])
            sheet_url = None
            if sh:
                sheet_url = f"https://docs.google.com/spreadsheets/d/{sh['sheet_id']}/edit"
                s = LDS.patch(s, sheet_url, sh["gids"]["Products"])
                s = TRT.patch(s, sheet_url, sh["gids"])
            html.write_text(s, encoding="utf-8")
            bdir = staged(r["bulk_dir"], a.staged)
            if bdir.is_dir():
                shutil.copytree(bdir, work / "bulk")
            if r.get("page", "month") == "month":
                PM.publish(a.repo, r["client"], r["brand"], month, str(html), "US", r.get("drive_folder"), note=r.get("note"))
            else:
                key = f"{month}-{r['marketplace'].lower()}"
                PM.add_page(a.repo, r["client"], r["brand"], key, f"{box['month_label']} · {MKT_NAME.get(r['marketplace'], r['marketplace'])}",
                            str(html), r.get("note"))
                if (work / "bulk").is_dir():          # add_page copies the page only
                    dst = Path(a.repo, "accounts", PM.folder_slug(r["client"]), "bulk", month)
                    dst.mkdir(parents=True, exist_ok=True)
                    for f in (work / "bulk").glob("*.xlsx"):
                        shutil.copyfile(f, dst / f.name)
            out["published"].append({"key": r["key"], "url": r["page_url"], "sheet_url": sheet_url})
            print("published", r["key"], r["page_url"], "sheet" if sheet_url else "no sheet")
        except Exception as e:
            out["failed"].append({"key": r["key"], "error": str(e)[:300]})
            print("FAILED", r["key"], e, file=sys.stderr)
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps({"published": len(out["published"]), "failed": len(out["failed"])}))


if __name__ == "__main__":
    main()
