"""
Deep Factor Mechanism Analysis:
Why did oiv_chg_6h fail in 2022-2025 despite big market trends?
Hypothesis:
1. In bull markets (2025-2026): OI surge = Longs FOMO in -> Price Rises (Signal 1 = Profitable)
2. In bear markets (2022-2024): OI surge = Shorts Aggressively Pile In -> Price Crashes!
   Since Signal 1 = LONG, buying on an OI surge in 2022 meant BUYING INTO A SHORT ATTACK!
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np

from trading.signal_builder import build_signal

DB_PATH = 'd:/XNLH/data/alpha_os.db'
conn = sqlite3.connect(DB_PATH)

ohlcv = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h ORDER BY ts", conn)
oi = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest ORDER BY ts", conn)
conn.close()

print("=" * 95)
print("  【深度因子机理剖析】为什么 2022-2025 熊市大趋势里 oiv_chg_6h 会失效？")
print("=" * 95)

for sym in ['BTC', 'ETH']:
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None: continue
    d6 = d6.dropna(subset=['chg'])
    
    # Calculate forward 6h, 12h, 24h returns
    d6['fwd_ret_6h'] = d6['close'].shift(-1) / d6['close'] - 1
    d6['fwd_ret_12h'] = d6['close'].shift(-2) / d6['close'] - 1
    d6['fwd_ret_24h'] = d6['close'].shift(-4) / d6['close'] - 1
    
    # Calculate price change on the same bar
    d6['bar_ret'] = d6['close'] / d6['open'] - 1
    
    d6['year'] = d6.index.year
    
    print(f"\n───────────────────────────────────────────────────────────────────────────────")
    print(f"  █ 标的: {sym} (因子行为与未来收益对应剖析)")
    print(f"───────────────────────────────────────────────────────────────────────────────")
    
    for period_label, years in [('2022 深度熊市 (暴跌年份)', [2022]), 
                                ('2023 震荡修复 (修复年份)', [2023]), 
                                ('2024 ETF 启动 (牛初年份)', [2024]), 
                                ('2025 动量牛市 (主升年份)', [2025]), 
                                ('2026 延续牛市 (主升年份)', [2026])]:
        sub = d6[d6['year'].isin(years)]
        if sub.empty: continue
        
        # When Signal == 1 (OI Surge -> We Go LONG)
        longs = sub[sub['signal'] == 1]
        long_win_6h = (longs['fwd_ret_6h'] > 0).mean() * 100 if len(longs) else 0
        long_avg_ret_6h = longs['fwd_ret_6h'].mean() * 100 if len(longs) else 0
        long_avg_ret_24h = longs['fwd_ret_24h'].mean() * 100 if len(longs) else 0
        
        # When Signal == -1 (OI Drop -> We Go SHORT)
        shorts = sub[sub['signal'] == -1]
        short_win_6h = (shorts['fwd_ret_6h'] < 0).mean() * 100 if len(shorts) else 0
        short_avg_ret_6h = -shorts['fwd_ret_6h'].mean() * 100 if len(shorts) else 0
        short_avg_ret_24h = -shorts['fwd_ret_24h'].mean() * 100 if len(shorts) else 0
        
        # Correlation between OI Change and Price Change
        corr_same = sub['chg'].corr(sub['bar_ret'])
        corr_fwd = sub['chg'].corr(sub['fwd_ret_6h'])
        
        print(f"\n  [{period_label}] (样本数: {len(sub)} bars):")
        print(f"    • OI 变化与当根价格涨跌相关性 : {corr_same:+.3f}")
        print(f"    • OI 变化与未来 6H 涨跌预测IC : {corr_fwd:+.3f}")
        print(f"    • 多头信号 (OI激增做多 {len(longs):>3}次) -> 未来6H胜率: {long_win_6h:>5.1f}% | 6H均收益: {long_avg_ret_6h:>+6.2f}% | 24H均收益: {long_avg_ret_24h:>+6.2f}%")
        print(f"    • 空头信号 (OI锐减做空 {len(shorts):>3}次) -> 未来6H胜率: {short_win_6h:>5.1f}% | 6H均收益: {short_avg_ret_6h:>+6.2f}% | 24H均收益: {short_avg_ret_24h:>+6.2f}%")

print("\n" + "=" * 95)
