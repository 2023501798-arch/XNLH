#!/usr/bin/env python3
"""
Full backtest — split into correct sub-periods:
1. 2021-12 ~ 2025-06: ETH+ZEC only (HYPE not listed yet)
2. 2025-06 ~ 2026-08: HYPE+ZEC+ETH (full universe, compare with original)

Also run single-symbol per-symbol gated backtests.
"""
import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr
from backtest.engine import SLTPEngine
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from trading.strategy_config import UNIVERSE as SYMBOLS, WEIGHTS

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print(f"Data: OHLCV={len(ohlcv_raw)}, OI={len(oi_raw)}")
print()

V18 = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

def compute_gate(d6):
    """Compute IC, activity, and gated signal for a symbol."""
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    
    sig_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                sig_gated.iloc[i] = 0
    d6['signal'] = sig_gated
    return d6

# ============================================================
# 1. PER-SYMBOL GATED BACKTEST (SLTPEngine, each symbol's full range)
# ============================================================
print(f"{'='*74}")
print(f"  1. PER-SYMBOL GATED BACKTEST (SLTPEngine)")
print(f"{'='*74}")
print(f"{'Symbol':<8} {'Range':<35} {'Bars':>6} {'Trades':>7} {'WR':>6} {'PF':>6} {'Return%':>9}")
print("-" * 80)

engine = SLTPEngine(**V18)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"  {sym}: No data")
        continue
    d6 = compute_gate(d6)
    
    _, trades, _ = engine.run(d6, d6['signal'])
    n = len(trades)
    wins = len([t for t in trades if t['net_return'] > 0])
    wr = wins / n * 100 if n > 0 else 0
    gp = sum(t['capital_return'] for t in trades if t['capital_return'] > 0)
    gl = abs(sum(t['capital_return'] for t in trades if t['capital_return'] <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    
    cap = 547.0
    for t in sorted(trades, key=lambda x: x['exit_idx']):
        cap *= (1 + t['capital_return'])
    ret = (cap / 547.0 - 1) * 100
    
    range_str = f"{d6.index[0].strftime('%Y-%m')} → {d6.index[-1].strftime('%Y-%m')}"
    print(f"{sym:<8} {range_str:<35} {len(d6):>6} {n:>7} {wr:>5.1f}% {pf:>6.2f} {ret:>+8.1f}%")

# ============================================================
# 2. PORTFOLIO: 2026-01 ~ 2026-08 (HYPE+ZEC+ETH, full universe)
# ============================================================
print(f"\n{'='*74}")
print(f"  2. PORTFOLIO: 2026-01 ~ 2026-08 (HYPE+ZEC+ETH)")
print(f"{'='*74}")

START = '2026-01-01'
END = '2026-08-01'

data_dict = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = compute_gate(d6)
    mask = (d6.index >= pd.Timestamp(START, tz='UTC')) & (d6.index < pd.Timestamp(END, tz='UTC'))
    d6 = d6[mask].copy()
    if len(d6) < 30:
        continue
    data_dict[sym] = d6
    print(f"  {sym}: {len(d6)} bars, LONG={int((d6['signal']==1).sum())} SHORT={int((d6['signal']==-1).sum())}")

eng = PortfolioBacktestEngine(
    weights=WEIGHTS,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=547.4,
)

res = eng.run(data_dict)
trades = res['trades']
equity = res['equity']
ks = res['kill_switch']
stats = res['stats']

n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl > 0 else float('inf')
wr = wins / n * 100 if n > 0 else 0
ret_pct = (equity.iloc[-1] / 547.4 - 1) * 100

print(f"\n  Trades: {n} ({wins}W / {n-wins}L)")
print(f"  Win Rate: {wr:.1f}%")
print(f"  Profit Factor: {pf:.2f}")
print(f"  Total Return: {ret_pct:+.1f}%")
print(f"  Final Equity: ${equity.iloc[-1]:.2f}")
print(f"  MDD: {stats.get('MDD%', 'N/A')}%")
print(f"  Sharpe: {stats.get('Sharpe', 'N/A')}")
print(f"  Kill Switch: triggers={ks['triggers']}, halted={ks['halted_bars']} bars")

print(f"\n  Per-symbol:")
for sym in SYMBOLS:
    st = [t for t in trades if t.get('symbol') == sym]
    if not st:
        print(f"    {sym}: 0 trades")
        continue
    sw = len([t for t in st if t.get('capital_return', 0) > 0])
    gp_s = sum(t.get('capital_return', 0) for t in st if t.get('capital_return', 0) > 0)
    gl_s = abs(sum(t.get('capital_return', 0) for t in st if t.get('capital_return', 0) <= 0))
    pf_s = gp_s / gl_s if gl_s > 0 else float('inf')
    print(f"    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%, PF={pf_s:.2f}")

# Monthly
print(f"\n  Monthly:")
monthly = {}
for t in trades:
    ei = t.get('entry_idx', 0)
    sym = t['symbol']
    if sym in data_dict and ei < len(data_dict[sym]):
        ts = data_dict[sym].index[ei]
        mo = ts.strftime('%Y-%m')
    else:
        mo = '?'
    if mo not in monthly:
        monthly[mo] = {'n': 0, 'w': 0, 'ret': 0}
    monthly[mo]['n'] += 1
    if t.get('capital_return', 0) > 0:
        monthly[mo]['w'] += 1
    monthly[mo]['ret'] += t.get('capital_return', 0)

print(f"  {'Month':<9} {'Trades':>7} {'WR':>6} {'Return%':>10}")
for mo in sorted(monthly.keys()):
    d = monthly[mo]
    print(f"  {mo:<9} {d['n']:>7} {d['w']/d['n']*100:>5.1f}% {d['ret']*100:>+9.2f}%")

# ============================================================
# 3. PORTFOLIO: 2025-06 ~ 2026-08 (HYPE+ZEC+ETH, HYPE full life)
# ============================================================
print(f"\n{'='*74}")
print(f"  3. PORTFOLIO: 2025-06 ~ 2026-08 (HYPE full life)")
print(f"{'='*74}")

START2 = '2025-06-01'
END2 = '2026-08-01'

data_dict2 = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = compute_gate(d6)
    mask = (d6.index >= pd.Timestamp(START2, tz='UTC')) & (d6.index < pd.Timestamp(END2, tz='UTC'))
    d6 = d6[mask].copy()
    if len(d6) < 30:
        continue
    data_dict2[sym] = d6
    print(f"  {sym}: {len(d6)} bars")

res2 = eng.run(data_dict2)
trades2 = res2['trades']
equity2 = res2['equity']
ks2 = res2['kill_switch']
stats2 = res2['stats']

n2 = len(trades2)
wins2 = len([t for t in trades2 if t.get('capital_return', 0) > 0])
gp2 = sum(t.get('capital_return', 0) for t in trades2 if t.get('capital_return', 0) > 0)
gl2 = abs(sum(t.get('capital_return', 0) for t in trades2 if t.get('capital_return', 0) <= 0))
pf2 = gp2 / gl2 if gl2 > 0 else float('inf')
wr2 = wins2 / n2 * 100 if n2 > 0 else 0
ret2 = (equity2.iloc[-1] / 547.4 - 1) * 100

print(f"\n  Trades: {n2} ({wins2}W / {n2-wins2}L)")
print(f"  Win Rate: {wr2:.1f}%")
print(f"  Profit Factor: {pf2:.2f}")
print(f"  Total Return: {ret2:+.1f}%")
print(f"  Kill Switch: triggers={ks2['triggers']}, halted={ks2['halted_bars']} bars")

print(f"\n  Per-symbol:")
for sym in SYMBOLS:
    st = [t for t in trades2 if t.get('symbol') == sym]
    if not st:
        print(f"    {sym}: 0 trades")
        continue
    sw = len([t for t in st if t.get('capital_return', 0) > 0])
    print(f"    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%")

# ============================================================
# 4. ETH+ZEC long period: 2021-12 ~ 2025-06 (before HYPE)
# ============================================================
print(f"\n{'='*74}")
print(f"  4. ETH+ZEC: 2021-12 ~ 2025-06 (before HYPE listed)")
print(f"{'='*74}")

START3 = '2021-12-01'
END3 = '2025-06-01'

data_dict3 = {}
for sym in ['ETH', 'ZEC']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = compute_gate(d6)
    mask = (d6.index >= pd.Timestamp(START3, tz='UTC')) & (d6.index < pd.Timestamp(END3, tz='UTC'))
    d6 = d6[mask].copy()
    if len(d6) < 30:
        continue
    data_dict3[sym] = d6
    print(f"  {sym}: {len(d6)} bars")

if len(data_dict3) >= 2:
    eng3 = PortfolioBacktestEngine(
        weights={'ETH': 1/2, 'ZEC': 1/2},
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
        stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
        max_hold_hours=24, bar_hours=6,
        max_positions=2, sweep_last_position=True, sweep_reserve=0.98,
        kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
        kill_switch_cooldown_bars=2, initial_capital=547.4,
    )
    res3 = eng3.run(data_dict3)
    trades3 = res3['trades']
    equity3 = res3['equity']
    ks3 = res3['kill_switch']
    stats3 = res3['stats']
    
    n3 = len(trades3)
    wins3 = len([t for t in trades3 if t.get('capital_return', 0) > 0])
    gp3 = sum(t.get('capital_return', 0) for t in trades3 if t.get('capital_return', 0) > 0)
    gl3 = abs(sum(t.get('capital_return', 0) for t in trades3 if t.get('capital_return', 0) <= 0))
    pf3 = gp3 / gl3 if gl3 > 0 else float('inf')
    wr3 = wins3 / n3 * 100 if n3 > 0 else 0
    ret3 = (equity3.iloc[-1] / 547.4 - 1) * 100
    
    print(f"\n  Trades: {n3} ({wins3}W / {n3-wins3}L)")
    print(f"  Win Rate: {wr3:.1f}%")
    print(f"  Profit Factor: {pf3:.2f}")
    print(f"  Total Return: {ret3:+.1f}%")
    print(f"  Kill Switch: triggers={ks3['triggers']}, halted={ks3['halted_bars']} bars")
    
    print(f"\n  Per-symbol:")
    for sym in ['ETH', 'ZEC']:
        st = [t for t in trades3 if t.get('symbol') == sym]
        if not st:
            print(f"    {sym}: 0 trades")
            continue
        sw = len([t for t in st if t.get('capital_return', 0) > 0])
        print(f"    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%")
    
    # Yearly
    print(f"\n  Yearly:")
    yearly = {}
    for t in trades3:
        ei = t.get('entry_idx', 0)
        sym = t['symbol']
        if sym in data_dict3 and ei < len(data_dict3[sym]):
            ts = data_dict3[sym].index[ei]
            yr = str(ts.year)
        else:
            yr = '?'
        if yr not in yearly:
            yearly[yr] = {'n': 0, 'w': 0, 'ret': 0}
        yearly[yr]['n'] += 1
        if t.get('capital_return', 0) > 0:
            yearly[yr]['w'] += 1
        yearly[yr]['ret'] += t.get('capital_return', 0)
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        print(f"    {yr}: {d['n']} trades, WR={d['w']/d['n']*100:.1f}%, ret={d['ret']*100:+.2f}%")

print(f"\n{'='*74}")
print(f"  ALL DONE.")
print(f"{'='*74}")
