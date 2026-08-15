"""
Run the exact falsify_oiv_strategy logic on d:/XNLH/data/alpha_os.db
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB = 'd:/XNLH/data/alpha_os.db'

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

conn = sqlite3.connect(DB)

print("=" * 80)
print(f"  在 d:/XNLH/data/alpha_os.db 上执行 falsify_oiv_strategy 核心回测")
print("=" * 80)

for sym in ['HYPE', 'ZEC', 'ETH', 'BTC']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None or len(d6) < 30:
        print(f"[{sym}] 数据不足")
        continue
    
    d6 = d6.dropna(subset=['chg'])
    sig = d6['signal'].astype(int)
    
    eng = SLTPEngine(**ENGINE_PARAMS)
    stats, trades, eq = eng.run(d6[['open', 'high', 'low', 'close']], sig)
    
    print(f"\n[{sym}] 全量回测 ({d6.index[0].strftime('%Y-%m-%d')} ~ {d6.index[-1].strftime('%Y-%m-%d')}, {len(d6)} bars)")
    print(f"  信号数: LONG={(sig==1).sum()}, SHORT={(sig==-1).sum()}, FLAT={(sig==0).sum()}")
    print(f"  交易数: {len(trades)}")
    print(f"  胜率 WR: {stats.get('WR%', 0)}%")
    print(f"  PF: {stats.get('PF', 0)}")
    print(f"  Sharpe: {stats.get('Sharpe', 0)}")
    print(f"  TotalRet: {stats.get('TotalRet%', 0)}%")
    print(f"  MDD: {stats.get('MDD%', 0)}%")
    print(f"  ExitTypes: {stats.get('ExitTypes', {})}")
    
    # 2025-06 之后 (实盘窗口)
    d6_2025 = d6[d6.index >= '2025-06-01']
    if len(d6_2025) > 30:
        eng_2025 = SLTPEngine(**ENGINE_PARAMS)
        s25, t25, eq25 = eng_2025.run(d6_2025[['open', 'high', 'low', 'close']], d6_2025['signal'])
        print(f"  -> 2025-06 之后窗口 (近14个月): {len(t25)} trades | WR={s25.get('WR%',0)}% | PF={s25.get('PF',0)} | Ret={s25.get('TotalRet%',0)}% | MDD={s25.get('MDD%',0)}%")

conn.close()
