#!/usr/bin/env python3
"""grab.py <slug> <label> <toolu-id> [<toolu-id> ...]  -> raw/<slug>/<label>__<n>.json (parsed MCP payload)."""
import glob, json, os, sys
slug, label, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
out = os.path.expanduser(f"~/mar_M2/raw/{slug}"); os.makedirs(out, exist_ok=True)
for n, i in enumerate(ids):
    f = [p for p in glob.glob("/tmp/claude-tool-results/*/*") if i in os.path.basename(p)]
    if len(f) != 1:
        print("NOT FOUND/AMBIG", i, f); continue
    s = open(f[0]).read()
    try:
        d = json.loads(s)
        if isinstance(d, list) and d and isinstance(d[0], dict) and "text" in d[0]:
            d = json.loads("".join(x.get("text", "") for x in d))
    except json.JSONDecodeError:
        d = json.loads(s)
    p = os.path.join(out, f"{label}__{n}.json"); json.dump(d, open(p, "w"))
    data = d.get("data", d)
    rows = data if isinstance(data, list) else (data.get("items") or data.get("rows") or data)
    print(f"{label}__{n}", "rows", len(rows) if isinstance(rows, list) else type(rows).__name__, "pag", d.get("pagination"))
