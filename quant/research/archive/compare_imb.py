"""比较三种 imbalance 的 IC"""
import sys; sys.stdout.reconfigure(encoding='utf-8')
import sqlite3, pandas as pd, numpy as np

conn = sqlite3.connect('/opt/xnlh/data/orderbook.db')
df = pd.read_sql('''
    SELECT timestamp, symbol, last_price, imbalance, imb_1000u, imb_5000u
    FROM snapshots WHERE imb_1000u IS NOT NULL
    ORDER BY symbol, timestamp
''', conn)
conn.close()
df['timestamp'] = pd.to_datetime(df['timestamp'], format='mixed')
df['fwd_ret_30s'] = df.groupby('symbol')['last_price'].pct_change(15).shift(-15)
df['fwd_ret_1m'] = df.groupby('symbol')['last_price'].pct_change(30).shift(-30)

print(f'Data: {len(df)} rows, {df["symbol"].nunique()} coins')
print()

for target in ['fwd_ret_30s', 'fwd_ret_1m']:
    print(f'=== IC vs {target} ===')
    for imb_col in ['imbalance', 'imb_1000u', 'imb_5000u']:
        valid = df[[imb_col, target]].dropna()
        if len(valid) > 50:
            ic = np.corrcoef(valid[imb_col].values, valid[target].values)[0,1]
            print(f'  {imb_col:<15} IC = {ic:+.4f}  (n={len(valid)})')
    print()

# 逐币
print('=== Per-coin IC (vs fwd_ret_30s) ===')
for sym in sorted(df['symbol'].unique()):
    coin = df[df['symbol'] == sym]
    for imb_col in ['imbalance', 'imb_1000u', 'imb_5000u']:
        valid = coin[[imb_col, 'fwd_ret_30s']].dropna()
        if len(valid) > 20:
            ic = np.corrcoef(valid[imb_col].values, valid['fwd_ret_30s'].values)[0,1]
            print(f'  {sym:<20} {imb_col:<15} IC = {ic:+.4f}')
PYEOF