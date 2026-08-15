"""Find the exact hour of data splice — 2025-05 vs 2025-06 boundary."""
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
        print(f"  {sym} — Exact splice hour")
        print(f"{'='*80}")
        
        # Focus on 2025-05-31 to 2025-06-02
        df = get_db_data(sym, '2025-05-30T00:00:00', '2025-06-03T00:00:00')
        
        # Find the hour where volume jumps
        print(f"\n  All bars 2025-05-31 to 2025-06-02:")
        for _, r in df.iterrows():
            vol_str = f"{r['volume']:.2f}"
            marker = ""
            if r['volume'] > 100000 and sym == 'BTC':
                marker = " <<< JUMP"
            elif r['volume'] > 500000 and sym == 'ETH':
                marker = " <<< JUMP"
            print(f"    {r['ts']}  close={r['close']:.2f}  vol={vol_str}{marker}")
        
        # Also check: is the 2025-05 data real futures or spot?
        # Compare volume levels
        may_vol = df[df['ts'] < '2025-06-01T00:00:00']['volume'].median()
        jun_vol = df[df['ts'] >= '2025-06-01T00:00:00']['volume'].median()
        print(f"\n  May median vol: {may_vol:.2f}")
        print(f"  Jun median vol: {jun_vol:.2f}")
        print(f"  Jump ratio: {jun_vol/may_vol:.2f}x")

if __name__ == '__main__':
    main()
