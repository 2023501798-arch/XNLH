"""Check the data splice point in alpha_os.db — compare DB data vs Binance Vision official data."""
import sqlite3
import pandas as pd
import requests
import sys

DB_PATH = r'D:\XNLH\data\alpha_os.db'

def get_db_data(symbol, start_ts, end_ts):
    conn = sqlite3.connect(DB_PATH)
    df = pd.read_sql_query(
        "SELECT ts, close, volume FROM ohlcv_1h WHERE symbol=? AND ts>=? AND ts<=? ORDER BY ts",
        conn, params=[symbol, start_ts, end_ts]
    )
    conn.close()
    df['ts'] = pd.to_datetime(df['ts'])
    return df

def get_binance_vision(symbol, year, month):
    """Download klines from Binance Vision (public data archive)."""
    base = "https://data.binance.vision/data/futures/um/monthly/klines"
    # Try futures first, then spot
    for market in ['futures/um', 'spot']:
        url = f"https://data.binance.vision/data/{market}/monthly/klines/{symbol}USDT/1h/{symbol}USDT-1h-{year}-{month:02d}.zip"
        try:
            resp = requests.get(url, timeout=30)
            if resp.status_code == 200:
                import zipfile, io
                z = zipfile.ZipFile(io.BytesIO(resp.content))
                csv_name = z.namelist()[0]
                data = z.read(csv_name).decode('utf-8')
                df = pd.read_csv(io.StringIO(data), header=None,
                    names=['open_time','open','high','low','close','volume','close_time','quote_vol','trades','taker_buy_base','taker_buy_quote','ignore'])
                df['ts'] = pd.to_datetime(df['open_time'], unit='ms')
                market_type = 'futures' if 'futures' in url else 'spot'
                return df, market_type
        except:
            continue
    return None, None

def main():
    symbols = ['BTC', 'ETH']
    
    for sym in symbols:
        print(f"\n{'='*80}")
        print(f"  {sym}")
        print(f"{'='*80}")
        
        # Check 2025-05 and 2025-06
        for year, month in [(2025, 5), (2025, 6)]:
            print(f"\n--- {year}-{month:02d} ---")
            
            # DB data
            start_ts = f"{year}-{month:02d}-01T00:00:00"
            if month == 12:
                end_ts = f"{year}-12-31T23:59:59"
            else:
                end_ts = f"{year}-{month+1:02d}-01T00:00:00"
            
            db_df = get_db_data(sym, start_ts, end_ts)
            if db_df.empty:
                print(f"  DB: No data for {sym} {year}-{month:02d}")
                continue
            
            # Binance Vision data
            vision_df, market_type = get_binance_vision(sym, year, month)
            if vision_df is None:
                print(f"  Vision: No data found for {sym} {year}-{month:02d}")
                # Print DB samples
                print(f"  DB samples ({len(db_df)} rows):")
                for _, row in db_df.iloc[::max(1, len(db_df)//5)].iterrows():
                    print(f"    {row['ts']}  close={row['close']:.2f}  vol={row['volume']:.2f}")
                continue
            
            print(f"  Vision source: {market_type}")
            print(f"  DB rows: {len(db_df)}, Vision rows: {len(vision_df)}")
            
            # Merge on timestamp
            merged = pd.merge(db_df, vision_df, on='ts', suffixes=('_db', '_vis'))
            
            if merged.empty:
                print(f"  No matching timestamps!")
                continue
            
            # Compare close prices
            close_diff = (merged['close_db'] - merged['close_vis']).abs()
            close_match = (close_diff < 0.01).sum()
            
            # Compare volume
            vol_ratio = merged['volume_db'] / merged['volume_vis']
            vol_ratio_median = vol_ratio.median()
            
            print(f"  Matched timestamps: {len(merged)}")
            print(f"  Close price match (<0.01 diff): {close_match}/{len(merged)} ({100*close_match/len(merged):.1f}%)")
            print(f"  Volume ratio (DB/Vision) median: {vol_ratio_median:.2f}")
            
            # Show a few samples
            print(f"  Sample comparisons:")
            for _, row in merged.iloc[::max(1, len(merged)//5)].iterrows():
                print(f"    {row['ts']}  DB: close={row['close_db']:.2f} vol={row['volume_db']:.2f}  |  Vision: close={row['close_vis']:.2f} vol={row['volume_vis']:.2f}  |  vol_ratio={row['volume_db']/row['volume_vis']:.2f}")

if __name__ == '__main__':
    main()
