"""Compare DB data vs Binance Vision CSV archives (spot + futures) to find the splice."""
import sqlite3
import pandas as pd
import requests
import zipfile
import io
import sys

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

def get_vision_month(symbol_binance, year, month, market='futures'):
    """Download klines from Binance Vision."""
    if market == 'futures':
        url = f"https://data.binance.vision/data/futures/um/monthly/klines/{symbol_binance}/1h/{symbol_binance}-1h-{year}-{month:02d}.zip"
    else:
        url = f"https://data.binance.vision/data/spot/monthly/klines/{symbol_binance}/1h/{symbol_binance}-1h-{year}-{month:02d}.zip"
    
    resp = requests.get(url, timeout=60)
    if resp.status_code != 200:
        return None
    
    z = zipfile.ZipFile(io.BytesIO(resp.content))
    csv_name = z.namelist()[0]
    data = z.read(csv_name).decode('utf-8')
    
    df = pd.read_csv(io.StringIO(data))
    # Use first column as open_time
    col0 = df.columns[0]
    df['ts'] = pd.to_datetime(df[col0], unit='ms')
    df = df.rename(columns={df.columns[5]: 'volume'})
    return df

def main():
    # BTC and ETH
    # Binance Vision has data up to ~2 months back
    # Let's check available months: 2025-03, 2025-04, 2025-07, 2025-08
    
    symbols = {
        'BTC': 'BTCUSDT',
        'ETH': 'ETHUSDT',
    }
    
    # Check which months are available on Vision
    test_months = [
        (2025, 3, 'futures'),
        (2025, 4, 'futures'),
        (2025, 7, 'futures'),
        (2025, 3, 'spot'),
        (2025, 4, 'spot'),
        (2025, 7, 'spot'),
    ]
    
    for sym, sym_binance in symbols.items():
        print(f"\n{'='*80}")
        print(f"  {sym}")
        print(f"{'='*80}")
        
        for year, month, market in test_months:
            label = f"{year}-{month:02d} {market}"
            print(f"\n--- {label} ---")
            
            vdf = get_vision_month(sym_binance, year, month, market)
            if vdf is None:
                print(f"  Vision: Not available")
                continue
            
            start_ts = f"{year}-{month:02d}-01T00:00:00"
            if month == 12:
                end_ts = f"{year}-12-31T23:59:59"
            else:
                end_ts = f"{year}-{month+1:02d}-01T00:00:00"
            
            db_df = get_db_data(sym, start_ts, end_ts)
            if db_df.empty:
                print(f"  DB: No data")
                continue
            
            merged = pd.merge(db_df, vdf, on='ts', suffixes=('_db', '_vis'))
            if merged.empty:
                print(f"  No matching timestamps! DB: {len(db_df)}, Vision: {len(vdf)}")
                continue
            
            close_diff = (merged['close_db'] - merged['close_vis']).abs()
            close_match_pct = 100 * (close_diff < 0.01).sum() / len(merged)
            vol_ratio = merged['volume_db'] / merged['volume_vis']
            vol_ratio_median = vol_ratio.median()
            
            print(f"  Matched: {len(merged)} bars")
            print(f"  Close match: {close_match_pct:.1f}%")
            print(f"  Vol ratio (DB/Vision) median: {vol_ratio_median:.2f}x")
            
            # Show 3 samples
            print(f"  Samples:")
            for _, r in merged.iloc[::max(1, len(merged)//3)].head(3).iterrows():
                print(f"    {r['ts']}  DB: close={r['close_db']:.2f} vol={r['volume_db']:.2f}  Vis: close={r['close_vis']:.2f} vol={r['volume_vis']:.2f}  ratio={r['volume_db']/r['volume_vis']:.2f}")

if __name__ == '__main__':
    main()
