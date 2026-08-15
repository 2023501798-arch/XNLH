import sys, os
sys.path.insert(0, r'd:\XNLH\quant')
sys.path.insert(0, r'd:\XNLH\quant\research')
from mimo_stratified_benchmark_v2 import collect_stratified_real_points
import sqlite3

conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
pts = collect_stratified_real_points(conn, target_per_bucket=28)
conn.close()

eth = [p for p in pts if p['symbol'] == 'ETH']
bug = [p for p in eth if '2026-07-12T05' <= p['ts'] <= '2026-08-03']
print(f'total={len(pts)}  ETH={len(eth)}  ETH_in_OI_bug_window={len(bug)}')
for p in bug:
    print('  BUG-WINDOW SAMPLE:', p['ts'], p['stratum'], f"ret24h={p['ret_24h_pct']:+.2f}%")
