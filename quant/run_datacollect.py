import sys, os, time
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from alpha_os.live_data import init_db, create_exchange, fetch_all

print('Data collector starting...')
conn = init_db()
exchange = create_exchange()

while True:
    try:
        total = fetch_all(conn, exchange)
        print(f'[{time.strftime("%H:%M:%S")}] Fetched: OHLCV={total["ohlcv"]} OI={total["oi"]} Funding={total["funding"]}')
        
        # Check total rows
        cur = conn.cursor()
        cur.execute('SELECT symbol, COUNT(*) FROM open_interest GROUP BY symbol')
        for r in cur.fetchall():
            print(f'  {r[0]}: {r[1]} rows')
        
        time.sleep(300)  # 5 minutes
    except Exception as e:
        print(f'Error: {e}')
        time.sleep(60)
