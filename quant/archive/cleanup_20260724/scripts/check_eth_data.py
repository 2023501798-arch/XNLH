import sqlite3

def check_eth():
    conn1 = sqlite3.connect('D:/XNLH/data/clean_data.db')
    r1 = conn1.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlc_1h WHERE symbol LIKE '%ETH%'").fetchall()
    print("clean_data.db ETH range:", r1)
    conn1.close()

    conn2 = sqlite3.connect('D:/XNLH/data/alpha_os.db')
    r2 = conn2.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM open_interest WHERE symbol='ETH'").fetchall()
    print("alpha_os.db ETH range:", r2)
    conn2.close()

if __name__ == '__main__':
    check_eth()
