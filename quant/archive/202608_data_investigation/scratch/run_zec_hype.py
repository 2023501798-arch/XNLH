import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr
import sys
sys.path.insert(0, 'd:/XNLH/quant')

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

conn = sqlite3.connect('d:/XNLH/quant/data/alpha_os.db')
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

print("=" * 80)
print("  YEARLY BACKTEST & IC BREAKDOWN (ZEC & HYPE)")
print("=" * 80)

for sym in ['ZEC', 'HYPE']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['year'] = d6.index.year
    
    # 7D IC
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    d6['ic_7d'] = ic_7d
    
    # Raw backtest
    _, trades_raw, eq_raw = engine.run(d6, d6['signal'])
    
    # Gated backtest (IC > 0.10 & activity >= 0.01452)
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    sig_gated = d6['signal'].copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic_val = d6['ic_7d'].iloc[i]
            act_val = d6['activity'].iloc[i]
            if np.isnan(ic_val) or np.isnan(act_val) or not (ic_val > 0.10 and act_val >= 0.014516):
                sig_gated.iloc[i] = 0
    
    _, trades_gated, _ = engine.run(d6, sig_gated)
    
    # Group trades by year
    print(f"\n--- {sym} ---")
    print(f"{'Year':<6} | {'Raw Trades':<10} {'Raw WR':<8} {'Raw Ret%':<10} | {'Gated Trades':<12} {'Gated WR':<10} {'Gated Ret%':<12} | {'Avg IC':<8}")
    print("-" * 85)
    
    for yr in sorted(d6['year'].unique()):
        t_raw_yr = [t for t in trades_raw if d6.index[t['entry_idx']].year == yr]
        t_gate_yr = [t for t in trades_gated if d6.index[t['entry_idx']].year == yr]
        
        wr_raw = len([t for t in t_raw_yr if t['net_return'] > 0]) / len(t_raw_yr) * 100 if t_raw_yr else 0
        ret_raw = sum(t['capital_return'] for t in t_raw_yr) * 100
        
        wr_gate = len([t for t in t_gate_yr if t['net_return'] > 0]) / len(t_gate_yr) * 100 if t_gate_yr else 0
        ret_gate = sum(t['capital_return'] for t in t_gate_yr) * 100
        
        sub_d6 = d6[d6['year'] == yr]
        avg_ic = sub_d6['ic_7d'].mean()
        
        print(f"{yr:<6} | {len(t_raw_yr):<10} {wr_raw:>6.1f}%  {ret_raw:>+8.1f}%  | {len(t_gate_yr):<12} {wr_gate:>8.1f}%  {ret_gate:>+10.1f}%  | {avg_ic:>+7.3f}")

