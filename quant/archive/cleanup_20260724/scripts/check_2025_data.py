import sqlite3

def check_2025_data():
    print("=" * 85)
    print("      CHECKING 2025 DATA AVAILABILITY IN LOCAL DATABASES      ")
    print("=" * 85)

    conn_price = sqlite3.connect('D:/XNLH/data/clean_data.db')
    cur1 = conn_price.cursor()
    symbols_p = cur1.execute("SELECT DISTINCT symbol FROM ohlc_1h").fetchall()
    print("clean_data.db symbols:", [s[0] for s in symbols_p])

    for sym in ['BTC-BINANCE', 'HYPE-BINANCE', 'ZEC-BINANCE', 'BTC-USDT-SWAP', 'HYPE-USDT-SWAP', 'ZEC-USDT-SWAP']:
        r = cur1.execute(f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlc_1h WHERE symbol='{sym}'").fetchone()
        if r and r[2] > 0:
            print(f"  OHLCV Price [{sym:<18}]: Range {r[0]} -> {r[1]} (Rows: {r[2]})")

    conn_price.close()

    conn_oi = sqlite3.connect('D:/XNLH/data/alpha_os.db')
    cur2 = conn_oi.cursor()
    symbols_o = cur2.execute("SELECT DISTINCT symbol FROM open_interest").fetchall()
    print("\nalpha_os.db symbols:", [s[0] for s in symbols_o])

    for sym in ['BTC', 'HYPE', 'ZEC']:
        r = cur2.execute(f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM open_interest WHERE symbol='{sym}'").fetchone()
        if r and r[2] > 0:
            print(f"  Open Interest [{sym:<10}]: Range {r[0]} -> {r[1]} (Rows: {r[2]})")

    conn_oi.close()

if __name__ == '__main__':
    check_2025_data()
