import sqlite3, os
import ccxt
import subprocess

def main():
    print("=" * 70)
    print("      HYPE LOW PRICE & ENGINE MODE DEEP INSPECTION      ")
    print("=" * 70)

    # 1. Fetch Today HYPE 1H KLines from Binance
    try:
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
            'timeout': 5000,
        })
        ohlcv = exchange.fetch_ohlcv('HYPE/USDT:USDT', timeframe='1h', limit=24)
        print("Binance HYPE 1H KLines (Past 24 Hours):")
        min_low = 999999
        for k in ohlcv:
            ts_str = ccxt.Exchange.iso8601(k[0])
            o, h, l, c = k[1], k[2], k[3], k[4]
            if l < min_low:
                min_low = l
            print(f"  {ts_str} | Open: {o} | High: {h} | Low: {l} | Close: {c}")
        print(f"\nLowest Price Hit in Past 24h: ${min_low:.3f}")
    except Exception as e:
        print(f"Failed to fetch Binance KLines: {e}")

    # 2. Inspect active stop orders in trading_log.db
    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    stops = cursor.execute("SELECT * FROM active_stop_orders").fetchall()
    print(f"\nRecorded Active Stop Orders in DB ({len(stops)} orders):")
    for s in stops:
        print(f"  Symbol: {s['symbol']} | Type: {s['order_type']} | OrderID: {s['order_id']} | Price: {s['price']}")

    # 3. Check shadow_state peak price
    peaks = cursor.execute("SELECT * FROM shadow_state WHERE key LIKE 'peak_%'").fetchall()
    print(f"\nRecorded Peak Prices in DB:")
    for p in peaks:
        print(f"  Key: {p['key']} | Value: {p['value']}")

    conn.close()

if __name__ == '__main__':
    main()
