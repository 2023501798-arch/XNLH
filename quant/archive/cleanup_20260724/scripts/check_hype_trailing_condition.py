import sqlite3, os
import ccxt

def main():
    print("=" * 65)
    print("      HYPE TRAILING STOP LIVE CONDITION CHECK      ")
    print("=" * 65)

    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'data/trading_log.db'
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # 1. Fetch live HYPE price
    try:
        exchange = ccxt.binance({
            'enableRateLimit': True,
            'options': {'defaultType': 'future'},
            'timeout': 5000,
        })
        ticker = exchange.fetch_ticker('HYPE/USDT:USDT')
        current_price = ticker['last']
    except Exception as e:
        print(f"Failed to fetch live price: {e}")
        current_price = 59.45

    # 2. Fetch HYPE position & peak
    pos = cursor.execute("SELECT * FROM shadow_positions WHERE symbol='HYPE' AND quantity > 0").fetchone()
    row_peak = cursor.execute("SELECT value FROM shadow_state WHERE key='peak_HYPE'").fetchone()
    conn.close()

    if not pos:
        print("No active HYPE position found.")
        return

    entry_price = pos['entry_price']
    peak_price = row_peak[0] if row_peak else entry_price
    trailing_sl_price = peak_price * (1 - 0.04)

    print(f"HYPE Live Condition Status:")
    print(f"  Entry Price          : ${entry_price:.3f}")
    print(f"  Peak Price (最高价)  : ${peak_price:.3f}")
    print(f"  Current Price (现价) : ${current_price:.3f}")
    print(f"  Trailing SL Trigger  : ${trailing_sl_price:.3f} (最高价回调 4%)")
    print(f"  Distance to Trigger  : ${current_price - trailing_sl_price:+.3f} (还需要下跌 ${current_price - trailing_sl_price:.3f} 才会触发)")

    if current_price <= trailing_sl_price:
        print("\nStatus: ⚠️ Trailing SL condition MET! Engine will exit on next cycle.")
    else:
        print("\nStatus: 🟢 Trailing SL condition NOT MET YET (Price is still ABOVE trigger line).")

    print("=" * 65)

if __name__ == '__main__':
    main()
