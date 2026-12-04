"""patch_sb.py <acct> id:budget ... : set SB campaign status/budget in campaigns.json from list_resources sb_campaigns (ENABLED)."""
import json, sys
p = sys.argv[1] + "/campaigns.json"; d = json.load(open(p))
m = {x.split(":")[0]: float(x.split(":")[1]) for x in sys.argv[2:]}
hit = 0
for r in d["data"]:
    if r["ad_type"] == "SB":
        if r["campaign_id"] in m:
            r["status"] = "ENABLED"; r["budget"] = m[r["campaign_id"]]; hit += 1
        else:
            r["status"] = "PAUSED/ARCHIVED (not in enabled SB list)"
json.dump(d, open(p, "w")); print("patched", hit, "of", sum(r["ad_type"] == "SB" for r in d["data"]))
