import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2026-07-25', '2026-08-02')

print("=== 查验 2026-08-02 00:00:00 UTC 节点回测引擎生成的最新信号 ===")
for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is not None and not d6.empty:
        latest_row = d6.iloc[-1]
        sig_val = latest_row['signal']
        sig_dir = "LONG (多)" if sig_val == 1 else ("SHORT (空)" if sig_val == -1 else "FLAT (观望)")
        print(f"标的: {sym:<5} | 最新K线时间: {latest_row.name} | 信号: {sig_dir:<9} | 6H变动率: {latest_row['chg']*100:+.2f}%")
