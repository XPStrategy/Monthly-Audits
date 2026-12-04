import json
def load(p):
    t = open(p).read()
    d = json.loads(t)
    if isinstance(d, list) and d and isinstance(d[0], dict) and d[0].get("type") == "text":
        d = json.loads(d[0]["text"])
    return d
