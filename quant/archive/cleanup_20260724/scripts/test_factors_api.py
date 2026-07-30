import sys
import os
sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '.')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

import sqlite3
import pandas as pd
import numpy as np

def query_db(db_path, query, params=()):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(query, params)
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'

results = []
for symbol in ['BTC', 'HYPE', 'ZEC']:
    rows = query_db(DB_ALPHA, f"SELECT ts, oi_value FROM open_interest WHERE symbol='{symbol}' ORDER BY ts DESC LIMIT 200")
    df = pd.DataFrame(rows).sort_values('ts')
    df['ts'] = pd.to_datetime(df['ts'])
    df = df.set_index('ts')
    
    df_6h = df.resample('6h').last().dropna()
    
    from datetime import datetime, timezone
    now_utc = datetime.now(timezone.utc)
    current_hour = now_utc.hour
    current_6h = (current_hour // 6) * 6
    if len(df_6h) >= 2 and df_6h.index[-1].hour == current_6h:
        df_6h = df_6h.iloc[:-1]

    factor = df_6h['oi_value'].pct_change(1).dropna()
    current = factor.iloc[-1]
    window = factor.iloc[-24-1:-1]
    pct = float((window < current).mean())
    p_high = float(np.percentile(window, 80))
    p_low = float(np.percentile(window, 20))
    if current >= p_high:
        signal = 'LONG'
    elif current <= p_low:
        signal = 'SHORT'
    else:
        signal = 'FLAT'
    results.append({
        'symbol': symbol,
        'factor': round(current, 6),
        'percentile': round(pct * 100, 1),
        'p_high': round(p_high, 6),
        'p_low': round(p_low, 6),
        'signal': signal,
    })

print("Dashboard Factors API Calculation Output (After Fix):")
import json
print(json.dumps(results, indent=2))
