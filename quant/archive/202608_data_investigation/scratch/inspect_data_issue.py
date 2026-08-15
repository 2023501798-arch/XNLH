import sqlite3
import pandas as pd
import numpy as np

for db_path in ['data/alpha_os.db', 'quant/data/alpha_os.db']:
    try:
        conn = sqlite3.connect(db_path)
        print('=' * 60)
        print('=== DB:', db_path, '===')
        print('=' * 60)
        for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
            c1 = conn.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='{sym}'").fetchone()
            c2 = conn.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol='{sym}'").fetchone()
            print(f"[{sym}] OHLCV: {c1[0]} rows ({c1[1]} -> {c1[2]}) | OI: {c2[0]} rows ({c2[1]} -> {c2[2]})")
            
            # Check monthly volume and price jump
            df_oh = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts", conn)
            if not df_oh.empty:
                df_oh['ts'] = pd.to_datetime(df_oh['ts'], format='mixed', utc=True)
                df_oh['year'] = df_oh['ts'].dt.year
                print("  OHLCV by year (avg close, avg volume):")
                for yr, grp in df_oh.groupby('year'):
                    print(f"    {yr}: rows={len(grp)}, avg_close={grp['close'].mean():.2f}, avg_vol={grp['volume'].mean():,.2f}")
        conn.close()
    except Exception as e:
        print(f"Error checking {db_path}: {e}")
