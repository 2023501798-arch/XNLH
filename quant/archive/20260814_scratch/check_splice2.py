"""Compare DB data vs live Binance API klines to find the splice point."""
import sqlite3
import pandas as pd
import ccxt
import sys
sys.path.insert(0, 'd:/XNLH/quant')

DB_PATH = r'D:\XNLH\data\alpha_os.db'

def get_db_data(symbol, start_ts, end_ts):
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        "SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? AND ts>=? AND ts<=? ORDER BY ts",
        conn, params=[symbol, start_ts, end_ts]
    )
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df

def get_binance_api(symbol_ccxt, since_str, until_str):
    """Fetch from Binance API (futures)."""
    config = {
        'enableRateLimit': True,
        'options': {'defaultType': 'future'},
    }
    import os
    if os.name == 'nt':
        config['proxies'] = {'http': 'http://127.0.0.1:10808', 'https': 'http://127.0.0.1:10808'}
    ex = ccxt.binance(config)
    
    since_ms = int(pd.Timestamp(since_str).timestamp() * 1000)
    until_ms = int(pd.Timestamp(until_str).timestamp() * 1000)
    
    all_data = []
    current = since_ms
    while current < until_ms:
        ohlcv = ex.fetch_ohlcv(symbol_ccxt, '1h', since=current, limit=1000)
        if not ohlcv:
            break
        all_data.extend(ohlcv)
        current = ohlcv[-1][0] + 1
        if len(ohlcv) < 1000:
            break
    
    if not all_data:
        return pd.DataFrame()
    
    df = pd.DataFrame(all_data, columns=['ts_ms','open','high','low','close','volume'])
    df['ts'] = pd.to_datetime(df['ts_ms'], unit='ms')
    return df

def main():
    symbols = {
        'BTC': 'BTC/USDT:USDT',
        'ETH': 'ETH/USDT:USDT',
    }
    
    # Check around 2025-05/06 boundary
    for sym, ccxt_sym in symbols.items():
        print(f"\n{'='*80}")
        print(f"  {sym}")
        print(f"{'='*80}")
        
        # Check several windows around the splice
        windows = [
            ("2025-04-15T00:00:00", "2025-04-16T00:00:00", "pre-splice Apr"),
            ("2025-05-15T00:00:00", "2025-05-16T00:00:00", "mid-May"),
            ("2025-05-28T00:00:00", "2025-05-29T00:00:00", "late May"),
            ("2025-06-01T00:00:00", "2025-06-02T00:00:00", "post-splice Jun1"),
            ("2025-06-15T00:00:00", "2025-06-16T00:00:00", "mid-Jun"),
        ]
        
        for start, end, label in windows:
            print(f"\n--- {label} ({start} ~ {end}) ---")
            
            db_df = get_db_data(sym, start, end)
            if db_df.empty:
                print(f"  DB: No data")
                continue
            
            api_df = get_binance_api(ccxt_sym, start, end)
            if api_df.empty:
                print(f"  API: No data")
                continue
            
            merged = pd.merge(db_df, api_df, on='ts', suffixes=('_db', '_api'))
            if merged.empty:
                print(f"  No matching timestamps! DB ts range: {db_df['ts'].min()} ~ {db_df['ts'].max()}, API ts range: {api_df['ts'].min()} ~ {api_df['ts'].max()}")
                continue
            
            close_diff = (merged['close_db'] - merged['close_api']).abs()
            close_match_pct = 100 * (close_diff < 0.01).sum() / len(merged)
            
            vol_ratio = merged['volume_db'] / merged['volume_api']
            vol_ratio_median = vol_ratio.median()
            
            print(f"  Matched: {len(merged)} bars")
            print(f"  Close match: {close_match_pct:.1f}%")
            print(f"  Vol ratio (DB/API) median: {vol_ratio_median:.2f}x")
            
            # Show first and last 3 rows
            print(f"  First 3:")
            for _, r in merged.head(3).iterrows():
                print(f"    {r['ts']}  DB: close={r['close_db']:.2f} vol={r['volume_db']:.2f}  API: close={r['close_api']:.2f} vol={r['volume_api']:.2f}  ratio={r['volume_db']/r['volume_api']:.2f}")
            print(f"  Last 3:")
            for _, r in merged.tail(3).iterrows():
                print(f"    {r['ts']}  DB: close={r['close_db']:.2f} vol={r['volume_db']:.2f}  API: close={r['close_api']:.2f} vol={r['volume_api']:.2f}  ratio={r['volume_db']/r['volume_api']:.2f}")

if __name__ == '__main__':
    main()
