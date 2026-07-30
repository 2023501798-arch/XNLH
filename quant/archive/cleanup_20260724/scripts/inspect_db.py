import sqlite3
import os

def main():
    db_path = '/opt/xnlh/data/trading_log.db'
    if not os.path.exists(db_path):
        db_path = 'data/trading_log.db'
        
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("--- SQLite Database Tables ---")
    tables = cursor.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
    for table_name in tables:
        name = table_name[0]
        print(f"\nTable: {name}")
        columns = cursor.execute(f"PRAGMA table_info({name});").fetchall()
        for col in columns:
            print(f"  {col[1]} ({col[2]})")
            
    conn.close()

if __name__ == '__main__':
    main()
