import sqlite3, os
import pandas as pd
import numpy as np

def main():
    print("=" * 85)
    print("      REAL DATA PROOF: 24-WINDOW OI PCT CHANGE DISTRIBUTION SAMPLE      ")
    print("=" * 85)

    db_oi = 'D:/XNLH/data/alpha_os.db'
    conn_oi = sqlite3.connect(db_oi)

    # Pick actual 3 recent signal bars from open_interest
    for sym in ['HYPE', 'ZEC', 'BTC']:
        df_o = pd.read_sql_query(f"SELECT ts, oi_value AS sum_open_interest FROM open_interest WHERE symbol='{sym}' ORDER BY ts DESC LIMIT 300", conn_oi)
        df_o['ts'] = pd.to_datetime(df_o['ts']).dt.tz_localize(None)
        df_o = df_o.set_index('ts').sort_index()

        df_6h = df_o.resample('6h').last().dropna()
        factor = df_6h['sum_open_interest'].pct_change(1).dropna()

        # Let's inspect the latest 5 closed 6H bars
        print(f"\n==================== [{sym}] LATEST 6H BARS PROOF ====================")
        for i in range(-5, 0):
            current_val = factor.iloc[i]
            target_ts = factor.index[i]
            window = factor.iloc[i-24:i]

            if len(window) < 24:
                continue

            pct_rank = (window < current_val).mean() * 100
            p_80 = np.percentile(window, 80) * 100
            p_20 = np.percentile(window, 20) * 100

            print(f"Time: {target_ts} | Current Bar OI: {current_val*100:+.2f}% | Window Range: [{window.min()*100:+.2f}% ~ {window.max()*100:+.2f}%] | 80% Threshold: {p_80:+.2f}% | Rank: {pct_rank:.1f}%")

    conn_oi.close()

if __name__ == '__main__':
    main()
