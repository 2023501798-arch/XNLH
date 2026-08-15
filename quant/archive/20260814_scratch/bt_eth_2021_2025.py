# -*- coding: utf-8 -*-
"""
ETH backtest 2021-12 ~ 2025-06
IC fixed [i-34:i-6], $547.4 start, RegimeGate, PortfolioBacktestEngine
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np, math
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal

DB_ALPHA = 'd:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

START = '2021-12-01'
END = '2025-06-01'

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START}' AND ts < '{END}'", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START}' AND ts < '{END}'", conn)
conn.close()

print(f"Data: OHLCV={len(ohlcv_raw)}, OI={len(oi_raw)}")
print(f"Period: {START} -> {END}")

d6 = build_signal('ETH', ohlcv_raw, oi_raw, lookback=24, threshold=20)
if d6 is None:
    print("No data!")
    sys.exit(1)

d6 = d6.copy()
d6['oi_chg'] = d6['oiv'].pct_change(1)
d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()

# IC [i-34:i-6] — matches live, no look-ahead
ic_7d = pd.Series(np.nan, index=d6.index)
for i in range(34, len(d6)):
    chunk = d6.iloc[i-34:i-6]
    v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
    if len(v) >= 15:
        ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
        ic_7d.iloc[i] = ic if not np.isnan(ic) else 0

signal_gated = d6['signal'].astype(int).copy()
for i in range(len(d6)):
    if signal_gated.iloc[i] != 0:
        ic = ic_7d.iloc[i]
        act = d6['activity'].iloc[i]
        if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
            signal_gated.iloc[i] = 0

d6['signal'] = signal_gated
gl = int((d6['signal'] == 1).sum())
gs = int((d6['signal'] == -1).sum())
print(f"ETH: {len(d6)} bars, gated LONG={gl} SHORT={gs}")

data_dict = {'ETH': d6}

engine = PortfolioBacktestEngine(
    weights={'ETH': 1.0},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=1, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=547.4,
)

result = engine.run(data_dict)
trades = result['trades']
equity = result['equity']
ks = result['kill_switch']

n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl_ = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl_ if gl_ > 0 else float('inf')

print(f"\n{'='*70}")
print(f"  ETH Backtest {START} ~ {END} | $547.4 start | IC fixed (no lookahead)")
print(f"{'='*70}")
print(f"  Trades:     {n}")
if n:
    print(f"  Win Rate:   {wins/n*100:.1f}%")
print(f"  PF:         {pf:.2f}")
print(f"  KillSwitch: {ks['triggers']} triggers, {ks['halted_bars']} bars")
print(f"  Start:      ${equity.iloc[0]:.2f}")
print(f"  End:        ${equity.iloc[-1]:.2f}")
print(f"  Return:     {(equity.iloc[-1]/equity.iloc[0]-1)*100:.2f}%")
print(f"  Max Equity: ${equity.max():.2f}")
print(f"  Min Equity: ${equity.min():.2f}")
peak = equity.cummax()
dd = (peak - equity) / peak * 100
print(f"  Max DD:     {dd.max():.2f}%")

# Exit types
from collections import Counter
exit_types = Counter(t.get('exit_type', 'unknown') for t in trades)
print(f"\n  --- Exit Types ---")
for etype, count in exit_types.most_common():
    sub = [t for t in trades if t.get('exit_type') == etype]
    wr = len([t for t in sub if t.get('capital_return', 0) > 0]) / count * 100
    avg = np.mean([t.get('capital_return', 0) for t in sub]) * 100
    tot = sum(t.get('capital_return', 0) for t in sub) * 100
    print(f"  {etype:<20} {count:>4} ({count/n*100:.1f}%)  WR={wr:.1f}%  avg={avg:+.2f}%  total={tot:+.2f}%")

# By year
print(f"\n  --- By Year ---")
print(f"  {'Year':<8} {'Trades':>7} {'WR':>7} {'Return%':>10} {'Equity$':>14}")
print("  " + "-" * 50)
yearly = pd.DataFrame([{
    'ts': d6.index[t['entry_idx']],
    'ret': t.get('capital_return', 0)
} for t in trades])
yearly['year'] = pd.to_datetime(yearly['ts']).dt.strftime('%Y')
for year, group in yearly.groupby('year'):
    yn = len(group)
    yw = len(group[group['ret'] > 0])
    yr = sum(group['ret']) * 100
    y_end = pd.Timestamp(year + '-12-31', tz='UTC')
    y_idx = next((i for i, ts in enumerate(equity.index) if ts > y_end), len(equity)-1)
    y_eq = equity.iloc[y_idx]
    print(f"  {year:<8} {yn:>7} {yw/yn*100:>6.1f}% {yr:>9.2f}% {y_eq:>13.2f}")

# By month (sample key months)
print(f"\n  --- By Month ---")
print(f"  {'Month':<10} {'Trades':>7} {'WR':>7} {'Return%':>10} {'Equity$':>14}")
print("  " + "-" * 52)
monthly = pd.DataFrame([{
    'ts': d6.index[t['entry_idx']],
    'ret': t.get('capital_return', 0)
} for t in trades])
monthly['month'] = pd.to_datetime(monthly['ts']).dt.strftime('%Y-%m')
for month, group in monthly.groupby('month'):
    mn = len(group)
    mw = len(group[group['ret'] > 0])
    mr = sum(group['ret']) * 100
    m_end = pd.Timestamp(month + '-01', tz='UTC') + pd.DateOffset(months=1)
    m_idx = next((i for i, ts in enumerate(equity.index) if ts >= m_end), len(equity)-1)
    m_eq = equity.iloc[m_idx]
    print(f"  {month:<10} {mn:>7} {mw/mn*100:>6.1f}% {mr:>9.2f}% {m_eq:>13.2f}")
