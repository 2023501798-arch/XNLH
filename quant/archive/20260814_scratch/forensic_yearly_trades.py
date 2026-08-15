"""
Forensic Trade-by-Trade Inspection: 2022 Bear vs 2025 Bull
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

print("=" * 90)
print("  深度剖析: 2022年交易 vs 2025年交易 到底发生了什么？")
print("=" * 90)

for sym in ['BTC', 'ETH']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    d6 = d6.dropna(subset=['chg'])
    
    eng = SLTPEngine(**ENGINE_PARAMS)
    stats, trades, _ = eng.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    
    df_trades = pd.DataFrame(trades)
    df_trades['entry_time'] = [d6.index[t['entry_idx']] if t['entry_idx'] < len(d6) else None for t in trades]
    df_trades['exit_time'] = [d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else None for t in trades]
    df_trades['year'] = df_trades['entry_time'].dt.year
    
    print(f"\n【标的: {sym}】")
    for yr in sorted(df_trades['year'].unique()):
        sub = df_trades[df_trades['year'] == yr]
        n = len(sub)
        w = (sub['return'] > 0).sum()
        wr = w / n * 100 if n else 0
        
        # Breakdown of exit types
        exits = sub['exit_type'].value_counts().to_dict()
        
        # Average holding bars and return
        avg_ret = sub['return'].mean() * 100
        avg_win = sub[sub['return'] > 0]['return'].mean() * 100 if w else 0
        avg_loss = sub[sub['return'] <= 0]['return'].mean() * 100 if (n-w) else 0
        
        # Capital expectation
        gp = sub[sub['return'] > 0]['return'].sum()
        gl = abs(sub[sub['return'] <= 0]['return'].sum())
        pf = gp / gl if gl else float('inf')
        
        print(f"  {yr} 年: {n:>4} 笔交易 | 胜率: {wr:>5.1f}% | PF: {pf:>5.2f} | 均盈: {avg_win:>+5.2f}% | 均亏: {avg_loss:>5.2f}% | 均单收益: {avg_ret:>+5.2f}%")
        print(f"       出场类型: {exits}")

conn.close()
