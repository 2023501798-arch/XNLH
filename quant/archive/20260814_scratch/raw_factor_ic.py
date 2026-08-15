"""
Raw Factor IC & Forward Return Analysis (No Engine/No SLTP Interference)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

from trading.signal_builder import build_signal

DB = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB)

print("=" * 80)
print("  OI 因子原始统计特征与前向预测力 (IC / 前向收益 / 分位分析)")
print("  纯统计度量，不含任何止损/止盈/撮合假设")
print("=" * 80)

for sym in ['BTC', 'ETH', 'HYPE', 'ZEC']:
    ohlcv = pd.read_sql('SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    oi = pd.read_sql('SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(sym,))
    
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None or len(d6) < 50:
        print(f"[{sym}] 数据不足")
        continue
    
    d6['ret_fwd_1'] = d6['close'].shift(-1) / d6['close'] - 1  # 6H forward return
    d6['ret_fwd_2'] = d6['close'].shift(-2) / d6['close'] - 1  # 12H forward return
    d6['ret_fwd_4'] = d6['close'].shift(-4) / d6['close'] - 1  # 24H forward return
    
    # 1. Pearson & Spearman IC
    v1 = d6[['chg', 'ret_fwd_1']].dropna()
    v2 = d6[['chg', 'ret_fwd_2']].dropna()
    v4 = d6[['chg', 'ret_fwd_4']].dropna()
    
    ic_1, p_1 = stats.spearmanr(v1['chg'], v1['ret_fwd_1'])
    ic_2, p_2 = stats.spearmanr(v2['chg'], v2['ret_fwd_2'])
    ic_4, p_4 = stats.spearmanr(v4['chg'], v4['ret_fwd_4'])
    
    # 2. Top Quantile (Long Signal) vs Bottom Quantile (Short Signal)
    df_valid = d6.dropna(subset=['chg', 'ret_fwd_1', 'signal'])
    long_mask = df_valid['signal'] == 1
    short_mask = df_valid['signal'] == -1
    flat_mask = df_valid['signal'] == 0
    
    long_fwd_6h = df_valid.loc[long_mask, 'ret_fwd_1'].mean() * 100
    short_fwd_6h = df_valid.loc[short_mask, 'ret_fwd_1'].mean() * 100
    
    long_fwd_24h = df_valid.loc[long_mask, 'ret_fwd_4'].mean() * 100
    short_fwd_24h = df_valid.loc[short_mask, 'ret_fwd_4'].mean() * 100
    
    # Direction accuracy: Long gives > 0, Short gives < 0
    long_acc = (df_valid.loc[long_mask, 'ret_fwd_1'] > 0).mean() * 100
    short_acc = (df_valid.loc[short_mask, 'ret_fwd_1'] < 0).mean() * 100
    
    print(f"\n[{sym}] 数据周期: {df_valid.index[0].strftime('%Y-%m-%d')} ~ {df_valid.index[-1].strftime('%Y-%m-%d')} ({len(df_valid)} bars)")
    print(f"  Spearman IC (Rank IC):")
    print(f"    6H  Rank IC: {ic_1:+.4f} (p-value: {p_1:.2e})")
    print(f"    12H Rank IC: {ic_2:+.4f} (p-value: {p_2:.2e})")
    print(f"    24H Rank IC: {ic_4:+.4f} (p-value: {p_4:.2e})")
    print(f"  信号前向收益与方向准确率 (基于实际收盘价，无滑点手续费):")
    print(f"    多头信号 (LONG, N={long_mask.sum()}):  6H前向收益={long_fwd_6h:+.3f}%, 24H={long_fwd_24h:+.3f}%, 准确率={long_acc:.1f}%")
    print(f"    空头信号 (SHORT, N={short_mask.sum()}): 6H前向收益={short_fwd_6h:+.3f}%, 24H={short_fwd_24h:+.3f}%, 准确率={short_acc:.1f}%")
    print(f"    多空利差 (Long - Short) 6H: {long_fwd_6h - short_fwd_6h:+.3f}%, 24H: {long_fwd_24h - short_fwd_24h:+.3f}%")

conn.close()
