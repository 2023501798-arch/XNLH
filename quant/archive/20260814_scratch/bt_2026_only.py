# -*- coding: utf-8 -*-
"""
Backtest 2026.01.01 - 2026.07.31 ONLY
Initial capital $547.4, data starts from 2026-01-01 (no pre-run compounding)
IC window [i-34:i-6] to match live (no look-ahead)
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

SYMBOLS = ['HYPE', 'ZEC', 'ETH']
WEIGHTS = {'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3}

START = '2025-10-01'  # load from Oct 2025 to have IC warmup, but only trade 2026.01+

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START}'", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START}'", conn)
conn.close()

data_dict = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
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
    # Only keep 2026.01.01+ for trading, but keep warmup data
    mask = d6.index >= pd.Timestamp('2026-01-01', tz='UTC')
    d6 = d6[mask].copy()
    data_dict[sym] = d6
    mask_2026 = d6.index <= pd.Timestamp('2026-07-31 23:59:59', tz='UTC')
    gl = int((d6.loc[mask_2026, 'signal'] == 1).sum())
    gs = int((d6.loc[mask_2026, 'signal'] == -1).sum())
    print(f"  {sym}: {len(d6)} bars, gated LONG={gl} SHORT={gs}")

engine = PortfolioBacktestEngine(
    weights=WEIGHTS,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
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
print(f"  Backtest 2026.01.01-07.31 | $547.4 start | IC fixed (no lookahead)")
print(f"{'='*70}")
print(f"  Trades:     {n}")
if n:
    print(f"  Win Rate:   {wins/n*100:.1f}%")
print(f"  PF:         {pf:.2f}")
print(f"  KillSwitch: {ks['triggers']} triggers, {ks['halted_bars']} bars")
print(f"  Start:      ${equity.iloc[0]:.2f}")
print(f"  End:        ${equity.iloc[-1]:.2f}")
print(f"  Return:     {(equity.iloc[-1]/equity.iloc[0]-1)*100:.2f}%")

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

# By symbol
print(f"\n  --- By Symbol ---")
for sym in SYMBOLS:
    sub = [t for t in trades if t['symbol'] == sym]
    if not sub:
        print(f"  {sym}: 0 trades")
        continue
    sw = len([t for t in sub if t.get('capital_return', 0) > 0])
    st = sum(t.get('capital_return', 0) for t in sub)
    print(f"  {sym}: {len(sub)} trades  WR {sw/len(sub)*100:.1f}%  Return {st*100:.2f}%")

# By month
print(f"\n  --- By Month ---")
print(f"  {'Month':<10} {'Trades':>7} {'WR':>7} {'Return%':>10} {'Equity$':>12}")
print("  " + "-" * 50)
monthly = pd.DataFrame([{'ts': data_dict[t['symbol']].index[t['entry_idx']], 'ret': t.get('capital_return', 0)} for t in trades])
monthly['month'] = pd.to_datetime(monthly['ts']).dt.strftime('%Y-%m')
for month, group in monthly.groupby('month'):
    mn = len(group)
    mw = len(group[group['ret'] > 0])
    mr = sum(group['ret']) * 100
    m_end = pd.Timestamp(month + '-01', tz='UTC') + pd.DateOffset(months=1)
    m_idx = next((i for i, ts in enumerate(equity.index) if ts >= m_end), len(equity)-1)
    m_eq = equity.iloc[m_idx]
    print(f"  {month:<10} {mn:>7} {mw/mn*100:>6.1f}% {mr:>9.2f}% {m_eq:>11.2f}")

# Trade details
print(f"\n  --- All Trades ({n}) ---")
print(f"{'#':>4} {'Sym':<5} {'Dir':<6} {'Entry':<20} {'Exit':<20} {'Type':<16} {'Ret%':>9} {'Equity$':>10}")
print("-" * 100)
trades_sorted = sorted(trades, key=lambda t: t['entry_idx'])
for i, t in enumerate(trades_sorted, 1):
    sym = t['symbol']
    d = 'LONG' if t['direction'] == 1 else 'SHORT'
    et = str(data_dict[sym].index[t['entry_idx']])[:19]
    xt = str(data_dict[sym].index[t['exit_idx']])[:19] if t['exit_idx'] < len(data_dict[sym]) else ''
    xt2 = t.get('exit_type', '')[:14]
    r = t.get('capital_return', 0) * 100
    eq_i = min(t['exit_idx'], len(equity)-1)
    eq = equity.iloc[eq_i]
    print(f"{i:>4} {sym:<5} {d:<6} {et:<20} {xt:<20} {xt2:<16} {r:>8.2f}% {eq:>9.2f}")
