"""Find the exact splice point in alpha_os.db by comparing volume level shift."""
import sqlite3
import pandas as pd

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

def main():
    for sym in ['BTC', 'ETH']:
        print(f"\n{'='*80}")
        print(f"  {sym} — Find exact splice point")
        print(f"{'='*80}")
        
        # Get data from 2025-04 to 2025-07
        df = get_db_data(sym, '2025-04-01T00:00:00', '2025-07-31T23:59:59')
        df['vol_rolling'] = df['volume'].rolling(24, min_periods=1).median()
        
        # Find where volume jumps >5x
        df['vol_ratio'] = df['vol_rolling'] / df['vol_rolling'].shift(24)
        
        # Find the biggest jump
        jumps = df[df['vol_ratio'] > 3].copy()
        if not jumps.empty:
            print(f"\n  Volume jumps >3x (24h rolling median ratio):")
            # Show first few jumps
            for _, r in jumps.head(5).iterrows():
                print(f"    {r['ts']}  vol={r['volume']:.2f}  rolling_24h_median={r['vol_rolling']:.2f}  ratio={r['vol_ratio']:.2f}")
            
            # The splice is around the first big jump
            splice_ts = jumps.iloc[0]['ts']
            print(f"\n  >>> Splice point detected: {splice_ts}")
            
            # Show data around the splice
            before = df[df['ts'] < splice_ts].tail(5)
            after = df[df['ts'] >= splice_ts].head(5)
            
            print(f"\n  BEFORE splice (last 5 bars):")
            for _, r in before.iterrows():
                print(f"    {r['ts']}  close={r['close']:.2f}  vol={r['volume']:.2f}")
            
            print(f"\n  AFTER splice (first 5 bars):")
            for _, r in after.iterrows():
                print(f"    {r['ts']}  close={r['close']:.2f}  vol={r['volume']:.2f}")
            
            # Also check if close prices are continuous
            if not before.empty and not after.empty:
                last_close_before = before.iloc[-1]['close']
                first_close_after = after.iloc[0]['close']
                gap_pct = abs(first_close_after - last_close_before) / last_close_before * 100
                print(f"\n  Close gap at splice: {last_close_before:.2f} -> {first_close_after:.2f} ({gap_pct:.2f}%)")
        
        # Also show daily volume summary
        df['date'] = df['ts'].dt.date
        daily = df.groupby('date').agg({'volume': 'sum', 'close': 'last'}).reset_index()
        # Show days around the splice
        if not jumps.empty:
            splice_date = splice_ts.date()
            idx = daily[daily['date'] == splice_date].index[0]
            print(f"\n  Daily volume around splice:")
            for _, r in daily.iloc[max(0,idx-3):idx+4].iterrows():
                print(f"    {r['date']}  vol_sum={r['volume']:.2f}  close={r['close']:.2f}")

if __name__ == '__main__':
    main()
