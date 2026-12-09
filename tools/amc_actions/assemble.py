"""assemble.py <client> PACK=partfile ... : copy staged CSVs, merge parts into packA/B/C, compute, build page."""
import csv, shutil, subprocess, sys, os
client = sys.argv[1]
run = os.path.join(os.environ.get('AMC_RUNS', '/home/claude/amc_runs'), client)
UP = os.environ.get('AMC_DOWNLOADS', '/mnt/user-data/uploads/Downloads/')
for arg in sys.argv[2:]:
    p, f = arg.split('=', 1)
    shutil.copyfile(f if f.startswith('/') else UP + f, f'{run}/part_{p}.csv')

def rd(p):
    with open(p) as fh: return list(csv.DictReader(fh))
def wr(p, rows, hdr):
    with open(p, 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=hdr); w.writeheader(); w.writerows(rows)

HDR = ['report', 'view_level', 'dim_1', 'dim_2'] + [f'm{i}' for i in range(1, 11)]
parts = [f'{run}/part_{p}.csv' for p in ('B', 'B11', 'B17') if os.path.exists(f'{run}/part_{p}.csv')]
if parts:
    wr(f'{run}/packB.csv', [r for f in parts for r in rd(f)], HDR)
if os.path.exists(f'{run}/part_A.csv'):
    rows = rd(f'{run}/part_A.csv')
    if os.path.exists(f'{run}/part_A24.csv'):   # report 24 from its own query (labels intact)
        rows = [r for r in rows if r['report'] != '24'] + rd(f'{run}/part_A24.csv')
    wr(f'{run}/packA.csv', rows, HDR)
if os.path.exists(f'{run}/part_C.csv'):
    wr(f'{run}/packC.csv', rd(f'{run}/part_C.csv'), HDR)
subprocess.run(['python3', '/home/claude/monthly-audits/tools/amc_actions/compute.py', run], check=True)
os.makedirs(f'{run}/pages', exist_ok=True)
subprocess.run(['python3', 'tools/build_amc_actions.py', '--actions', f'{run}/actions.json', '--out', f'{run}/pages/amc-actions.html'],
               cwd='/home/claude/monthly-audits', check=True)
