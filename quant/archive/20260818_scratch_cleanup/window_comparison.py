"""
窗口对比验证 — 07-01~08-14 vs 全量, 确认差异来源
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_dual_mode_opening_signal

conn = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
mu_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='MU'", conn)
soxl_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SOXL'", conn)
sndk_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SNDK'", conn)
spcx_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='SPCX'", conn)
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

def run_backtest(sym, raw, start_filter=None, end_filter=None):
    df = build_dual_mode_opening_signal(sym, raw, **FROZEN_SIG)
    if df is None or df.empty:
        return None
    df = df.set_index('ts').sort_index()
    if start_filter:
        df = df[df.index >= pd.Timestamp(start_filter, tz='UTC')]
    if end_filter:
        df = df[df.index <= pd.Timestamp(end_filter, tz='UTC')]
    if len(df) < 50:
        return None
    engine = SLTPEngine(**FROZEN_ENGINE)
    stats, trades, equity = engine.run(df, df['signal'].astype(int), sl_prices=df['sl_price'])
    bh = (df['close'].iloc[-1] / df['close'].iloc[0] - 1) * 100
    return {
        'trades': stats['Trades'], 'wr': stats['WR%'], 'pf': stats['PF'],
        'ret': stats['TotalRet%'], 'mdd': stats['MDD%'], 'sharpe': stats['Sharpe'],
        'bh': bh, 'bars': len(df),
        'exit_types': stats.get('ExitTypes', {}),
    }

# ============================================================
# 两个窗口对比
# ============================================================
WINDOWS = [
    ('07-01~08-14 (对方窗口)', '2026-07-01', '2026-08-14 23:59'),
    ('全量 (我的窗口)', None, None),
]

for sym, raw in [('SNDK', sndk_raw), ('SPCX', spcx_raw), ('MU', mu_raw), ('SOXL', soxl_raw)]:
    print(f"\n{'='*70}")
    print(f"  {sym}")
    print(f"{'='*70}")
    for label, start, end in WINDOWS:
        r = run_backtest(sym, raw, start, end)
        if r:
            print(f"  {label:30s}  bars={r['bars']:>5}  trades={r['trades']:>3}  WR={r['wr']:>5.1f}%  PF={r['pf']:>5.2f}  Ret={r['ret']:>+7.2f}%  MDD={r['mdd']:>7.2f}%  B&H={r['bh']:>+7.2f}%")
            print(f"    ExitTypes: {r['exit_types']}")
        else:
            print(f"  {label:30s}  NO DATA")
