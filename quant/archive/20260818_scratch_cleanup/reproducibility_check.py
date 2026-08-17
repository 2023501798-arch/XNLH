"""
可复现性验证 — 同样的参数跑两遍，确认结果完全一致
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_dual_mode_opening_signal

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
conn.close()

FROZEN_SIG = dict(hold_hours=3, wick_threshold=0.38, body_threshold=0.55)
FROZEN_ENGINE = dict(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.99,
    pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold=3, bar_hours=1.0, bars_per_year=8760,
    reentry_block=True
)

for run in [1, 2]:
    print(f"\n--- Run {run} ---")
    for sym in ['SNDK', 'SPCX']:
        df = build_dual_mode_opening_signal(sym, ohlcv_raw, **FROZEN_SIG)
        df = df.set_index('ts').sort_index()
        engine = SLTPEngine(**FROZEN_ENGINE)
        stats, trades, equity = engine.run(df, df['signal'].astype(int), sl_prices=df['sl_price'])
        print(f"  {sym}: trades={stats['Trades']} wr={stats['WR%']} pf={stats['PF']} ret={stats['TotalRet%']} mdd={stats['MDD%']} sharpe={stats['Sharpe']}")
        # 检查信号本身
        sig = df['signal'].astype(int)
        print(f"    signals: L={int((sig==1).sum())} S={int((sig==-1).sum())} total={int((sig!=0).sum())}")
        # 检查前5笔交易的关键字段
        for i, t in enumerate(trades[:3]):
            print(f"    trade[{i}]: dir={t['direction']} entry_idx={t['entry_idx']} exit_idx={t['exit_idx']} exit_type={t['exit_type']} ret={t['capital_return']:.6f}")
