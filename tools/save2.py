#!/usr/bin/env python3
"""save2.py <account_dir> name=<id fragment> ...
Find a saved MCP tool result whose file name contains <id fragment> anywhere under /tmp/claude-tool-results
(or ~/.claude/projects/*/tool-results), unwrap it (plain JSON or [{"type":"text","text":...}]),
drop the pad column and the pad-only row, and write <account_dir>/<name>.json as {"status","data","truncated"}.
For list_resources results (items + next_token) it writes a plain list; pass several fragments joined by '+'
to merge pages: live_keywords=abc123+def456"""
import glob, json, os, sys
acct = sys.argv[1]; os.makedirs(acct, exist_ok=True)
files = glob.glob("/tmp/claude-tool-results/**/*", recursive=True) + glob.glob(os.path.expanduser("~/.claude/projects/*/tool-results/*"))
def find(frag):
    c = [f for f in files if frag in os.path.basename(f) and os.path.isfile(f)]
    return max(c, key=os.path.getmtime) if c else None
def unwrap(f):
    d = json.load(open(f))
    if isinstance(d, list) and d and isinstance(d[0], dict) and "text" in d[0]:
        d = json.loads(d[0]["text"])
    return d
for pair in sys.argv[2:]:
    name, frags = pair.split("=")
    parts = [unwrap(find(fr)) if find(fr) else None for fr in frags.split("+")]
    if any(p is None for p in parts):
        print(name, "MISSING", frags); continue
    if "items" in parts[0]:
        out, seen = [], set()
        for p in parts:
            for it in p["items"]:
                k = json.dumps(it, sort_keys=True)
                if k not in seen: seen.add(k); out.append(it)
        json.dump(out, open(os.path.join(acct, name + ".json"), "w"))
        print(f"{name:16} items={len(out):5} next={'yes' if parts[-1].get('next_token') else 'no'}"); continue
    d = parts[0]
    rows = [r for r in d.get("data", []) if not (isinstance(r.get("pad"), str) and len(r["pad"]) > 1000 and sum(v is not None for k, v in r.items() if k != "pad") == 0)]
    for r in rows: r.pop("pad", None)
    json.dump({"status": "success", "data": rows, "truncated": d.get("truncated")}, open(os.path.join(acct, name + ".json"), "w"))
    print(f"{name:16} rows={len(rows):5} truncated={d.get('truncated')}")
