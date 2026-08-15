"""
Run test_oi_shift on 2022-01-01 ~ 2025-05-31
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine

DB_PATH = 'd:/XNLH/data/alpha_os.db'
from trading.strategy_config import UNIVERSE as SYMBOLS, WEIGHTS

V12_PARAMS = dict(
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

START = '2022-01-01'
END = '2025-05-31'

conn = sqlite3.connect(DB_PATH)
warmup = (pd.Timestamp(START) - pd.Timedelta(days=30)).strftime('%Y-%m-%d')
end_str = (pd.Timestamp(END) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
ohlcv = pd.read_sql_query(f"SELECT * FROM ohlcv_1h WHERE ts >= '{warmup}' AND ts < '{end_str}'", conn)
oi = pd.read_sql_query(f"SELECT * FROM open_interest WHERE ts >= '{warmup}' AND ts < '{end_str}'", conn)
conn.close()

print(f"\n==========================================================================")
print(f"  原始回测测试: {START} ~ {END} (2022-2025)")
print(f"==========================================================================")

engine = SLTPEngine(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    **V12_PARAMS
)

all_trades = []
for sym in ['ETH', 'BTC', 'ZEC']:
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None: continue
    d6 = d6[(d6.index >= START) & (d6.index <= END)]
    stats, trades, _ = engine.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
    all_trades.extend(trades)
    print(f"  {sym}: {len(trades)} trades, WR={stats.get('WR%',0)}%, PF={stats.get('PF',0)}, Ret={stats.get('TotalRet%',0)}%")

wins = len([t for t in all_trades if t.get('return', 0) > 0])
wr = wins / len(all_trades) * 100 if all_trades else 0
gp = sum(t.get('return', 0) for t in all_trades if t.get('return', 0) > 0)
gl = abs(sum(t.get('return', 0) for t in all_trades if t.get('return', 0) <= 0))
pf = gp / gl if gl else float('inf')

print(f"\n  Total trades: {len(all_trades)}")
print(f"  Overall Win Rate: {wr:.1f}% ({wins}W / {len(all_trades)-wins}L)")
print(f"  Overall PF: {pf:.2f}")
