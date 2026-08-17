import sqlite3
import pandas as pd

for db_path in ['d:/XNLH/data/alpha_os.db', 'd:/XNLH/data/semiconductor_data.db']:
    print(f"=== Tables in {db_path} ===")
    conn = sqlite3.connect(db_path)
    tables = pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", conn)
    print(tables)
    for t in tables['name']:
        try:
            cnt = pd.read_sql(f"SELECT count(*), min(ts), max(ts) FROM {t}", conn)
            print(f"  Table {t}: {cnt.iloc[0].to_dict()}")
            syms = pd.read_sql(f"SELECT DISTINCT symbol FROM {t}", conn)
            print(f"    Symbols: {syms['symbol'].tolist()[:10]}")
        except Exception as e:
            print(f"    Table {t} error: {e}")
    conn.close()
