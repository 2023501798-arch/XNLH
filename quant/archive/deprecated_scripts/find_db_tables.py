import sqlite3
import glob

def find_tables():
    for f in glob.glob('/opt/xnlh/data/*.db'):
        try:
            conn = sqlite3.connect(f)
            tables = [t[0] for t in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            print(f"File: {f} ==> Tables: {tables}")
            conn.close()
        except Exception as e:
            print(f"Error {f}: {e}")

if __name__ == '__main__':
    find_tables()
