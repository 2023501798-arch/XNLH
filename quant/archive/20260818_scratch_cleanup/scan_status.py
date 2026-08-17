import sqlite3
import os
import glob

def check_db(path):
    print(f"=== DB: {path} ===")
    if not os.path.exists(path):
        print("  File not found.")
        return
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    tables = cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    for (t,) in tables:
        if t == 'sqlite_sequence':
            continue
        cnt = cur.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"  Table '{t}': {cnt} rows")
        # print sample if small or latest
        if cnt > 0:
            sample = cur.execute(f"SELECT * FROM {t} ORDER BY rowid DESC LIMIT 1").fetchone()
            col_names = [d[0] for d in cur.description]
            print(f"    Latest ({col_names}): {sample}")

def main():
    print("--- Scanning Databases ---")
    for db in ['data/trading_log.db', 'data/shadow_ledger.db', 'data/alpha_os.db', 'data/semiconductor_data.db']:
        check_db(db)

if __name__ == '__main__':
    main()
