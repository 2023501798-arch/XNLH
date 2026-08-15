"""
Forensic Breakdown of Short Signals & Price-OI Dynamics during Big 2022 Crashes:
1. May 2022 (LUNA Crash)
2. June 2022 (3AC / $17,500 bottom)
3. Nov 2022 (FTX Crash)
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np

from trading.signal_builder import build_signal

DB_PATH = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)

ohlcv = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts", conn)
oi = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts", conn)
conn.close()

d6 = build_signal('BTC', ohlcv, oi, lookback=24, threshold=20)
d6 = d6.dropna(subset=['chg'])

# Let's inspect FTX Crash (2022-11-05 ~ 2022-11-15)
ftx = d6[(d6.index >= '2022-11-06') & (d6.index <= '2022-11-13')].copy()
ftx['fwd_ret_6h'] = (ftx['close'].shift(-1) / ftx['close'] - 1) * 100
ftx['price_chg'] = (ftx['close'] / ftx['open'] - 1) * 100
ftx['oi_chg_pct'] = ftx['chg'] * 100

print("=" * 95)
print("  【FTX 崩盘周真实交易切片 (2022-11-06 ~ 2022-11-13)】策略到底在干什么？")
print("=" * 95)
print(f"  {'时间(UTC)':<20} {'开盘价':>8} {'收盘价':>8} {'Bar涨跌%':>9} {'OI变动%':>9} {'信号(1多/-1空)':>14} {'下根Bar涨跌%':>12}")
print("  " + "-" * 90)

for idx, row in ftx.iterrows():
    ts_str = idx.strftime('%Y-%m-%d %H:%M')
    sig_str = "LONG (开多)" if row['signal'] == 1 else ("SHORT(开空)" if row['signal'] == -1 else "FLAT (观望)")
    print(f"  {ts_str:<20} {row['open']:>8.1f} {row['close']:>8.1f} {row['price_chg']:>+8.2f}% {row['oi_chg_pct']:>+8.2f}% {sig_str:>14} {row['fwd_ret_6h']:>+11.2f}%")

print("=" * 95)
