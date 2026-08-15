"""
Fetch full SPCX/USDT historical candles from OKX API and store in semiconductor_data.db.
"""
import sys, os, time, sqlite3
from datetime import datetime, timezone
import ccxt
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

PROXY = 'socks5h://127.0.0.1:10808'
SYMBOL = 'SPCX/USDT:USDT'
TIMEFRAME = '1h'
DB_PATH = 'd:/XNLH/data/semiconductor_data.db'

ex = ccxt.okx({
    'enableRateLimit': True,
    'proxies': {'http': PROXY, 'https': PROXY}
})

all_candles = []
# Pull backward from latest
candles = ex.fetch_ohlcv(SYMBOL, TIMEFRAME, limit=300)
if candles:
    all_candles.extend(candles)
    oldest_ts = candles[0][0]
    
    # Paginate backwards
    for _ in range(10):
        try:
            # OKX 'after' parameter retrieves candles older than timestamp
            more = ex.fetch_ohlcv(SYMBOL, TIMEFRAME, limit=300, params={'after': oldest_ts})
            if not more:
                break
            all_candles.extend(more)
            oldest_ts = more[0][0]
            print(f"Paging back... fetched {len(more)} bars, total: {len(all_candles)}")
            time.sleep(0.3)
        except Exception as e:
            print("Paging error:", e)
            break

if all_candles:
    df_spcx = pd.DataFrame(all_candles, columns=['ts_ms', 'open', 'high', 'low', 'close', 'volume'])
    df_spcx = df_spcx.drop_duplicates(subset=['ts_ms']).sort_values('ts_ms')
    df_spcx['ts'] = pd.to_datetime(df_spcx['ts_ms'], unit='ms', utc=True).dt.strftime('%Y-%m-%d %H:%M:%S')
    df_spcx['symbol'] = 'SPCX'
    df_spcx = df_spcx[['ts', 'symbol', 'open', 'high', 'low', 'close', 'volume']]
    
    con = sqlite3.connect(DB_PATH)
    con.execute("DELETE FROM ohlcv_1h WHERE symbol='SPCX'")
    df_spcx.to_sql('ohlcv_1h', con, if_exists='append', index=False)
    con.commit()
    cnt = con.execute("SELECT count(*) FROM ohlcv_1h WHERE symbol='SPCX'").fetchone()[0]
    con.close()
    print(f"Successfully stored {cnt} SPCX 1H bars into {DB_PATH}! Time range: {df_spcx['ts'].min()} to {df_spcx['ts'].max()}")
