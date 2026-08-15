#!/usr/bin/env python3
"""
4.7年 FUTURES K线 带门控回测 — ETH + ZEC (当前universe中有长数据的标的)
Futures klines from Binance Vision, RegimeGate 门控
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

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

# ETH + ZEC have 4.7yr futures data; HYPE only 1.2yr
SYMBOLS = ['ETH', 'ZEC']
WEIGHTS = {'ETH': 1/2, 'ZEC': 1/2}

START = '2021-12-01'  # OI starts here for ETH/ZEC
END = '2025-06-01'    # Before live data

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START}' AND ts < '{END}'", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START}' AND ts < '{END}'", conn)
conn.close()

print(f"Data: OHLCV={len(ohlcv_raw)}, OI={len(oi_raw)}")
print(f"Period: {START} → {END}")
print(f"Symbols: {SYMBOLS}")
print(f"Gate: IC > {IC_THRESHOLD} AND activity >= {ACTIVITY_THRESHOLD}")
print()

# Verify futures data
for sym in SYMBOLS:
    sub = ohlcv_raw[ohlcv_raw['symbol'] == sym]
    if len(sub) > 0:
        avg_vol = sub['volume'].mean()
        print(f"  {sym}: {len(sub)} rows, avg volume={avg_vol:,.0f}")

V18_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

# === Per-symbol: raw vs gated ===
print("\n" + "=" * 74)
print(f"  PER-SYMBOL: RAW vs GATED (SLTPEngine)")
print(f"=" * 74)
print(f"{'Symbol':<8} {'Raw':>6} {'Gated':>6} {'Raw_WR':>8} {'Gated_WR':>9} {'Gated_Ret':>11} {'Gated_PF':>9}")
print("-" * 65)

engine = SLTPEngine(**V18_PARAMS)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"  {sym}: No data")
        continue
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
    
    sig_raw = d6['signal'].astype(int).copy()
    sig_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                sig_gated.iloc[i] = 0
    
    n_raw = int(sig_raw.ne(0).sum())
    n_gated = int(sig_gated.ne(0).sum())
    
    _, trades_raw, _ = engine.run(d6, sig_raw)
    wr_raw = len([t for t in trades_raw if t['net_return'] > 0]) / len(trades_raw) * 100 if trades_raw else 0
    
    _, trades_gated, _ = engine.run(d6, sig_gated)
    n_g = len(trades_gated)
    wins_g = len([t for t in trades_gated if t['net_return'] > 0])
    wr_g = wins_g / n_g * 100 if n_g > 0 else 0
    gp = sum(t['capital_return'] for t in trades_gated if t['capital_return'] > 0)
    gl = abs(sum(t['capital_return'] for t in trades_gated if t['capital_return'] <= 0))
    pf_g = gp / gl if gl > 0 else float('inf')
    
    cap = 547.0
    for t in sorted(trades_gated, key=lambda x: x['exit_idx']):
        cap *= (1 + t['capital_return'])
    ret_g = (cap / 547.0 - 1) * 100
    
    print(f"{sym:<8} {n_raw:>6} {n_gated:>6} {wr_raw:>7.1f}% {wr_g:>8.1f}% {ret_g:>+10.1f}% {pf_g:>8.2f}")

# === Portfolio gated ===
print(f"\n{'='*74}")
print(f"  PORTFOLIO GATED (ETH+ZEC, {START}~{END})")
print(f"{'='*74}")

data_dict = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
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
    data_dict[sym] = d6
    print(f"  {sym}: {len(d6)} bars, gated LONG={int((sig_gated==1).sum())} SHORT={int((sig_gated==-1).sum())}")

eng = PortfolioBacktestEngine(
    weights=WEIGHTS,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=2, sweep_last_position=True, sweep_reserve=0.98,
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

# Per-symbol
print(f"\n  Per-symbol:")
for sym in SYMBOLS:
    st = [t for t in trades if t.get('symbol') == sym]
    if not st:
        print(f"    {sym}: 0 trades")
        continue
    sw = len([t for t in st if t.get('capital_return', 0) > 0])
    print(f"    {sym}: {len(st)} trades, WR={sw/len(st)*100:.1f}%")

# Exit types
exit_types = {}
for t in trades:
    et = t.get('exit_type', 'unknown')
    exit_types[et] = exit_types.get(et, 0) + 1
print(f"  Exit Types: {exit_types}")

# Yearly
print(f"\n  Yearly:")
yearly = {}
for t in trades:
    ei = t.get('entry_idx', 0)
    sym = t['symbol']
    if sym in data_dict and ei < len(data_dict[sym]):
        ts = data_dict[sym].index[ei]
        yr = str(ts.year)
    else:
        yr = 'unknown'
    if yr not in yearly:
        yearly[yr] = {'trades': 0, 'wins': 0, 'ret': 0}
    yearly[yr]['trades'] += 1
    if t.get('capital_return', 0) > 0:
        yearly[yr]['wins'] += 1
    yearly[yr]['ret'] += t.get('capital_return', 0)

for yr in sorted(yearly.keys()):
    d = yearly[yr]
    wr_y = d['wins'] / d['trades'] * 100 if d['trades'] > 0 else 0
    print(f"    {yr}: {d['trades']} trades, WR={wr_y:.1f}%, ret={d['ret']*100:+.2f}%")

# Also run HYPE alone for 1.2yr comparison
print(f"\n{'='*74}")
print(f"  HYPE ALONE (1.2yr, 2025-06 ~ 2026-08)")
print(f"{'='*74}")
START_H = '2025-06-01'
END_H = '2026-08-01'
conn = sqlite3.connect(DB_ALPHA)
ohlcv_h = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START_H}' AND ts < '{END_H}'", conn)
oi_h = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START_H}' AND ts < '{END_H}'", conn)
conn.close()

d6 = build_signal('HYPE', ohlcv_h, oi_h, lookback=24, threshold=20)
if d6 is not None:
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
    
    _, trades_h, _ = engine.run(d6, sig_gated)
    n_h = len(trades_h)
    wins_h = len([t for t in trades_h if t['net_return'] > 0])
    wr_h = wins_h / n_h * 100 if n_h > 0 else 0
    gp_h = sum(t['capital_return'] for t in trades_h if t['capital_return'] > 0)
    gl_h = abs(sum(t['capital_return'] for t in trades_h if t['capital_return'] <= 0))
    pf_h = gp_h / gl_h if gl_h > 0 else float('inf')
    
    print(f"  HYPE: {n_h} trades, WR={wr_h:.1f}%, PF={pf_h:.2f}")

print(f"\n{'='*74}")
print(f"  SUMMARY")
print(f"{'='*74}")
print(f"  ETH+ZEC 4.7yr futures gated: {n} trades, WR={wr:.1f}%, PF={pf:.2f}, Ret={ret_pct:+.1f}%")
if d6 is not None:
    print(f"  HYPE 1.2yr gated: {n_h} trades, WR={wr_h:.1f}%, PF={pf_h:.2f}")
print(f"  (Compare: HYPE+ZEC+ETH 2026-01~08 = 599 trades, 77.5% WR, PF 6.81)")
