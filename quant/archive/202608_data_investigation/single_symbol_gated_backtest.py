#!/usr/bin/env python3
"""
单标的门控回测 — BTC/ETH/ZEC 各自从最早数据开始
RegimeGate 门控，SLTPEngine，看信号到底能不能盈利
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3
import pandas as pd, numpy as np
from scipy.stats import spearmanr
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB = 'd:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

V18 = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

engine = SLTPEngine(**V18)

SYMBOLS = ['BTC', 'ETH', 'ZEC']

print("=" * 85)
print("  SINGLE-SYMBOL GATED BACKTEST (RegimeGate, full history)")
print("  Factor: oiv_chg_6h, Gate: IC>0.10 AND activity>=1.452%")
print("=" * 85)

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        print(f"\n{sym}: No data")
        continue
    d6 = d6.copy()
    
    # IC + activity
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
    
    # Gate
    sig_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                sig_gated.iloc[i] = 0
    
    n_raw = int(d6['signal'].ne(0).sum())
    n_gated = int(sig_gated.ne(0).sum())
    
    # Run
    stats, trades, equity = engine.run(d6, sig_gated)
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
    mdd = stats.get('MDD%', 0)
    
    range_str = f"{d6.index[0].strftime('%Y-%m-%d')} -> {d6.index[-1].strftime('%Y-%m-%d')}"
    print(f"\n{'='*85}")
    print(f"  {sym}: {range_str} ({len(d6)} bars)")
    print(f"  Raw signals: {n_raw} -> Gated: {n_gated} ({n_gated/max(n_raw,1)*100:.1f}% pass)")
    print(f"  Trades: {n} ({wins}W / {n-wins}L)")
    print(f"  Win Rate: {wr:.1f}%")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Total Return: {ret:+.1f}%")
    print(f"  MDD: {mdd:.1f}%")
    
    # Yearly
    yearly = {}
    for t in trades:
        ei = t['entry_idx']
        if ei < len(d6):
            ts = d6.index[ei]
            yr = str(ts.year)
        else:
            yr = '?'
        if yr not in yearly:
            yearly[yr] = {'n':0, 'w':0, 'ret':0}
        yearly[yr]['n'] += 1
        if t['net_return'] > 0:
            yearly[yr]['w'] += 1
        yearly[yr]['ret'] += t['capital_return']
    
    print(f"  Yearly:")
    print(f"    {'Year':<6} {'Trades':>7} {'WR':>6} {'PF':>6} {'Return%':>10}")
    print(f"    " + "-" * 40)
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        wr_y = d['w']/d['n']*100 if d['n'] > 0 else 0
        # PF per year
        yr_trades = [t for t in trades if t['entry_idx'] < len(d6) and str(d6.index[t['entry_idx']].year) == yr]
        gp_y = sum(t['capital_return'] for t in yr_trades if t['capital_return'] > 0)
        gl_y = abs(sum(t['capital_return'] for t in yr_trades if t['capital_return'] <= 0))
        pf_y = gp_y / gl_y if gl_y > 0 else float('inf')
        print(f"    {yr:<6} {d['n']:>7} {wr_y:>5.1f}% {pf_y:>6.2f} {d['ret']*100:>+9.1f}%")

print(f"\n{'='*85}")
print("  DONE.")
