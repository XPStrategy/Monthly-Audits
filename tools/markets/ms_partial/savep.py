# savep.py <acct_dir> name=<full path> ...  (same normalisation as scripts/save.py, for files outside its search path)
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from msload import load
acct = sys.argv[1]
for pair in sys.argv[2:]:
    name, src = pair.split("=", 1)
    d = load(src)
    for r in d.get("data", []):
        r.pop("pad", None)
    json.dump({"status": "success", "data": d["data"], "truncated": d.get("truncated")}, open(os.path.join(acct, name + ".json"), "w"))
    print(f"{name:13} rows={len(d['data']):5} truncated={d.get('truncated')}")
