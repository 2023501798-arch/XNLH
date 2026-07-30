import sys
sys.path.insert(0, '/opt/xnlh')

import sqlite3
import pandas as pd

def inspect_slippage():
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    df_live = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, entry_time, signal_period FROM trades WHERE entry_price IS NOT NULL', conn_log)
    
    print("=== 实盘实际进场价 vs 6H 节点精确开盘价 对比 ===")
    slips = []

    for idx, row in df_live.iterrows():
        sym = row['symbol']
        period = row['signal_period']
        live_entry = row['entry_price']

        # period 格式如 '2026-07-21-18' -> '2026-07-21 18:00:00'
        try:
            date_part = period[:10]
            hour_part = period[11:13]
            exact_ts = f"{date_part} {hour_part}:00:00"

            df_price = pd.read_sql('SELECT ts, open FROM ohlcv_1h WHERE symbol=? AND ts>=? ORDER BY ts LIMIT 1', conn_os, params=(sym, exact_ts))
            
            if len(df_price) > 0:
                h1_open = df_price.iloc[0]['open']
                h1_ts = df_price.iloc[0]['ts']
                real_slip = abs(live_entry - h1_open) / h1_open * 100
                slips.append(real_slip)
                print(f"[{period}] {sym:<5} | 实盘进场价: {live_entry:<10.2f} | 6H节点开盘价({h1_ts}): {h1_open:<10.2f} | 真实开盘滑点: {real_slip:.4f}%")
        except Exception as e:
            print(f"Error for {period}: {e}")

    print("-" * 80)
    print(f">>> 真实平均开盘滑点 (True Mean Slippage): {pd.Series(slips).mean():.4f}%")
    print(f">>> 真实最大开盘滑点 (True Max Slippage) : {pd.Series(slips).max():.4f}%")

    conn_log.close()
    conn_os.close()

if __name__ == '__main__':
    inspect_slippage()
