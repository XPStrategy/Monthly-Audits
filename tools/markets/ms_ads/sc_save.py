#!/usr/bin/env python3
"""Save MAP run_report_sql tool-result files into an account folder (strip pad). Usage: sc_save.py <acct> name=<path-glob> ..."""
import glob, json, os, sys
acct = sys.argv[1]
for pair in sys.argv[2:]:
    name, pat = pair.split("=", 1)
    f = max(glob.glob(pat), key=os.path.getmtime)
    d = json.loads(open(f).read())
    if isinstance(d, list): d = json.loads(d[0]["text"])
    for r in d.get("data", []): r.pop("pad", None)
    json.dump({"status": "success", "data": d["data"], "truncated": d.get("truncated")}, open(os.path.join(acct, name + ".json"), "w"))
    print(name, len(d["data"]), "truncated", d.get("truncated"))
