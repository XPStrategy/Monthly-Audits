#!/usr/bin/env python3
"""kwmerge.py <label> <ids...>: merge keyword pages (both UK channels), keyed by keyword_id+ad group; check coverage."""
import glob, json, os, sys
label, ids = sys.argv[1], sys.argv[2:]
rows, count = {}, None
for i in ids:
    f = [p for p in glob.glob("/tmp/claude-tool-results/*/*") if i in os.path.basename(p)]; assert len(f) == 1, (i, f)
    d = json.load(open(f[0]))
    if isinstance(d, list): d = json.loads("".join(x.get("text", "") for x in d))
    count = d["pagination"]["count"]
    for r in d["data"]: rows[(r["channel_id"], r["ad_group_id"], r["keyword_id"])] = r
for ch, slug in (("100722276", "nb"), ("118806711", "sc")):
    rr = [r for k, r in rows.items() if k[0] == ch]
    json.dump(rr, open(os.path.expanduser(f"~/mar_M2/raw/{slug}/kw_{label}.json"), "w"))
    print(label, slug, len(rr), "cost", round(sum(r["cost"] for r in rr), 2), {t: round(sum(r["cost"] for r in rr if r["match_type"] == t), 2) for t in sorted({r["match_type"] for r in rr})})
print(label, "union", len(rows), "count", count, "OK" if len(rows) == count else "INCOMPLETE")
