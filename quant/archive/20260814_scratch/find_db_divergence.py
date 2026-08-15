import sqlite3
import pandas as pd

c1 = sqlite3.connect('D:/XNLH/shabi/alpha_os.db')
c2 = sqlite3.connect('D:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    df1 = pd.read_sql(f"SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='{sym}'", c1)
    df2 = pd.read_sql(f"SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='{sym}'", c2)
    
    m = pd.merge(df1, df2, on='ts', suffixes=('_shabi', '_data'))
    diff_p = m[m['close_shabi'] != m['close_data']]
    diff_v = m[m['volume_shabi'] != m['volume_data']]
    
    print(f"\n==================== {sym} ====================")
    print(f"Total overlapping bars: {len(m)}")
    print(f"Price differences: {len(diff_p)} bars")
    print(f"Volume differences: {len(diff_v)} bars")
    if not diff_p.empty:
        print(f"First price diff timestamp: {diff_p['ts'].iloc[0]}")
        print(f"Sample diff:\n{diff_p[['ts', 'close_shabi', 'close_data', 'volume_shabi', 'volume_data']].head(3)}")

c1.close()
c2.close()
