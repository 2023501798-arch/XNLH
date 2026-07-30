"""检查本地数据库"""
import sqlite3

# 检查alpha_os.db
print('=== alpha_os.db ===')
try:
    conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print(f'Tables: {[t[0] for t in tables]}')
    for t in tables:
        count = conn.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
        print(f'  {t[0]}: {count} rows')
    conn.close()
except Exception as e:
    print(f'Error: {e}')

# 检查clean_data.db
print('\n=== clean_data.db ===')
try:
    conn = sqlite3.connect('D:/XNLH/data/clean_data.db')
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print(f'Tables: {[t[0] for t in tables]}')
    for t in tables:
        count = conn.execute(f"SELECT COUNT(*) FROM {t[0]}").fetchone()[0]
        print(f'  {t[0]}: {count} rows')
    conn.close()
except Exception as e:
    print(f'Error: {e}')
