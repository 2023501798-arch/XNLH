"""
Compare Bull Market (2025-06 ~ 2026-08) vs Bear Market (2022-01 ~ 2025-05) across ALL symbols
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

print("=" * 85)
print("  同一套因子、同一套引擎在【不同市场周期】下的巨大差异拆解")
print("=" * 85)

for sym in ['HYPE', 'ETH', 'BTC', 'ZEC']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None: continue
    d6 = d6.dropna(subset=['chg'])
    
    # Period 1: 2022-2025 Bear/Deleveraging
    d6_bear = d6[(d6.index >= '2022-01-01') & (d6.index < '2025-06-01')]
    # Period 2: 2025-2026 Momentum/Bull
    d6_bull = d6[d6.index >= '2025-06-01']
    
    print(f"\n【标的: {sym}】")
    if len(d6_bear) > 50:
        eng = SLTPEngine(**ENGINE_PARAMS)
        s, t, _ = eng.run(d6_bear[['open', 'high', 'low', 'close']], d6_bear['signal'])
        print(f"  1. 熊市/去杠杆期 (2022-01 ~ 2025-05): 交易 {len(t):>4} 笔 | 胜率: {s.get('WR%',0):>5.1f}% | PF: {s.get('PF',0):>4.2f} | 收益: {s.get('TotalRet%',0):>+7.1f}% (因子失效/磨损期)")
    else:
        print(f"  1. 熊市/去杠杆期 (2022-01 ~ 2025-05): 无历史数据 (HYPE 于 2025 年新上市)")
        
    if len(d6_bull) > 50:
        eng = SLTPEngine(**ENGINE_PARAMS)
        s, t, _ = eng.run(d6_bull[['open', 'high', 'low', 'close']], d6_bull['signal'])
        print(f"  2. 动量爆发期   (2025-06 ~ 2026-08): 交易 {len(t):>4} 笔 | 胜率: {s.get('WR%',0):>5.1f}% | PF: {s.get('PF',0):>4.2f} | 收益: {s.get('TotalRet%',0):>+7.1f}% (因子强有效/暴利期)")

conn.close()
