import sys, os
sys.path.insert(0, r'D:\XNLH\_archive_2026_03_04\4_backtest_lab')
sys.path.insert(0, r'D:\XNLH\quant')

import pandas as pd
import numpy as np
import duckdb
from engine_sltp import SLTPEngine
from engine.smc_engine import SMCEngine

# === 加载数据 ===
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

print(f"数据: {len(df)} 根 K 线, {df['time'].iloc[0]} ~ {df['time'].iloc[-1]}")

# === SMC 引擎 ===
smc = SMCEngine(swing_lookback=5, ob_lookback=10, fvg_min_pct=0.002, atr_period=14)
result = smc.detect_all(df)
smc_signals = result['signals']
print(f"SMC 原始信号数: {len(smc_signals)}")

# EMA
ema_50 = df['close'].ewm(span=50, adjust=False).mean()
ema_200 = df['close'].ewm(span=200, adjust=False).mean()

# === 构造信号（模拟实盘 signal_manager 逻辑）===
# 实盘逻辑：每次调用 detect_all，取最后一个信号，检查是否在 5 根内
# 所以每根 K 线都可能有信号，只要最近 5 根内有 SMC 信号且 EMA 满足

n = len(df)
signal_series = pd.Series(0, index=df.index)
sl_prices = pd.Series(np.nan, index=df.index)

# 建立信号索引：每根 K 线对应的最近信号
signal_at_bar = {}  # bar_idx -> (direction, price, sl_price)
for sig in smc_signals:
    i = sig.index
    if i < 200 or i >= n:
        continue
    price = df['close'].iloc[i]
    is_bullish = price > ema_50.iloc[i] and price > ema_200.iloc[i]
    is_bearish = price < ema_50.iloc[i] and price < ema_200.iloc[i]

    if sig.signal_type == 'long' and not is_bullish:
        continue
    if sig.signal_type == 'short' and not is_bearish:
        continue

    direction = 1 if sig.signal_type == 'long' else -1
    signal_at_bar[i] = (direction, price, sig.stop_loss)  # 保存原始结构止损

# 模拟实盘：每根 K 线检查最近 5 根内是否有信号
for i in range(200, n):
    # 找最近 5 根内的信号
    found = None
    for lookback in range(6):  # 0~5
        j = i - lookback
        if j in signal_at_bar:
            found = signal_at_bar[j]
            break

    if found:
        direction, price, sl = found
        signal_series.iloc[i] = direction
        # 限制结构止损最大距离 1%
        if direction == 1:
            sl_prices.iloc[i] = max(sl, price * 0.99)  # 止损不低于入场价-1%
        else:
            sl_prices.iloc[i] = min(sl, price * 1.01)  # 止损不高于入场价+1%

entry_count = (signal_series != 0).sum()
print(f"有效信号 K 线数: {entry_count}")

# === 回测（实盘参数）===
engine = SLTPEngine(
    fixed_sl=0.01,
    trailing_sl=0.02,
    take_profit=0.02,
    pos_size=0.50,
    fee=0.0002,
    slippage=0.0005,
    leverage=4.0,
    bars_per_year=2190,
)

stats_dict, trades, equity = engine.run(df, signal_series, sl_prices=sl_prices)

# === 结果 ===
print(f"\n{'='*60}")
print(f"  SMC 回测 — 最近半年 | 实盘逻辑")
print(f"{'='*60}")
print(f"  标的: BTC-USDT-SWAP 4H")
print(f"  仓位: 50% | 杠杆: 4x | 止损: 2% | 止盈: 4% | 移动止损: 3%")
print(f"{'='*60}")
for k, v in stats_dict.items():
    if k != 'ExitTypes':
        print(f"  {k}: {v}")
print(f"  Exit Types: {stats_dict.get('ExitTypes', {})}")

# 最近一个月
if trades:
    print(f"\n{'='*80}")
    print(f"  最近一个月交易明细")
    print(f"{'='*80}")
    cutoff = df['time'].max() - pd.Timedelta(days=30)
    last_month = []
    for t in trades:
        exit_time = df['time'].iloc[t['exit_idx']] if t['exit_idx'] < len(df) else None
        entry_time = df['time'].iloc[t['entry_idx']] if t['entry_idx'] < len(df) else None
        if exit_time and exit_time >= cutoff:
            last_month.append({**t, 'entry_time': entry_time, 'exit_time': exit_time})

    total_pnl = 0
    wins = 0
    losses = 0
    for idx, t in enumerate(last_month, 1):
        dir_str = 'LONG' if t['direction'] == 1 else 'SHORT'
        entry_str = t['entry_time'].strftime('%m-%d %H:%M') if t['entry_time'] else '-'
        exit_str = t['exit_time'].strftime('%m-%d %H:%M') if t['exit_time'] else '-'
        pnl = t['return'] * 100
        total_pnl += pnl
        if pnl > 0:
            wins += 1
        else:
            losses += 1
        print(f"  {idx:>2}. {dir_str:>5} {entry_str} @{t['entry_price']:>8.0f} -> {exit_str} @{t['exit_price']:>8.0f}  {pnl:>+6.2f}%  [{t['exit_type']}]  {t['bars_held']}bars")

    wr = wins / len(last_month) * 100 if last_month else 0
    print(f"  {'='*70}")
    print(f"  {len(last_month)} 笔 | {wins}胜{losses}负 | 胜率 {wr:.1f}% | 累计 {total_pnl:+.2f}%")
