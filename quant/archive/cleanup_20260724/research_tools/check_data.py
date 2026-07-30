"""检查数据库中的数据"""
import sqlite3

# 检查clean_data.db
con = sqlite3.connect('D:/XNLH/data/clean_data.db')
tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print('clean_data.db tables:', [t[0] for t in tables])

for t in tables:
    try:
        cols = con.execute(f"PRAGMA table_info({t[0]})").fetchall()
        count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
        print(f'  {t[0]}: {count} rows, columns: {[c[1] for c in cols]}')
        # 查看distinct values
        if 'symbol' in [c[1] for c in cols]:
            symbols = con.execute(f"SELECT DISTINCT symbol FROM {t[0]}").fetchall()
            print(f'    symbols: {[s[0] for s in symbols[:10]]}')
    except Exception as e:
        print(f'  {t[0]}: error - {e}')

con.close()

# 检查binance_klines.db
print('\n--- binance_klines.db ---')
con = sqlite3.connect('D:/XNLH/data/binance_klines.db')
tables = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print('tables:', [t[0] for t in tables])

for t in tables:
    try:
        cols = con.execute(f"PRAGMA table_info({t[0]})").fetchall()
        count = con.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
        print(f'  {t[0]}: {count} rows, columns: {[c[1] for c in cols]}')
        if 'interval' in [c[1] for c in cols]:
            intervals = con.execute(f"SELECT DISTINCT interval FROM {t[0]}").fetchall()
            print(f'    intervals: {[i[0] for i in intervals]}')
    except Exception as e:
        print(f'  {t[0]}: error - {e}')

con.close()
