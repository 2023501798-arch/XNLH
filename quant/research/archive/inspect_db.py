import sqlite3

def inspect_db(path):
    print(f"\nSchema for: {path}")
    try:
        conn = sqlite3.connect(path)
        cursor = conn.cursor()
        
        # Get tables
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = [t[0] for t in cursor.fetchall()]
        print(f"  Tables: {tables}")
        
        for table in tables:
            cursor.execute(f"PRAGMA table_info({table})")
            columns = cursor.fetchall()
            print(f"    Table '{table}' columns:")
            for col in columns:
                print(f"      {col[1]} ({col[2]})")
                
            # Get row count
            cursor.execute(f"SELECT COUNT(*) FROM {table}")
            cnt = cursor.fetchone()[0]
            print(f"      Total rows: {cnt}")
            
        conn.close()
    except Exception as e:
        print(f"  Error: {e}")

inspect_db('D:/XNLH/data/clean_data.db')
inspect_db('D:/XNLH/data/binance_metrics.db')
