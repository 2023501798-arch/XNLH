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

# 分类统计
stats = {
    'total': len(smc_signals),
    'ob_long': 0, 'ob_short': 0,
    'fvg_long': 0, 'fvg_short': 0,
    'ema_filtered_out': 0,
    'sl_dist': [],  # 止损距离
}

ob_signals = []
fvg_signals = []

for sig in smc_signals:
    i = sig.index
    if i < 200 or i >= len(df):
        continue
    
    price = df['close'].iloc[i]
    is_bullish = price > ema_50.iloc[i] and price > ema_200.iloc[i]
    is_bearish = price < ema_50.iloc[i] and price < ema_200.iloc[i]
    
    # 统计 EMA 过滤
    if sig.signal_type == 'long' and not is_bullish:
        stats['ema_filtered_out'] += 1
        continue
    if sig.signal_type == 'short' and not is_bearish:
        stats['ema_filtered_out'] += 1
        continue
    
    # 统计信号类型
    if 'OB' in sig.reason:
        if sig.signal_type == 'long':
            stats['ob_long'] += 1
        else:
            stats['ob_short'] += 1
        ob_signals.append(sig)
    elif 'FVG' in sig.reason:
        if sig.signal_type == 'long':
            stats['fvg_long'] += 1
        else:
            stats['fvg_short'] += 1
        fvg_signals.append(sig)
    
    # 止损距离
    sl_dist = abs(price - sig.stop_loss) / price * 100
    stats['sl_dist'].append(sl_dist)

# 按年份统计
yearly = {}
for sig in smc_signals:
    i = sig.index
    if i >= len(df):
        continue
    year = df['time'].iloc[i].year
    if year not in yearly:
        yearly[year] = {'long': 0, 'short': 0}
    if sig.signal_type == 'long':
        yearly[year]['long'] += 1
    else:
        yearly[year]['short'] += 1

# 输出
print(f"{'='*60}")
print(f"  SMC 信号分布分析")
print(f"{'='*60}")
print(f"  总信号数: {stats['total']}")
print(f"  EMA 过滤掉: {stats['ema_filtered_out']}")
print(f"  有效信号: {stats['total'] - stats['ema_filtered_out']}")
print()
print(f"  信号来源:")
print(f"    OB 做多: {stats['ob_long']}")
print(f"    OB 做空: {stats['ob_short']}")
print(f"    FVG 做多: {stats['fvg_long']}")
print(f"    FVG 做空: {stats['fvg_short']}")

# 止损距离统计
sl_arr = np.array(stats['sl_dist'])
print(f"\n  止损距离 (结构止损):")
print(f"    最小: {sl_arr.min():.2f}%")
print(f"    最大: {sl_arr.max():.2f}%")
print(f"    平均: {sl_arr.mean():.2f}%")
print(f"    中位: {np.median(sl_arr):.2f}%")
print(f"    <1%: {(sl_arr < 1).sum()} 个")
print(f"    1-2%: {((sl_arr >= 1) & (sl_arr < 2)).sum()} 个")
print(f"    2-3%: {((sl_arr >= 2) & (sl_arr < 3)).sum()} 个")
print(f"    3-5%: {((sl_arr >= 3) & (sl_arr < 5)).sum()} 个")
print(f"    >5%: {(sl_arr >= 5).sum()} 个")

# 年度分布
print(f"\n  年度信号分布:")
print(f"  {'年份':>6} {'做多':>6} {'做空':>6} {'合计':>6} {'多空比':>8}")
for year in sorted(yearly.keys()):
    y = yearly[year]
    total = y['long'] + y['short']
    ratio = f"{y['long']/y['short']:.2f}" if y['short'] > 0 else "N/A"
    print(f"  {year:>6} {y['long']:>6} {y['short']:>6} {total:>6} {ratio:>8}")

# 季度信号密度
print(f"\n  季度信号密度 (4H K线数/信号数):")
df['quarter'] = df['time'].dt.to_period('Q')
for q in df['quarter'].unique():
    q_start = df[df['quarter'] == q]['time'].iloc[0]
    q_end = df[df['quarter'] == q]['time'].iloc[-1]
    q_signals = [s for s in smc_signals if s.index < len(df) and q_start <= df['time'].iloc[s.index] <= q_end]
    if q_signals:
        bars = len(df[df['quarter'] == q])
        density = bars / len(q_signals)
        print(f"  {q}: {len(q_signals)} 信号 / {bars} K线 = 每 {density:.0f} 根 1 个信号")
