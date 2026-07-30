"""
Server-side 1-on-1 Signal Comparison Script (Pure UTC Matching)
===============================================================
Matches live signals in trading_log.db against backtest signals calculated over identical UTC 6H bars.
"""
import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

LOOKBACK = 24
THRESHOLD = 20
DB_LOG = '/opt/xnlh/data/trading_log.db'
DB_ALPHA_OS = '/opt/xnlh/data/alpha_os.db'

def load_backtest_signals(symbol):
    conn = sqlite3.connect(DB_ALPHA_OS)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn, params=(symbol,))
    conn.close()

    if len(oi) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    # 6H resample using label='left', closed='left'
    merged_6h = oi.resample('6h', label='left', closed='left').agg({'oi_value': 'last'}).dropna()
    merged_6h['factor'] = merged_6h['oi_value'].pct_change(1)
    factor = merged_6h['factor'].dropna()

    signals = pd.Series('FLAT', index=factor.index)

    for i in range(LOOKBACK, len(factor)):
        current = factor.iloc[i]
        window = factor.iloc[i - LOOKBACK:i]

        if len(window) < 10:
            continue

        p_high = np.percentile(window, 100 - THRESHOLD)
        p_low = np.percentile(window, THRESHOLD)

        if current >= p_high:
            signals.iloc[i] = 'LONG'
        elif current <= p_low:
            signals.iloc[i] = 'SHORT'
        else:
            signals.iloc[i] = 'FLAT'

    return pd.DataFrame({'bt_signal': signals, 'bt_factor': factor})

def main():
    conn_log = sqlite3.connect(DB_LOG)
    real_df = pd.read_sql('SELECT ts, symbol, direction, score FROM signals ORDER BY ts DESC LIMIT 30', conn_log)
    conn_log.close()

    if len(real_df) == 0:
        print("No live signals found in trading_log.db")
        return

    real_df['ts_dt'] = pd.to_datetime(real_df['ts'])

    print("==========================================================================================")
    print(" 📊 REAL LIVE SIGNALS VS BACKTEST SIGNALS 1-ON-1 COMPARISON REPORT (PURE UTC MATCHING)")
    print("==========================================================================================")

    matched = 0
    total = 0
    records = []

    for idx, row in real_df.iterrows():
        symbol = row['symbol']
        real_dir = row['direction']
        real_ts = row['ts_dt']
        real_score = row['score']

        bt_df = load_backtest_signals(symbol)
        if bt_df is None:
            continue

        # Real ts is already in UTC
        period_ts = real_ts.floor('6h')

        bt_match = bt_df[bt_df.index == period_ts]
        if len(bt_match) == 0:
            diffs = abs(bt_df.index - real_ts)
            if diffs.min() <= pd.Timedelta(hours=6):
                bt_match = bt_df.loc[diffs.idxmin():diffs.idxmin()]

        if len(bt_match) > 0:
            bt_dir = bt_match['bt_signal'].iloc[0]
            bt_fac = bt_match['bt_factor'].iloc[0]
            
            is_match = (real_dir == bt_dir)
            total += 1
            if is_match:
                matched += 1
                status = "MATCH [OK]"
            else:
                status = "DIFF  [ERR]"

            records.append({
                'Time (UTC)': real_ts.strftime('%m-%d %H:%M'),
                'Symbol': symbol,
                'Real Sig': real_dir,
                'BT Sig': bt_dir,
                'Real Score': f"{real_score:+.4f}",
                'BT Factor': f"{bt_fac:+.4f}",
                'Status': status
            })

    report_df = pd.DataFrame(records)
    print(report_df.to_string(index=False))

    match_rate = (matched / total * 100) if total > 0 else 0
    print("\n==========================================================================================")
    print(f" 📈 ALIGNMENT SUMMARY")
    print(f" Total Compared Signals: {total}")
    print(f" Perfectly Matched:      {matched}")
    print(f" Mismatched:             {total - matched}")
    print(f" Overall Alignment Rate: {match_rate:.2f}%")
    print("==========================================================================================")

if __name__ == '__main__':
    main()
