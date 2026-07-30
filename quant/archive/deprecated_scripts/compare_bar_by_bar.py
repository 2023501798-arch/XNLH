import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

def compare_signals():
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    # Fetch signals from trading_log.db
    signals = conn_log.execute('''
        SELECT ts, symbol, direction, score
        FROM signals 
        WHERE ts >= '2026-07-23' 
        ORDER BY ts DESC
    ''').fetchall()

    print(f"=== 实盘数据库历史记录 vs 修正后标准6H回测引擎 (2026-07-24 至 2026-07-25 信号逐条对比) ===")
    print(f"{'触发时间 (UTC)':<19} | {'标的':<4} | {'旧代码实盘Sig':<12} | {'标准BT Sig':<10} | {'旧代码实盘Score':<15} | {'标准BT Score':<13} | {'分值偏差':<8} | {'对比状态'}")
    print("-" * 115)

    symbols = list(set([s['symbol'] for s in signals]))

    # Compute exact 6H backtest factor series for each symbol
    factor_dfs = {}
    for sym in symbols:
        limit = (24 + 48) * 6
        oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT ?', conn_os, params=(sym, limit))
        if len(oi) > 0:
            oi['ts'] = pd.to_datetime(oi['ts'])
            oi = oi.set_index('ts').sort_index()
            oi_1h = oi.resample('1h').last().dropna()
            oi_6h = oi_1h.resample('6h').last().dropna()
            factor = oi_6h['oi_value'].pct_change(1).dropna()
            factor_dfs[sym] = factor

    for s in signals:
        ts_str = s['ts']
        sym = s['symbol']
        live_dir = s['direction']
        live_score = s['score']
        
        # Parse timestamp to find corresponding 6H completed bar
        dt = pd.to_datetime(ts_str)
        # 6H Bar times are 00:00, 06:00, 12:00, 18:00
        # Trigger at 02:00 UTC references 00:00 bar, trigger at 08:00 references 06:00 bar, etc.
        bar_hour = (dt.hour // 6) * 6
        expected_bar_ts = dt.replace(hour=bar_hour, minute=0, second=0, microsecond=0)

        if sym in factor_dfs:
            factor = factor_dfs[sym]
            
            # Find exact 6H bar factor
            if expected_bar_ts in factor.index:
                bt_score = factor.loc[expected_bar_ts]
            else:
                sub_factor = factor[factor.index <= dt]
                if len(sub_factor) > 0:
                    bt_score = sub_factor.iloc[-1]
                else:
                    bt_score = np.nan
            
            if not np.isnan(bt_score):
                diff = abs(live_score - bt_score)
                # Percentile calculation based on exact lookback of 24 6H bars prior to expected_bar_ts
                window = factor[factor.index < expected_bar_ts].tail(24)
                if len(window) >= 10:
                    p_high = np.percentile(window, 80)
                    p_low = np.percentile(window, 20)
                    if bt_score >= p_high:
                        bt_dir = 'LONG'
                    elif bt_score <= p_low:
                        bt_dir = 'SHORT'
                    else:
                        bt_dir = 'FLAT'
                else:
                    bt_dir = 'FLAT'

                status = "✅ 完全一致" if (live_dir == bt_dir and diff < 1e-6) else ("⚠️ 方向一致" if live_dir == bt_dir else "❌ 不一致 (旧实盘Bug导致)")
                print(f"{ts_str[:19]:<19} | {sym:<4} | {live_dir:<12} | {bt_dir:<10} | {live_score:+15.8f} | {bt_score:+13.8f} | {diff:8.6f} | {status}")

    conn_os.close()
    conn_log.close()

if __name__ == '__main__':
    compare_signals()
