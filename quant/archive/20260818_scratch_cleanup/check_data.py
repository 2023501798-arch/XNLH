import sqlite3, pandas as pd

for db_name, table, path in [
    ('alpha_os.db', 'ohlcv_1h', 'd:/XNLH/data/alpha_os.db'),
    ('semiconductor_data.db', 'ohlcv_1h', 'd:/XNLH/data/semiconductor_data.db'),
    ('semiconductor_5m_data.db', 'ohlcv_5m', 'd:/XNLH/data/semiconductor_5m_data.db'),
]:
    try:
        conn = sqlite3.connect(path)
        df = pd.read_sql(f"SELECT symbol, COUNT(1) as n, MIN(ts) as start, MAX(ts) as end FROM {table} GROUP BY symbol", conn)
        print(f"\n=== {db_name} ({table}) ===")
        print(df.to_string())
        conn.close()
    except Exception as e:
        print(f"\n=== {db_name}: {e} ===")
