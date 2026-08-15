import sqlite3
import pandas as pd

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'ETH', 'ZEC']:
    print(f"\n{'='*30} {sym} OI Magnitude Transition {'='*30}")
    df = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn)
    df['ts'] = pd.to_datetime(df['ts'], format='mixed', utc=True)
    
    # Check percentage change in oi_value > 50% in 1 hour
    df['oi_chg'] = df['oi_value'].pct_change()
    big_jumps = df[df['oi_chg'].abs() > 0.5]
    print(f"Total big jumps (|chg| > 50%): {len(big_jumps)}")
    for idx, r in big_jumps.head(10).iterrows():
        prev_r = df.loc[idx-1]
        print(f"  {r['ts']}: prev={prev_r['oi_value']:,.2f} -> curr={r['oi_value']:,.2f} (chg={r['oi_chg']*100:+.1f}%)")

conn.close()
