#!/usr/bin/env python3
"""campmerge.py <label> <id-asc> <id-desc> : merge the two sorted campaign pages of both UK channels, check coverage, save per channel."""
import glob, json, os, sys
label, ids = sys.argv[1], sys.argv[2:]
rows, count = {}, None
for i in ids:
    f = [p for p in glob.glob("/tmp/claude-tool-results/*/*") if i in os.path.basename(p)]
    assert len(f) == 1, (i, f)
    s = open(f[0]).read(); d = json.loads(s)
    if isinstance(d, list):
        d = json.loads("".join(x.get("text", "") for x in d))
    count = d["pagination"]["count"]
    for r in d["data"]:
        rows[(r["channel_id"], r["campaign_id"])] = r
ok = len(rows) == count  # filler-channel rows are counted here but never saved
for ch, slug in (("100722276", "nb"), ("118806711", "sc")):
    rr = [r for k, r in rows.items() if k[0] == ch]
    json.dump(rr, open(os.path.expanduser(f"~/mar_M2/raw/{slug}/camp_{label}.json"), "w"))
    print(label, slug, "rows", len(rr), "cost", round(sum(r["cost"] for r in rr), 2), "orders", sum(r["attributed_conversions"] for r in rr))
print(label, "union", len(rows), "count", count, "OK" if ok else "INCOMPLETE")
