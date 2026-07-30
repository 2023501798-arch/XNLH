import sqlite3
import pandas as pd
import numpy as np

def main():
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    real_df = pd.read_sql('SELECT ts, symbol, direction, score FROM signals ORDER BY ts DESC LIMIT 15', conn_log)
    conn_log.close()

    conn_oi = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol="HYPE" ORDER BY ts DESC LIMIT 200', conn_oi)
    conn_oi.close()

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()
    merged_6h = oi.resample('6h', label='right', closed='right').agg({'oi_value': 'last'}).dropna()
    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)

    print("=================== REAL SIGNALS vs BACKTEST FACTOR LOCATOR ===================")
    for idx, r in real_df.iterrows():
        if r['symbol'] == 'HYPE':
            score = r['score']
            real_ts = r['ts']
            # Find exact matching factor in merged_6h
            diffs = abs(merged_6h['factor'] - score)
            best_idx = diffs.idxmin()
            min_diff = diffs.min()
            print(f"Real TS: {real_ts} | Real Score: {score:+.6f} | Matched BT TS: {best_idx} | BT Factor: {merged_6h.loc[best_idx, 'factor']:+.6f} | Diff: {min_diff:.8f}")

if __name__ == '__main__':
    main()
