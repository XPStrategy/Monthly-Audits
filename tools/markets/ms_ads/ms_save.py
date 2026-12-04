#!/usr/bin/env python3
"""Save a MerchantSpring tool-result file into <acct>/ms_raw/<name>.json as plain JSON (the parsed payload).
Usage: python3 ms_save.py <acct_dir> <name> <tool_result_path>   (path may be a glob; newest match is used)"""
import glob, json, os, sys
acct, name, pat = sys.argv[1:4]
p = max(glob.glob(pat), key=os.path.getmtime)
s = open(p).read()
d = json.loads(s)
if isinstance(d, list) and d and isinstance(d[0], dict) and "text" in d[0]:
    d = json.loads(d[0]["text"])
os.makedirs(os.path.join(acct, "ms_raw"), exist_ok=True)
json.dump(d, open(os.path.join(acct, "ms_raw", name + ".json"), "w"))
rows = d.get("data") if isinstance(d, dict) else None
pg = d.get("pagination") if isinstance(d, dict) else None
print(name, "rows", len(rows) if isinstance(rows, list) else "?", "pagination", pg)
