"""
Forensic Trade-by-Trade Loss Analysis for ETH (2022 Bear Market)
================================================================
Extracts:
1. Full exit reason distribution (Where did the losses come from?)
2. Average duration of losing vs winning trades
3. Concrete trade-by-trade log with price path analysis (MAE, MFE, Exit Price)
"""
import sys, os, sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_PATH = 'd:/XNLH/data/alpha_os.db'

conn = sqlite3.connect(DB_PATH)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH' ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest WHERE symbol='ETH' ORDER BY ts ASC", conn)
conn.close()

# Build 6H signals for ETH
d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
d6_2022 = d6[(d6.index >= '2022-01-01') & (d6.index <= '2022-12-31')].copy()

engine = SLTPEngine(
    fee_taker=0.0005,
    fee_maker=0.0002,
    slippage=0.0005,
    stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24,
    bar_hours=6,
    pos_size=0.33,
    fixed_sl=0.05,
    trailing_sl=0.04,
    take_profit=0.05
)

stats, trades, eq = engine.run(d6_2022[['open', 'high', 'low', 'close']], d6_2022['signal'])

tdf = pd.DataFrame(trades)
tdf['entry_ts'] = [str(d6_2022.index[t['entry_idx']]) for t in trades]
tdf['exit_ts'] = [str(d6_2022.index[t['exit_idx']] if t['exit_idx'] < len(d6_2022) else d6_2022.index[-1]) for t in trades]

print("=" * 95)
print("  【ETH 2022 年裸跑策略亏损根源逐笔与微观病理诊断】")
print(f"  总交易笔数: {len(tdf)} 笔 | 胜率: {stats['WR%']:.1f}% | 盈利因子: {stats['PF']:.2f} | 全年收益: {stats['TotalRet%']:+.2f}%")
print("=" * 95)

# 1. Exit Types Breakdown
print("\n[一、 平仓出场类型分布 (亏损发生在哪些出场动作上？)]")
print("-" * 95)
exit_summary = tdf.groupby('exit_type').agg(
    count=('net_return', 'count'),
    win_count=('net_return', lambda x: (x > 0).sum()),
    loss_count=('net_return', lambda x: (x <= 0).sum()),
    total_pnl=('capital_return', 'sum'),
    avg_ret=('net_return', 'mean')
)
exit_summary['win_rate'] = exit_summary['win_count'] / exit_summary['count'] * 100
for et, row in exit_summary.iterrows():
    print(f"  • {et:<20}: 共 {int(row['count']):>3} 笔 (胜 {int(row['win_count']):>2} / 负 {int(row['loss_count']):>3}) | 胜率: {row['win_rate']:>5.1f}% | 贡献总盈亏: {row['total_pnl']*100:>+7.2f}% | 单笔均盈亏: {row['avg_ret']*100:>+5.2f}%")

# 2. Sequential Trade Log Sample (First 15 trades of 2022)
print("\n" + "=" * 95)
print("[二、 2022 年初连续 12 笔交易逐笔解剖 (开平仓时间 / 进出场价格 / 出场原因 / 盈亏)]")
print("=" * 95)
print(f"{'#':<3} | {'方向':<5} | {'进场时间 (UTC)':<17} | {'进场价':>8} | {'出场时间 (UTC)':<17} | {'出场价':>8} | {'持有':>4} | {'出场原因':<15} | {'单笔净盈亏':>8} | {'本金盈亏'}")
print("-" * 95)

for idx, t in enumerate(trades[:15], 1):
    d_str = "多 LONG" if t['direction'] == 1 else "空 SHORT"
    en_t = tdf['entry_ts'].iloc[idx-1][:16]
    ex_t = tdf['exit_ts'].iloc[idx-1][:16]
    en_p = t['entry_price']
    ex_p = t['exit_price']
    hold = f"{t['bars_held']*6}h"
    r_type = t['exit_type']
    ret = t['net_return'] * 100
    cap_ret = t['capital_return'] * 100
    res_str = f"💰 {ret:>+6.2f}%" if ret > 0 else f"💸 {ret:>+6.2f}%"
    print(f"{idx:<3} | {d_str:<5} | {en_t:<17} | ${en_p:>7.1f} | {ex_t:<17} | ${ex_p:>7.1f} | {hold:>4} | {r_type:<15} | {res_str} | {cap_ret:>+6.2f}%")

print("\n" + "=" * 95)
