"""
Deep Forensic Analysis: Why did ETH fail to capture trends in 2022-2024?
========================================================================
Analyze:
1. MFE vs MAE (Were we stopped out before the trend unfolded?)
2. Exit Type Distribution (5% TP vs 5% SL vs 4% Trail vs Signal Exit)
3. Average Trend Duration vs Strategy Max Hold (24h)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB_PATH = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)

ohlcv = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts", conn)
oi = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='ETH' ORDER BY ts", conn)
conn.close()

d6 = build_signal('ETH', ohlcv, oi, lookback=24, threshold=20)
d6 = d6.dropna(subset=['chg'])

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33, fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001, max_hold_hours=24,
    bar_hours=6, bars_per_year=1460, leverage=1.0
)

eng = SLTPEngine(**ENGINE_PARAMS)
stats, trades, eq = eng.run(d6[['open', 'high', 'low', 'close']], d6['signal'])

df_t = pd.DataFrame(trades)
df_t['entry_time'] = [d6.index[t['entry_idx']] if t['entry_idx'] < len(d6) else None for t in trades]
df_t['exit_time'] = [d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else None for t in trades]
df_t['year'] = df_t['entry_time'].dt.year

print("=" * 90)
print("  深度病理分析: 为什么 ETH 在 2022-2024 年抓不住大趋势？")
print("=" * 90)

for period_label, years in [('熊市/震荡期 (2022 ~ 2024)', [2022, 2023, 2024]), ('动量牛市期 (2025 ~ 2026)', [2025, 2026])]:
    sub = df_t[df_t['year'].isin(years)]
    n = len(sub)
    w = (sub['return'] > 0).sum()
    wr = w / n * 100
    
    # Exit type breakdown
    exits = sub['exit_type'].value_counts()
    exits_pct = (exits / n * 100).to_dict()
    
    # TP hit rate
    tp_hits = sub[sub['exit_type'].str.contains('take_profit')]
    tp_rate = len(tp_hits) / n * 100
    
    # SL / Trail hits
    sl_hits = sub[sub['exit_type'].str.contains('sl')]
    sl_rate = len(sl_hits) / n * 100
    
    # Signal Exit / Reversal hits (exited prematurely before TP/SL)
    sig_hits = sub[sub['exit_type'].str.contains('signal')]
    sig_rate = len(sig_hits) / n * 100
    
    # MAE / MFE
    avg_mfe = sub['mfe'].mean() * 100
    avg_mae = sub['mae'].mean() * 100
    
    # Average holding bars
    avg_bars = sub['bars_held'].mean()
    avg_hours = avg_bars * 6
    
    print(f"\n{'─'*90}")
    print(f"  █ {period_label} (共 {n} 笔交易 | 胜率: {wr:.1f}%)")
    print(f"{'─'*90}")
    print(f"  1. 出场机制分布 (为什么被平仓?):")
    print(f"     • 止盈达成 (Take Profit +5%) : {len(tp_hits):>4} 笔 ({tp_rate:>5.1f}%)  <-- 真正吃到行情的比例")
    print(f"     • 止损/追踪扫损 (SL/Trail Stop) : {len(sl_hits):>4} 笔 ({sl_rate:>5.1f}%)  <-- 被洗盘/扫损出场")
    print(f"     • 信号变卦提前平仓 (Signal Exit): {len(sig_hits):>4} 笔 ({sig_rate:>5.1f}%)  <-- 持仓没走完信号就消失/反转")
    print(f"  2. 持仓与潜能统计:")
    print(f"     • 平均持仓时间: {avg_hours:.1f} 小时 ({avg_bars:.1f} 根 6H Bar)")
    print(f"     • 平均潜在最大涨幅 (MFE) : +{avg_mfe:.2f}%")
    print(f"     • 平均潜在最大逆行 (MAE) : {avg_mae:.2f}%")

print("\n" + "=" * 90)
