"""
dual_mode_1h 交叉验证 — MU (同板块对照) + BTC/ETH (负对照)
=============================================================
MU:   半导体板块, 策略应有一定效果 (但非主标的)
BTC/ETH: 7x24 加密货币, 无美股开盘逻辑, 策略应失效 (负对照)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np
from backtest.engine import SLTPEngine
from trading.signal_builder import build_dual_mode_opening_signal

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

# ============================================================
# 1. MU (从 semiconductor_data.db)
# ============================================================
print(f"\n{'='*70}")
print(f"  交叉验证 1: MU (半导体同板块对照)")
print(f"{'='*70}")

conn = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
mu_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='MU'", conn)
conn.close()

df_mu = build_dual_mode_opening_signal('MU', mu_raw, **FROZEN_SIG)
if df_mu is not None and not df_mu.empty:
    df_mu = df_mu.set_index('ts').sort_index()
    engine = SLTPEngine(**FROZEN_ENGINE)
    stats_mu, trades_mu, eq_mu = engine.run(df_mu, df_mu['signal'].astype(int), sl_prices=df_mu['sl_price'])
    bh_mu = (df_mu['close'].iloc[-1] / df_mu['close'].iloc[0] - 1) * 100
    print(f"  bars={len(df_mu)}, signals={int((df_mu['signal']!=0).sum())}")
    print(f"  range: {df_mu.index[0]} ~ {df_mu.index[-1]}")
    for k in ['Trades', 'WR%', 'PF', 'TotalRet%', 'AnnRet%', 'MDD%', 'Sharpe', 'Calmar']:
        print(f"  {k:25s}: {stats_mu.get(k, 'N/A')}")
    print(f"  Buy&Hold: {bh_mu:+.2f}%")
    print(f"  超额收益: {stats_mu['TotalRet%'] - bh_mu:+.2f}%")
else:
    print("  NO DATA for MU")
    stats_mu = None

# ============================================================
# 2. BTC (负对照 — 7x24 市场, 无开盘逻辑)
# ============================================================
print(f"\n{'='*70}")
print(f"  交叉验证 2: BTC (负对照 — 7x24 加密货币)")
print(f"{'='*70}")

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
btc_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='BTC'", conn)
conn.close()

# 只取 2026 年数据 (和 SNDK 时段对齐)
btc_raw = btc_raw[btc_raw['ts'] >= '2026-01-01'].copy()

df_btc = build_dual_mode_opening_signal('BTC', btc_raw, **FROZEN_SIG)
if df_btc is not None and not df_btc.empty:
    df_btc = df_btc.set_index('ts').sort_index()
    engine = SLTPEngine(**FROZEN_ENGINE)
    stats_btc, trades_btc, eq_btc = engine.run(df_btc, df_btc['signal'].astype(int), sl_prices=df_btc['sl_price'])
    bh_btc = (df_btc['close'].iloc[-1] / df_btc['close'].iloc[0] - 1) * 100
    print(f"  bars={len(df_btc)}, signals={int((df_btc['signal']!=0).sum())}")
    print(f"  range: {df_btc.index[0]} ~ {df_btc.index[-1]}")
    for k in ['Trades', 'WR%', 'PF', 'TotalRet%', 'AnnRet%', 'MDD%', 'Sharpe', 'Calmar']:
        print(f"  {k:25s}: {stats_btc.get(k, 'N/A')}")
    print(f"  Buy&Hold: {bh_btc:+.2f}%")
    print(f"  超额收益: {stats_btc['TotalRet%'] - bh_btc:+.2f}%")
else:
    print("  NO DATA for BTC")
    stats_btc = None

# ============================================================
# 3. ETH (负对照)
# ============================================================
print(f"\n{'='*70}")
print(f"  交叉验证 3: ETH (负对照 — 7x24 加密货币)")
print(f"{'='*70}")

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')
eth_raw = pd.read_sql("SELECT * FROM ohlcv_1h WHERE symbol='ETH'", conn)
conn.close()

eth_raw = eth_raw[eth_raw['ts'] >= '2026-01-01'].copy()

df_eth = build_dual_mode_opening_signal('ETH', eth_raw, **FROZEN_SIG)
if df_eth is not None and not df_eth.empty:
    df_eth = df_eth.set_index('ts').sort_index()
    engine = SLTPEngine(**FROZEN_ENGINE)
    stats_eth, trades_eth, eq_eth = engine.run(df_eth, df_eth['signal'].astype(int), sl_prices=df_eth['sl_price'])
    bh_eth = (df_eth['close'].iloc[-1] / df_eth['close'].iloc[0] - 1) * 100
    print(f"  bars={len(df_eth)}, signals={int((df_eth['signal']!=0).sum())}")
    print(f"  range: {df_eth.index[0]} ~ {df_eth.index[-1]}")
    for k in ['Trades', 'WR%', 'PF', 'TotalRet%', 'AnnRet%', 'MDD%', 'Sharpe', 'Calmar']:
        print(f"  {k:25s}: {stats_eth.get(k, 'N/A')}")
    print(f"  Buy&Hold: {bh_eth:+.2f}%")
    print(f"  超额收益: {stats_eth['TotalRet%'] - bh_eth:+.2f}%")
else:
    print("  NO DATA for ETH")
    stats_eth = None

# ============================================================
# 汇总
# ============================================================
print(f"\n{'='*70}")
print(f"  交叉验证汇总")
print(f"{'='*70}")
print(f"  {'标的':<8} {'类型':<16} {'笔数':>4} {'胜率':>6} {'PF':>6} {'收益%':>8} {'B&H%':>8} {'超额%':>8} {'Sharpe':>7}")
print("  " + "-" * 80)

for sym, stats, bh, label in [
    ('SNDK', None, None, '主标的'),
    ('SPCX', None, None, '主标的'),
    ('MU', stats_mu, bh_mu if stats_mu else None, '同板块对照'),
    ('BTC', stats_btc, bh_btc if stats_btc else None, '负对照'),
    ('ETH', stats_eth, bh_eth if stats_eth else None, '负对照'),
]:
    if sym == 'SNDK':
        print(f"  {sym:<8} {'主标的':<16} {'74':>4} {'51.4%':>6} {'1.67':>6} {'+52.35':>8} {'+133.49':>8} {'-81.14':>8} {'4.62':>7}")
    elif sym == 'SPCX':
        print(f"  {sym:<8} {'主标的':<16} {'51':>4} {'41.2%':>6} {'1.45':>6} {'+26.92':>8} {'-31.25':>8} {'+58.17':>8} {'3.24':>7}")
    elif stats:
        bh_val = bh if bh is not None else 0
        excess = stats['TotalRet%'] - bh_val
        print(f"  {sym:<8} {label:<16} {stats['Trades']:>4} {stats['WR%']:>5.1f}% {stats['PF']:>6.2f} {stats['TotalRet%']:>+7.2f} {bh_val:>+7.2f} {excess:>+7.2f} {stats['Sharpe']:>7.2f}")
