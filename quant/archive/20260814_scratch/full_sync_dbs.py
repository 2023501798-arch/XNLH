import sqlite3
import pandas as pd

src_db = 'd:/XNLH/data/alpha_os.db'
dst_db = 'd:/XNLH/quant/data/alpha_os.db'

conn_src = sqlite3.connect(src_db)
conn_dst = sqlite3.connect(dst_db)

# Sync open_interest and funding_rate
for table in ['open_interest', 'funding_rate', 'ohlcv_1h']:
    df = pd.read_sql(f"SELECT * FROM {table}", conn_src)
    conn_dst.execute(f"DELETE FROM {table}")
    df.to_sql(table, conn_dst, if_exists='append', index=False)
    print(f"Synced {table}: {len(df)} rows")

conn_dst.commit()
conn_src.close()
conn_dst.close()
print("Full Synchronization Done!")
