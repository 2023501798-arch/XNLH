"""
BTC & ETH 标准回测 — 用户 DB (d:/XNLH/data/alpha_os.db)
100% 复刻 run_all.py 逻辑 + 用户 DB
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_USER = 'd:/XNLH/data/alpha_os.db'
DB_QUANT = 'd:/XNLH/quant/data/alpha_os.db'

def make_d6(ohlcv_raw, oi_raw, coin):
    d6 = build_signal(coin, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None or d6.empty:
        return pd.DataFrame(), 0
    gaps = d6.index.to_series().diff() > pd.Timedelta(hours=6)
    gap_masked = int(gaps.sum())
    sig = d6['signal'].copy()
    sig[gaps.values] = 0
    d6['signal'] = sig.astype(int)
    return d6, gap_masked

def make_engine():
    return SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        pos_size=0.33,
        fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0005, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001,
        max_hold_hours=24, bar_hours=6,
        bars_per_year=1460, leverage=1.0,
    )

def run_one(sym, d6, label):
    engine = make_engine()
    ohlcv = d6[['open', 'high', 'low', 'close']]
    stats, trades, equity = engine.run(ohlcv, d6['signal'])
    n = len(trades)
    n_sig = int(d6['signal'].ne(0).sum())
    print(f"    {label}: {len(d6)} bars, {n_sig} 信号, {n} 笔交易")
    print(f"      WR={stats.get('WR%',0)}%, PF={stats.get('PF',0)}, Sharpe={stats.get('Sharpe',0)}")
    print(f"      AnnRet={stats.get('AnnRet%',0)}%, TotalRet={stats.get('TotalRet%',0)}%, MDD={stats.get('MDD%',0)}%")
    return stats

print("=" * 80)
print("  对比两个 DB 在相同引擎/相同参数下的回测结果")
print("=" * 80)

for db_path, db_label in [(DB_USER, "用户DB (d:/XNLH/data/)"), (DB_QUANT, "Quant DB (d:/XNLH/quant/data/)")]:
    print(f"\n{'─'*80}")
    print(f"  █ {db_label}")
    print(f"{'─'*80}")
    
    conn = sqlite3.connect(db_path)
    ohlcv = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h ORDER BY ts ASC", conn)
    oi = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest ORDER BY ts ASC", conn)
    conn.close()
    
    for sym in ['BTC', 'ETH']:
        d6, gaps = make_d6(ohlcv[ohlcv['symbol']==sym].copy(), oi[oi['symbol']==sym].copy(), sym)
        if d6.empty:
            print(f"  [{sym}]: 无数据")
            continue
        
        print(f"\n  [{sym}] (缺口屏蔽: {gaps})")
        
        # 长周期
        d6_long = d6[(d6.index >= '2022-01-01') & (d6.index < '2025-06-01')]
        if len(d6_long) > 30:
            run_one(sym, d6_long, "2022-01 ~ 2025-05")
        
        # 标准窗口
        d6_std = d6[(d6.index >= '2024-06-01') & (d6.index < '2025-06-01')]
        if len(d6_std) > 30:
            run_one(sym, d6_std, "2024-06 ~ 2025-05")

print(f"\n{'='*80}")
print("  DONE")
