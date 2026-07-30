"""检查小级别OHLCV数据"""
import sqlite3

# 检查所有数据库
dbs = [
    'alpha_os.db',
    'clean_data.db',
    'binance_klines.db',
    'market_data.duckdb',
    'market_data_server.duckdb',
    'okx_klines.db',
]

for db_name in dbs:
    path = f'D:/XNLH/data/{db_name}'
    print(f'\n--- {db_name} ---')
    try:
        con = sqlite3.connect(path)
        tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        for t in tables:
            try:
                cols = con.execute(f"PRAGMA table_info({t[0]})").fetchall()
                count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
                col_names = [c[1] for c in cols]
                print(f'  {t[0]}: {count} rows, columns: {col_names[:8]}')

                # 检查是否有interval/bar/timeframe列
                for col in ['interval', 'bar', 'timeframe', 'period']:
                    if col in col_names:
                        try:
                            vals = con.execute(f"SELECT DISTINCT {col} FROM {t[0]} LIMIT 10").fetchall()
                            print(f'    {col}: {[v[0] for v in vals]}')
                        except:
                            pass
            except Exception as e:
                print(f'  {t[0]}: error - {e}')
        con.close()
    except Exception as e:
        print(f'  Error: {e}')
