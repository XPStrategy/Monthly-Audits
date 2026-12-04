#!/usr/bin/env python3
"""stmerge.py <slug> <label> <ids...>: merge search-term pages for one filter set; key (ad_type, term); check coverage."""
import glob, json, os, sys
slug, label, ids = sys.argv[1], sys.argv[2], sys.argv[3:]
rows, count = {}, None
for i in ids:
    f = [p for p in glob.glob("/tmp/claude-tool-results/*/*") if i in os.path.basename(p)]; assert len(f) == 1, (i, f)
    d = json.load(open(f[0]))
    if isinstance(d, list): d = json.loads("".join(x.get("text", "") for x in d))
    count = d["pagination"]["count"]
    for r in d["data"]:
        k = (r["ad_type"], r["search_term"])
        if k in rows and rows[k] != r: print("  DIFF", k)
        rows[k] = r
json.dump(list(rows.values()), open(os.path.expanduser(f"~/mar_M2/raw/{slug}/st_{label}.json"), "w"))
print(slug, label, "union", len(rows), "count", count, "OK" if len(rows) == count else "INCOMPLETE",
      "SP cost", round(sum(r["cost"] for r in rows.values() if r["ad_type"] == "SP"), 2))
