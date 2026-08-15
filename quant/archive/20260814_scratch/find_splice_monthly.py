"""Find exact splice point — compare DB volume vs known good futures data period."""
import sqlite3
import pandas as pd
import requests
import zipfile
import io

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

def get_vision_futures(symbol_binance, year, month):
    url = f"https://data.binance.vision/data/futures/um/monthly/klines/{symbol_binance}/1h/{symbol_binance}-1h-{year}-{month:02d}.zip"
    resp = requests.get(url, timeout=60)
    if resp.status_code != 200:
        return None
    z = zipfile.ZipFile(io.BytesIO(resp.content))
    csv_name = z.namelist()[0]
    data = z.read(csv_name).decode('utf-8')
    df = pd.read_csv(io.StringIO(data))
    col0 = df.columns[0]
    df['ts'] = pd.to_datetime(df[col0], unit='ms')
    df = df.rename(columns={df.columns[4]: 'close', df.columns[5]: 'volume'})
    return df[['ts', 'close', 'volume']]

def main():
    symbols = {'BTC': 'BTCUSDT', 'ETH': 'ETHUSDT'}
    
    # Check months: 2025-04 (known good), 2025-05, 2025-06, 2025-07 (known bad)
    months_to_check = [(2025, 4), (2025, 5), (2025, 6), (2025, 7)]
    
    for sym, sym_b in symbols.items():
        print(f"\n{'='*80}")
        print(f"  {sym}")
        print(f"{'='*80}")
        
        results = []
        for year, month in months_to_check:
            vdf = get_vision_futures(sym_b, year, month)
            if vdf is None:
                print(f"  {year}-{month:02d}: Vision futures not available")
                continue
            
            start_ts = f"{year}-{month:02d}-01T00:00:00"
            end_ts = f"{year}-{month+1:02d}-01T00:00:00" if month < 12 else f"{year}-12-31T23:59:59"
            
            db_df = get_db_data(sym, start_ts, end_ts)
            if db_df.empty:
                print(f"  {year}-{month:02d}: DB empty")
                continue
            
            merged = pd.merge(db_df, vdf, on='ts', suffixes=('_db', '_vis'))
            if merged.empty:
                print(f"  {year}-{month:02d}: No overlap")
                continue
            
            close_match_pct = 100 * (merged['close_db'] - merged['close_vis']).abs().lt(0.01).sum() / len(merged)
            vol_ratio = merged['volume_db'] / merged['volume_vis']
            
            result = {
                'month': f"{year}-{month:02d}",
                'bars': len(merged),
                'close_match_pct': close_match_pct,
                'vol_ratio_median': vol_ratio.median(),
                'vol_ratio_mean': vol_ratio.mean(),
            }
            results.append(result)
            print(f"  {year}-{month:02d}: bars={len(merged)}  close_match={close_match_pct:.1f}%  vol_ratio_median={vol_ratio.median():.2f}x")
        
        # Also check the DB internal volume level by month
        print(f"\n  DB internal volume stats by month (2025-04 to 2025-07):")
        for year, month in months_to_check:
            start_ts = f"{year}-{month:02d}-01T00:00:00"
            end_ts = f"{year}-{month+1:02d}-01T00:00:00" if month < 12 else f"{year}-12-31T23:59:59"
            db_df = get_db_data(sym, start_ts, end_ts)
            if db_df.empty:
                continue
            print(f"    {year}-{month:02d}: vol_median={db_df['volume'].median():.2f}  vol_mean={db_df['volume'].mean():.2f}  vol_max={db_df['volume'].max():.2f}")

if __name__ == '__main__':
    main()
