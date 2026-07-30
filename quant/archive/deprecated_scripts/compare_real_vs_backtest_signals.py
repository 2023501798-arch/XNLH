"""
Compare Real Signals vs Backtest Signals
========================================
Fetches live signal records from server's trading_log.db,
computes backtest signals over the exact same timestamps,
and performs line-by-line quantitative comparison.
"""
import sys
import os
sys.stdout.reconfigure(encoding='utf-8')

import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from config.settings import DB_ALPHA_OS, DB_CLEAN_DATA, SYMBOLS, PRICE_MAP

LOOKBACK = 24
THRESHOLD = 20

def get_backtest_signals_for_symbol(symbol):
    """Compute backtest signals over full history."""
    conn_oi = sqlite3.connect(DB_ALPHA_OS)
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts', conn_oi, params=(symbol,))
    conn_oi.close()

    if len(oi) == 0:
        return None

    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts')

    conn_price = sqlite3.connect(DB_CLEAN_DATA)
    price_symbol = PRICE_MAP.get(symbol, f'{symbol}-BINANCE')
    price = pd.read_sql(f'SELECT ts, open, high, low, close FROM ohlc_1h WHERE symbol="{price_symbol}" ORDER BY ts', conn_price)
    conn_price.close()

    if len(price) == 0:
        return None

    price['ts'] = pd.to_datetime(price['ts'])
    price = price.set_index('ts')

    merged = oi.join(price, how='inner').dropna()

    merged_6h = merged.resample('6h').agg({
        'oi_value': 'last',
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
    }).dropna()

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

    return pd.DataFrame({'backtest_signal': signals, 'factor': factor})

def compare_signals():
    # Load server real signals from local copy or query script output
    import subprocess
    cmd = 'ssh -p 2222 ubuntu@43.160.193.84 "/opt/xnlh/.venv/bin/python -c \\"import sqlite3, pandas as pd; conn=sqlite3.connect(\'/opt/xnlh/data/trading_log.db\'); df=pd.read_sql(\'SELECT ts, symbol, direction, score FROM signals ORDER BY ts\', conn); print(df.to_json(orient=\'records\'))\\""'
    
    result = subprocess.run(cmd, capture_output=True, text=True, shell=True)
    if result.returncode != 0 or not result.stdout.strip():
        print("Failed to fetch real signals from server:", result.stderr)
        return

    import json
    real_signals = json.loads(result.stdout)
    real_df = pd.DataFrame(real_signals)
    real_df['ts_dt'] = pd.to_datetime(real_df['ts'])

    print("==========================================================================================")
    print(" 📊 REAL LIVE SIGNALS VS BACKTEST SIGNALS 1-ON-1 COMPARISON REPORT")
    print("==========================================================================================")

    matched_count = 0
    mismatched_count = 0
    comparison_list = []

    for idx, row in real_df.iterrows():
        symbol = row['symbol']
        real_dir = row['direction']
        real_ts = row['ts_dt']
        real_score = row['score']

        bt_df = get_backtest_signals_for_symbol(symbol)
        if bt_df is None:
            continue

        # Match backtest signal at closest 6H timestamp
        # Match by 6H window timestamp (floor to 6H)
        period_ts = real_ts.floor('6h')
        
        # Try exact match or nearest preceding 6H bar
        bt_match = bt_df[bt_df.index == period_ts]
        if len(bt_match) == 0:
            # Fallback to nearest timestamp within 6 hours
            diffs = abs(bt_df.index - real_ts)
            min_diff = diffs.min()
            if min_diff <= pd.Timedelta(hours=6):
                bt_match = bt_df.loc[diffs.idxmin():diffs.idxmin()]

        if len(bt_match) > 0:
            bt_dir = bt_match['backtest_signal'].iloc[0]
            bt_factor = bt_match['factor'].iloc[0]
            
            is_match = (real_dir == bt_dir)
            if is_match:
                matched_count += 1
            else:
                mismatched_count += 1

            status_mark = "✅ MATCH" if is_match else "❌ DIFF "
            comparison_list.append({
                'ts': real_ts.strftime('%Y-%m-%d %H:%M'),
                'symbol': symbol,
                'real_dir': real_dir,
                'bt_dir': bt_dir,
                'real_score': real_score,
                'bt_factor': bt_factor,
                'status': status_mark
            })

    comp_df = pd.DataFrame(comparison_list)
    print(comp_df.to_string(index=False))

    total = matched_count + mismatched_count
    match_rate = (matched_count / total * 100) if total > 0 else 0
    print("\n==========================================================================================")
    print(f" 📈 SIGNAL MATCHING SUMMARY")
    print(f" Total Compared Signals: {total}")
    print(f" Matched Signals:        {matched_count} ✅")
    print(f" Mismatched Signals:     {mismatched_count} ❌")
    print(f" Alignment Rate:         {match_rate:.2f}%")
    print("==========================================================================================")

if __name__ == '__main__':
    compare_signals()
