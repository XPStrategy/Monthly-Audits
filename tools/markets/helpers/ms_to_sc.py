"""Build sc_monthly.json / sc_windows.json / ly_q4.json (the shapes compute_account.py reads)
from MerchantSpring getSalesByPeriod daily exports (native currency).
usage: ms_to_sc.py <acct_dir> <daily_24m_file> <cur_from YYYY-MM-DD> <prior_from YYYY-MM-DD> <q4_daily_file> <q4_from YYYY-MM-DD>"""
import json, sys, datetime as dt, collections
acct, f24, cur0, pri0, fq4, q0 = sys.argv[1:7]
def load(p):
    raw = open(p).read()
    try:
        d = json.loads(raw)
    except Exception:
        d = None
    if isinstance(d, list):
        d = json.loads(d[0]["text"])
    return d
def fl(x): return float(x or 0)
D = {}
d = load(f24); cur = d.get("currency"); b = d["formattedChartData"]
c0, p0 = dt.date.fromisoformat(cur0), dt.date.fromisoformat(pri0)
for i, r in enumerate(b):
    day = c0 + dt.timedelta(days=i)
    assert r["startTime"] == day.strftime("%d/%m/%Y"), (r["startTime"], day)
    D[day] = (fl(r["sales"]), int(r["unitsSold"]), int(r["totalSessions"]), int(r["lineItemCount"]))
    D[p0 + dt.timedelta(days=i)] = (fl(r["priorSales"]), int(r["priorUnitsSold"]), int(r["priorTotalSessions"]), int(r["priorLineItemCount"]))
q = load(fq4); assert q.get("currency") == cur
Q = {}
for i, r in enumerate(q["formattedChartData"]):
    day = dt.date.fromisoformat(q0) + dt.timedelta(days=i)
    assert r["startTime"] == day.strftime("%d/%m/%Y")
    Q[day] = (fl(r["sales"]), int(r["unitsSold"]))
    if day in D: assert abs(D[day][0] - Q[day][0]) < 0.01, (day, D[day], Q[day])
cfg = json.load(open(acct + "/config.json"))
w = lambda a, z: [v for k, v in D.items() if dt.date.fromisoformat(a) <= k <= dt.date.fromisoformat(z)]
mon = collections.defaultdict(lambda: [0.0, 0, 0, 0, 0])
for k, v in D.items():
    m = mon[k.strftime("%Y-%m")]; m[0] += v[0]; m[1] += v[1]; m[2] += v[2]; m[3] += v[3]; m[4] += 1
scm = [{"mon": k, "total_sales": round(v[0], 2), "units": v[1], "sessions": v[2], "orders": v[3], "days": v[4]} for k, v in sorted(mon.items())]
rows = []
for name, (a, z) in (("L30", cfg["l30"]), ("P30", cfg["p30"]), ("L30_LY", cfg["ly"])):
    x = w(a, z); assert len(x) == 30, (name, len(x))
    rows.append({"kind": "total", "win": name, "asin": None, "sales": round(sum(v[0] for v in x), 2), "units": sum(v[1] for v in x), "sessions": sum(v[2] for v in x)})
ly = []
wk = collections.defaultdict(lambda: [0.0, 0])
for k, v in Q.items():
    ws = k - dt.timedelta(days=k.weekday()); wk[ws][0] += v[0]; wk[ws][1] += v[1]
for k, v in sorted(wk.items()):
    ly.append({"kind": "week", "k": k.isoformat(), "sales": round(v[0], 2), "units": v[1]})
for k, v in sorted(Q.items()):
    if dt.date(k.year, 10, 1) <= k <= dt.date(k.year, 12, 31):
        ly.append({"kind": "day", "k": k.isoformat(), "sales": v[0], "units": v[1]})
for n, data in (("sc_monthly", scm), ("sc_windows", rows), ("ly_q4", ly)):
    json.dump({"status": "success", "data": data, "source": "MerchantSpring getSalesByPeriod (daily, excl. tax)", "currency": cur}, open(f"{acct}/{n}.json", "w"), indent=0)
print("currency", cur); print(rows)
for m in scm: print(m["mon"], m["total_sales"], m["units"], m["sessions"], m["days"])
