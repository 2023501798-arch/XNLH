import sqlite3
import os

def main():
    db_path = '/opt/xnlh/data/trading_log.db'
    if not os.path.exists(db_path):
        db_path = 'data/trading_log.db'
        
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    print("--- Database Equity & Capital Info ---")
    row = cursor.execute("SELECT value FROM shadow_state WHERE key='capital'").fetchone()
    print("shadow_state capital:", row[0] if row else "None")
    
    row = cursor.execute("SELECT ts, equity, capital FROM equity ORDER BY ts DESC LIMIT 1").fetchone()
    if row:
        print(f"Latest equity record: Time={row[0]}, Equity={row[1]:.4f}, Capital={row[2]:.4f}")
    else:
        print("Latest equity record: None")
        
    conn.close()

if __name__ == '__main__':
    main()
