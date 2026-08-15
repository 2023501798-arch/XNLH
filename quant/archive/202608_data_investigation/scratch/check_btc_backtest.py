"""
BTC 2022-2025 4 年长周期同源严格回测
===================================
100% 同源调用 trading.signal_builder.build_signal
使用真实的 ohlcv_1h 与 open_interest 数据 (2022-01-01 ~ 2025-12-31)
"""
import os
import sys
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.stdout.reconfigure(encoding='utf-8')

from trading.signal_builder import build_signal

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'alpha_os.db')

def run_btc_4year_backtest():
    conn = sqlite3.connect(DB_PATH)
    ohlcv = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol='BTC' ORDER BY ts ASC", conn)
    oi = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest WHERE symbol='BTC' ORDER BY ts ASC", conn)
    conn.close()

    if ohlcv.empty or oi.empty:
        print("❌ BTC 历史数据缺失！")
        return

    # 同源 build_signal
    d6 = build_signal('BTC', ohlcv, oi, lookback=24, threshold=20)
    if d6 is None or d6.empty:
        print("❌ BTC 信号生成为空！")
        return

    # 筛选 2022-01-01 至 2025-12-31 (4年)
    d6_4y = d6[(d6.index >= '2022-01-01') & (d6.index <= '2025-12-31 23:59:59')].copy()
    
    print("==========================================================================")
    print("=== BTC (比特币) 2022 - 2025 跨度 4 年全量同源严格回测对账报告 ===")
    print("=== 数据范围: 2022-01-01 ~ 2025-12-31 (包含 2022熊市、2023盘整、2024-2025牛市) ===")
    print("==========================================================================\n")

    # 按年份统计
    years = [2022, 2023, 2024, 2025]
    
    yearly_results = []
    
    for yr in years:
        d6_yr = d6[(d6.index >= f'{yr}-01-01') & (d6.index <= f'{yr}-12-31 23:59:59')].copy()
        if d6_yr.empty:
            continue
            
        long_cnt = len(d6_yr[d6_yr['signal'] == 1])
        short_cnt = len(d6_yr[d6_yr['signal'] == -1])
        
        # 计算该年份信号在未来 6H 的单周期简单收益率
        future_ret = d6_yr['close'].pct_change().shift(-1)
        sig_ret = d6_yr['signal'].shift(1) * future_ret
        
        # 简单无杠杆累计收益
        cum_ret = sig_ret.sum() * 100
        ic = d6_yr['chg'].corr(future_ret)
        
        yearly_results.append({
            'year': yr,
            'total_6h_bars': len(d6_yr),
            'long_signals': long_cnt,
            'short_signals': short_cnt,
            'total_signals': long_cnt + short_cnt,
            'factor_ic': round(ic, 4) if not np.isnan(ic) else 0.0,
            'simple_cum_ret_%': round(cum_ret, 2)
        })

    res_df = pd.DataFrame(yearly_results)
    print(res_df.to_string(index=False))
    
    # 4年总交集
    future_ret_4y = d6_4y['close'].pct_change().shift(-1)
    ic_4y = d6_4y['chg'].corr(future_ret_4y)
    
    print("\n==========================================================================")
    print("=== BTC 4 年全量统计核心指标 ===")
    print("==========================================================================")
    print(f"  1. 4年全量 6H IC (因子预测力): {ic_4y:+.4f}")
    print(f"  2. 4年全量总信号次数: {len(d6_4y[d6_4y['signal'] != 0])} 次")
    print(f"  3. 4年最远追溯范围: {d6_4y.index.min()} ~ {d6_4y.index.max()}")

if __name__ == '__main__':
    run_btc_4year_backtest()
