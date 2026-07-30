import sqlite3

def check_max():
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    print("=== open_interest MAX TS ===")
    for row in conn.execute('SELECT symbol, max(ts), count(*) FROM open_interest GROUP BY symbol'):
        print(row)
        
    print("\n=== ohlcv_1h MAX TS ===")
    for row in conn.execute('SELECT symbol, max(ts), count(*) FROM ohlcv_1h GROUP BY symbol'):
        print(row)
        
    conn.close()

if __name__ == '__main__':
    check_max()
