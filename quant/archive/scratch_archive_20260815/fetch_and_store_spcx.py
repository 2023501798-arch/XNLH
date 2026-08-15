"""
Fetch complete SPCX 1H historical K-lines from OKX API and store into semiconductor_data.db.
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

print("Connecting to OKX API via proxy to fetch SPCX/USDT historical K-lines...")
ex = ccxt.okx({
    'enableRateLimit': True,
    'proxies': {'http': PROXY, 'https': PROXY}
})

all_candles = []
# Pull up to 3000 bars using pagination
since = int(datetime(2026, 4, 1, tzinfo=timezone.utc).timestamp() * 1000)

while True:
    try:
        candles = ex.fetch_ohlcv(SYMBOL, TIMEFRAME, since=since, limit=300)
        if not candles:
            break
        all_candles.extend(candles)
        print(f"Fetched {len(candles)} bars, total: {len(all_candles)} bars (latest: {datetime.fromtimestamp(candles[-1][0]/1000, timezone.utc)})")
        if len(candles) < 300:
            break
        since = candles[-1][0] + 1
        time.sleep(0.2)
    except Exception as e:
        print("Fetch exception:", e)
        break

if all_candles:
    df_spcx = pd.DataFrame(all_candles, columns=['ts_ms', 'open', 'high', 'low', 'close', 'volume'])
    df_spcx['ts'] = pd.to_datetime(df_spcx['ts_ms'], unit='ms', utc=True).dt.strftime('%Y-%m-%d %H:%M:%S')
    df_spcx['symbol'] = 'SPCX'
    df_spcx = df_spcx[['ts', 'symbol', 'open', 'high', 'low', 'close', 'volume']].drop_duplicates(subset=['ts', 'symbol'])
    
    con = sqlite3.connect(DB_PATH)
    # Remove old SPCX if exists and insert fresh
    con.execute("DELETE FROM ohlcv_1h WHERE symbol='SPCX'")
    df_spcx.to_sql('ohlcv_1h', con, if_exists='append', index=False)
    con.commit()
    cnt = con.execute("SELECT count(*) FROM ohlcv_1h WHERE symbol='SPCX'").fetchone()[0]
    con.close()
    print(f"Successfully stored {cnt} SPCX 1H bars into {DB_PATH}!")
else:
    print("No candles fetched.")
