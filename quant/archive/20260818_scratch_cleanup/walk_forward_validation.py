"""
dual_mode_1h Walk-Forward 验证
================================
将 SNDK 数据切分为 IS/OOS 窗口，验证策略样本外稳定性。
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_dual_mode_opening_signal

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SNDK'", conn)
conn.close()

FROZEN_SIG = dict(hold_hours=3, wick_threshold=0.38, body_threshold=0.55)

df = build_dual_mode_opening_signal('SNDK', ohlcv_raw, **FROZEN_SIG)
df = df.set_index('ts').sort_index()

print(f"SNDK 数据: {len(df)} bars, {df.index[0]} ~ {df.index[-1]}")

# Walk-Forward: 30天 IS / 15天 OOS, 步长 15天 (1H bars)
is_bars = 30 * 24    # 720
oos_bars = 15 * 24   # 360
step = 15 * 24       # 360

engine_params = dict(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.99,
    pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold=3, bar_hours=1.0, bars_per_year=8760,
    reentry_block=True
)

n = len(df)
windows = []
start = 0
wid = 0

while start + is_bars + oos_bars <= n:
    oos_start = start + is_bars
    oos_end = start + is_bars + oos_bars

    # 信号需要 lookback, 给前面多取 200 bars
    lookback = 200
    full_start = max(0, oos_start - lookback)
    full_slice = df.iloc[full_start:oos_end].copy()

    signal = full_slice['signal'].astype(int)
    sl_prices = full_slice['sl_price']

    # 只取 OOS 部分 (保持 datetime index)
    oos_signal = signal.iloc[-oos_bars:]
    oos_sl = sl_prices.iloc[-oos_bars:]
    oos_df = df.iloc[oos_start:oos_end].copy()

    engine = SLTPEngine(**engine_params)
    stats, trades, equity = engine.run(oos_df, oos_signal, sl_prices=oos_sl)

    oos_start_ts = df.index[oos_start]
    oos_end_ts = df.index[oos_end - 1]

    windows.append({
        'wid': wid,
        'oos_start': str(oos_start_ts)[:10],
        'oos_end': str(oos_end_ts)[:10],
        'trades': stats['Trades'],
        'wr': stats['WR%'],
        'pf': stats['PF'],
        'ret': stats['TotalRet%'],
        'mdd': stats['MDD%'],
        'sharpe': stats['Sharpe'],
    })

    start += step
    wid += 1

print(f"\n{'='*80}")
print(f"  Walk-Forward 验证 — SNDK (IS=30天, OOS=15天, 步长=15天)")
print(f"{'='*80}")
print(f"  {'窗口':>4} {'OOS起':<12} {'OOS止':<12} {'笔数':>4} {'胜率':>6} {'PF':>6} {'收益%':>8} {'MDD%':>8} {'Sharpe':>7}")
print("  " + "-" * 70)

positive = 0
for w in windows:
    print(f"  W{w['wid']:<3} {w['oos_start']:<12} {w['oos_end']:<12} {w['trades']:>4} {w['wr']:>5.1f}% {w['pf']:>6.2f} {w['ret']:>+7.2f} {w['mdd']:>7.2f}% {w['sharpe']:>7.2f}")
    if w['ret'] > 0:
        positive += 1

n_win = len(windows)
if n_win:
    print(f"\n  正收益窗口: {positive}/{n_win} ({positive/n_win*100:.0f}%)")
    avg_ret = np.mean([w['ret'] for w in windows])
    avg_pf = np.mean([w['pf'] for w in windows])
    avg_wr = np.mean([w['wr'] for w in windows])
    print(f"  平均收益: {avg_ret:+.2f}%")
    print(f"  平均PF: {avg_pf:.2f}")
    print(f"  平均胜率: {avg_wr:.1f}%")

    # 连续复利
    eq = np.array([1 + w['ret']/100 for w in windows])
    cumul = np.prod(eq) - 1
    print(f"\n  连续复利: {cumul*100:+.2f}% (所有 OOS 窗口连乘)")

print(f"{'='*80}")
