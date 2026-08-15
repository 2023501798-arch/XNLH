"""
Backtest on d:/XNLH/shabi/alpha_os.db
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB = 'd:/XNLH/shabi/alpha_os.db'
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

print("=" * 80)
print("  回测 d:/XNLH/shabi/alpha_os.db")
print("=" * 80)

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None or len(d6) < 50:
        continue
    
    d6 = d6.dropna(subset=['chg'])
    
    eng = SLTPEngine(**ENGINE_PARAMS)
    stats, trades, _ = eng.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    
    print(f"\n[{sym}] 全量 ({d6.index[0].strftime('%Y-%m-%d')} ~ {d6.index[-1].strftime('%Y-%m-%d')}, {len(d6)} bars)")
    print(f"  Trades: {len(trades)} | WR: {stats.get('WR%', 0)}% | PF: {stats.get('PF', 0)} | Ret: {stats.get('TotalRet%', 0)}% | MDD: {stats.get('MDD%', 0)}%")
    
    # 2022-01 ~ 2025-05
    d6_sub = d6[(d6.index >= '2022-01-01') & (d6.index < '2025-06-01')]
    if len(d6_sub) > 30:
        eng_sub = SLTPEngine(**ENGINE_PARAMS)
        s_sub, t_sub, _ = eng_sub.run(d6_sub[['open', 'high', 'low', 'close']], d6_sub['signal'])
        print(f"  -> 2022-01 ~ 2025-05: {len(t_sub)} trades | WR: {s_sub.get('WR%', 0)}% | PF: {s_sub.get('PF', 0)} | Ret: {s_sub.get('TotalRet%', 0)}%")

conn.close()
