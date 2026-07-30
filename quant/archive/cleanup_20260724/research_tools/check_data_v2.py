"""检查所有数据库中的时间框架数据"""
import sqlite3
import os

# 检查orderbook_local.db
print('--- orderbook_local.db ---')
try:
    con = sqlite3.connect('D:/XNLH/data/orderbook_local.db')
    tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print('tables:', [t[0] for t in tables])

    for t in tables:
        try:
            cols = con.execute(f"PRAGMA table_info({t[0]})").fetchall()
            count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
            print(f'  {t[0]}: {count} rows')
            if 'symbol' in [c[1] for c in cols]:
                symbols = con.execute(f"SELECT DISTINCT symbol FROM {t[0]} LIMIT 5").fetchall()
                print(f'    symbols: {[s[0] for s in symbols]}')
        except Exception as e:
            print(f'  {t[0]}: error - {e}')
    con.close()
except Exception as e:
    print(f'Error: {e}')

# 检查trading.db
print('\n--- trading.db ---')
try:
    con = sqlite3.connect('D:/XNLH/data/trading.db')
    tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print('tables:', [t[0] for t in tables])

    for t in tables:
        try:
            cols = con.execute(f"PRAGMA table_info({t[0]})").fetchall()
            count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
            print(f'  {t[0]}: {count} rows')
        except Exception as e:
            print(f'  {t[0]}: error - {e}')
    con.close()
except Exception as e:
    print(f'Error: {e}')

# 检查binance_aggtrades.db
print('\n--- binance_aggtrades.db ---')
try:
    con = sqlite3.connect('D:/XNLH/data/binance_aggtrades.db')
    tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print('tables:', [t[0] for t in tables])

    for t in tables:
        try:
            cols = con.execute(f"PRAGMA table_info({t[0]})").fetchall()
            count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
            print(f'  {t[0]}: {count} rows, columns: {[c[1] for c in cols[:5]]}')
        except Exception as e:
            print(f'  {t[0]}: error - {e}')
    con.close()
except Exception as e:
    print(f'Error: {e}')

# 检查是否有5m或15m数据
print('\n--- Checking for smaller timeframes ---')
dbs = ['clean_data.db', 'binance_klines.db', 'market_data.duckdb', 'trading.db']
for db in dbs:
    path = f'D:/XNLH/data/{db}'
    if os.path.exists(path):
        try:
            con = sqlite3.connect(path)
            tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            for t in tables:
                try:
                    count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
                    if count > 0:
                        sample = con.execute(f"SELECT * FROM {t[0]} LIMIT 1").fetchone()
                        print(f'{db}.{t[0]}: {count} rows')
                except:
                    pass
            con.close()
        except:
            pass
