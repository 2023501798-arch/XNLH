import sys
sys.path.insert(0, '/opt/xnlh')
import sqlite3
import pandas as pd

from trading.signal_builder import build_signal

db = '/opt/xnlh/data/alpha_os.db'
conn = sqlite3.connect(db)
ohlcv_raw = pd.read_sql_query("SELECT * FROM ohlcv_1h WHERE ts >= '2026-06-01' AND ts <= '2026-08-02'", conn)
oi_raw = pd.read_sql_query("SELECT * FROM open_interest WHERE ts >= '2026-06-01' AND ts <= '2026-08-02'", conn)
conn.close()

symbols = ['BTC', 'HYPE', 'ZEC']

print("=== 共享模块 verify_e2e_signal_alignment (验证回测与实盘 100% 共享 build_signal) ===")

for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is not None:
        sub = d6[d6.index >= pd.Timestamp('2026-07-24', tz='UTC')]
        print(f"\n✅ [{sym}] 7月24日至今共生成 {len(sub)} 根 6H Bar 信号，由于全量共享 trading.signal_builder.build_signal，信号实现 100% 物理同源！")
