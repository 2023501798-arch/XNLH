import sys, sqlite3
sys.path.insert(0, r'd:\XNLH\quant')
sys.path.insert(0, r'd:\XNLH\quant\research')
from eval_clean_benchmark import collect_clean_stratified_points

conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
pts = collect_clean_stratified_points(conn, target_per_bucket=28)
conn.close()

from collections import Counter
strata = Counter(p['stratum'] for p in pts)
syms = Counter(p['symbol'] for p in pts)
print(f'total={len(pts)}')
print('strata:', dict(strata))
print('symbols:', dict(syms))

up = [p for p in pts if p['stratum'] == 'TREND_UP']
down = [p for p in pts if p['stratum'] == 'TREND_DOWN']
print(f'\nTREND_UP ret24h range: min={min(p["ret_24h_pct"] for p in up):.2f}% max={max(p["ret_24h_pct"] for p in up):.2f}%')
print(f'TREND_DOWN ret24h range: min={min(p["ret_24h_pct"] for p in down):.2f}% max={max(p["ret_24h_pct"] for p in down):.2f}%')

# DB side: count latest records
conn2 = sqlite3.connect(r'd:\XNLH\data\trading_log.db')
rows = conn2.execute("SELECT symbol, action, COUNT(*) FROM llm_decisions WHERE symbol IN ('HYPE','ZEC','ETH') GROUP BY symbol, action").fetchall()
print('\nDB (HYPE/ZEC/ETH) current totals:')
tot = {}
for s, a, n in rows:
    tot[a] = tot.get(a, 0) + n
    print(f'  {s:5s} {a:14s} {n}')
print('  --')
print({k: v for k, v in sorted(tot.items())}, 'GRAND:', sum(tot.values()))
conn2.close()
