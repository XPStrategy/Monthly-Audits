"""live_save.py <acct> <name> <file> [<file>...]  -> writes <acct>/<name>.json as a plain list (items merged, deduped)."""
import json, sys
acct, name, files = sys.argv[1], sys.argv[2], sys.argv[3:]
out, seen = [], set()
for f in files:
    raw = json.load(open(f))
    if isinstance(raw, list): raw = json.loads(raw[0]["text"])
    for it in raw["items"]:
        k = json.dumps(it, sort_keys=True)
        if k not in seen: seen.add(k); out.append(it)
    print(f[-40:], len(raw["items"]), "next" if raw.get("next_token") else "end")
json.dump(out, open(f"{acct}/{name}.json", "w"))
print(name, len(out))
