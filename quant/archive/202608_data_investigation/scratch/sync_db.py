import sqlite3
import pandas as pd

src_db = 'd:/XNLH/quant/data/alpha_os.db'
dst_db = 'd:/XNLH/data/alpha_os.db'

conn_src = sqlite3.connect(src_db)
conn_dst = sqlite3.connect(dst_db)

# 1. Check src OHLCV
print("=== Source DB (quant/data/alpha_os.db) OHLCV ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = conn_src.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='{sym}'").fetchone()
    print(f"  {sym}: {r[0]} rows ({r[1]} -> {r[2]})")

# 2. Sync to dst (data/alpha_os.db) so both are 100% consistent
print("\nSyncing ohlcv_1h to data/alpha_os.db...")
for sym in ['BTC', 'ETH', 'ZEC']:
    conn_dst.execute(f"DELETE FROM ohlcv_1h WHERE symbol='{sym}'")
    df = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE symbol='{sym}'", conn_src)
    df.to_sql('ohlcv_1h', conn_dst, if_exists='append', index=False)
    print(f"  Synced {sym}: {len(df)} rows")
conn_dst.commit()

# Check dst OHLCV
print("\n=== Destination DB (data/alpha_os.db) OHLCV ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = conn_dst.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='{sym}'").fetchone()
    print(f"  {sym}: {r[0]} rows ({r[1]} -> {r[2]})")

conn_src.close()
conn_dst.close()
print("\nSync Complete!")
