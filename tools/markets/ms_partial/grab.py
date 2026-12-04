# usage: python3 grab.py <prefix> <file>...   copies each file to raw/<prefix>_p<pageIndex>.json
import sys, shutil, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from msload import load
pre = sys.argv[1]
for f in sys.argv[2:]:
    d = load(f); pi = d["pagination"]["pageIndex"]; rows = d["data"]
    dst = os.path.expanduser(f"~/mar_M3/raw/{pre}_p{pi}.json"); shutil.copy(f, dst)
    print(dst, d["pagination"].get("count"), len(rows), rows[0].get("cost") if rows else None, rows[-1].get("cost") if rows else None)
