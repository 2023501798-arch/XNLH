import sys, os
sys.path.insert(0, r'D:\XNLH\_archive_2026_03_04\4_backtest_lab')
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import numpy as np
import duckdb
from engine.smc_engine import SMCEngine

# 加载数据
DB_PATH = r'D:\XNLH\_archive_2026_03_04\data_hub\market_data.duckdb'
db = duckdb.connect(DB_PATH, read_only=True)
df = db.execute("""
    SELECT ts as time, open, high, low, close, vol
    FROM klines WHERE inst_id='BTC-USDT-SWAP' AND bar='4H'
    ORDER BY ts
""").fetchdf()
db.close()
df['time'] = pd.to_datetime(df['time'])
df = df.sort_values('time').reset_index(drop=True)

# EMA
ema_50 = df['close'].ewm(span=50, adjust=False).mean()
ema_200 = df['close'].ewm(span=200, adjust=False).mean()

# SMC 引擎
smc = SMCEngine(swing_lookback=5, ob_lookback=10, fvg_min_pct=0.002, atr_period=14)
result = smc.detect_all(df)
smc_signals = result['signals']

# 统计原始信号
long_raw = sum(1 for s in smc_signals if s.signal_type == 'long')
short_raw = sum(1 for s in smc_signals if s.signal_type == 'short')
print(f"SMC 原始信号: LONG={long_raw}, SHORT={short_raw}, 总={len(smc_signals)}")

# EMA 过滤后
long_filtered = 0
short_filtered = 0
for sig in smc_signals:
    i = sig.index
    if i < 200 or i >= len(df):
        continue
    price = df['close'].iloc[i]
    is_bullish = price > ema_50.iloc[i] and price > ema_200.iloc[i]
    is_bearish = price < ema_50.iloc[i] and price < ema_200.iloc[i]
    if sig.signal_type == 'long' and is_bullish:
        long_filtered += 1
    if sig.signal_type == 'short' and is_bearish:
        short_filtered += 1

print(f"EMA 过滤后: LONG={long_filtered}, SHORT={short_filtered}, 总={long_filtered+short_filtered}")

# 检查价格在 EMA 上方/下方的比例
above_both = ((ema_50 < df['close']) & (ema_200 < df['close'])).sum()
below_both = ((ema_50 > df['close']) & (ema_200 > df['close'])).sum()
between = len(df) - above_both - below_both
print(f"\n价格位置: 在双EMA上方={above_both}, 在双EMA下方={below_both}, 中间={between}")
print(f"总K线: {len(df)}")
