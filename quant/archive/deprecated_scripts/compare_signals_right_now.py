import sys
sys.path.insert(0, '/opt/xnlh')

import sqlite3
import pandas as pd
import numpy as np

def compare_signals():
    print("==================================================")
    print("      实盘信号 vs 回测引擎信号 1对1 精确对比      ")
    print("==================================================")

    # 1. 连数据库
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    # 查实盘记录的最新 10 笔信号
    df_live_sig = pd.read_sql('SELECT ts, symbol, direction, score, reason FROM signals ORDER BY rowid DESC LIMIT 15', conn_log)
    print("\n--- 线上数据库 `signals` 表最近信号记录 ---")
    print(df_live_sig.to_string())

    # 2. 跑标准回测逻辑对齐检查
    print("\n--- 回测引擎对齐核对 (过去 48 小时每个 6H 节点) ---")

    symbols = ['BTC', 'HYPE', 'ZEC']
    for sym in symbols:
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        oi['ts'] = pd.to_datetime(oi['ts'])
        oi = oi.set_index('ts')

        price = pd.read_sql('SELECT ts, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts', conn_os, params=(sym,))
        price['ts'] = pd.to_datetime(price['ts'])
        price = price.set_index('ts')

        merged = oi.join(price, how='inner').dropna()
        merged_6h = merged.resample('6h').agg({
            'oi_value': 'last', 'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'
        }).dropna()
        merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
        factor = merged_6h['factor'].dropna()

        LOOKBACK = 24
        THRESHOLD = 20

        print(f"\n================ [{sym}] 节点细节拆解 ================")
        # 遍历过去 5 个 6H 节点
        for idx in range(len(factor) - 5, len(factor)):
            ts = factor.index[idx]
            current = factor.iloc[idx]
            window = factor.iloc[idx - LOOKBACK:idx]
            p_high = np.percentile(window, 80)
            p_low = np.percentile(window, 20)

            sig = 'LONG' if current >= p_high else ('SHORT' if current <= p_low else 'FLAT')

            # 转换为北京时间
            ts_cst = ts + pd.Timedelta(hours=8)
            print(f"时间(UTC): {ts} | 北京时间: {ts_cst.strftime('%m-%d %H:%M')} | 因子值: {current:+.6f} | 80%分位: {p_high:+.6f} | 20%分位: {p_low:+.6f} | 回测信号: {sig:5s}")

    conn_log.close()
    conn_os.close()

if __name__ == '__main__':
    compare_signals()
