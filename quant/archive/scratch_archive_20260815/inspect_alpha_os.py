import sqlite3, pandas as pd

for path in ['d:/XNLH/data/alpha_os.db', 'd:/XNLH/quant/alpha_os.db']:
    print("=" * 60)
    print("DB:", path)
    conn = sqlite3.connect(path)
    tables = pd.read_sql("SELECT name FROM sqlite_master WHERE type='table'", conn)
    print("Tables:\n", tables)
    for tbl in tables['name']:
        try:
            sample = pd.read_sql(f"SELECT * FROM {tbl} LIMIT 3", conn)
            print(f"Table {tbl} cols:", sample.columns.tolist(), f"Total rows: {conn.execute(f'SELECT count(*) FROM {tbl}').fetchone()[0]}")
            if 'symbol' in sample.columns:
                print(pd.read_sql(f"SELECT symbol, count(*) as count FROM {tbl} GROUP BY symbol", conn))
        except Exception as e:
            print(f"Error on {tbl}: {e}")
    conn.close()
