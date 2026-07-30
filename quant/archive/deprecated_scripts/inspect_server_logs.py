import sqlite3
import json

def main():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn.row_factory = sqlite3.Row

    # Find ALL events for the ZEC SHORT failed trade
    print("=================== ZEC FAILED TRADE FULL CHAIN ===================")
    events = conn.execute(
        "SELECT * FROM event_log WHERE trade_id LIKE '%ZEC_SHORT_20260725%' ORDER BY rowid"
    ).fetchall()
    for e in events:
        d = dict(e)
        print(f"  [{d.get('event_type')}] {d.get('created_at')} | {d.get('data')}")

    print("\n=================== ALL ORDER_FAILED EVENTS ===================")
    events = conn.execute(
        "SELECT * FROM event_log WHERE event_type='order_failed' ORDER BY rowid DESC LIMIT 10"
    ).fetchall()
    for e in events:
        d = dict(e)
        print(f"  [{d.get('symbol')}] {d.get('created_at')} | trade_id={d.get('trade_id')} | {d.get('data')}")

    print("\n=================== CURRENT POSITIONS (Binance) ===================")
    # Check orders table for ZEC
    orders = conn.execute(
        "SELECT * FROM orders WHERE symbol='ZEC' ORDER BY rowid DESC LIMIT 5"
    ).fetchall()
    for o in orders:
        print(dict(o))

    print("\n=================== ENGINE LOG (journalctl last 100 lines for ZEC) ===================")
    import subprocess
    result = subprocess.run(
        ['journalctl', '-u', 'xnlh-real', '--no-pager', '-n', '200', '--output=cat'],
        capture_output=True, text=True
    )
    for line in result.stdout.split('\n'):
        if 'ZEC' in line or 'ORDER FAILED' in line or 'CRITICAL' in line or 'Error' in line.lower():
            print(f"  {line}")

if __name__ == '__main__':
    main()
