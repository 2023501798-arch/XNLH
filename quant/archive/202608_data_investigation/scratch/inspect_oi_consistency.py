import sqlite3
import pandas as pd
import numpy as np

conn = sqlite3.connect('d:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'ETH']:
    print(f"\n{'='*30} {sym} OI Inspection {'='*30}")
    df_oi = pd.read_sql(f"SELECT ts, oi, oi_value FROM open_interest WHERE symbol='{sym}' ORDER BY ts", conn)
    df_oi['ts'] = pd.to_datetime(df_oi['ts'], format='mixed', utc=True)
    df_oi['year'] = df_oi['ts'].dt.year
    
    for yr, grp in df_oi.groupby('year'):
        oi_val = grp['oi_value']
        oi_contracts = grp['oi']
        # check zeros, nans, stagnant values
        zeros = (oi_val <= 0).sum()
        chg = oi_val.pct_change()
        volatility_of_oi = chg.std()
        mean_oi = oi_val.mean()
        
        # Check ratio of oi_value / oi (which should equal price)
        df_oh = pd.read_sql(f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '{yr}-01-01' AND ts < '{yr+1}-01-01'", conn)
        df_oh['ts'] = pd.to_datetime(df_oh['ts'], format='mixed', utc=True)
        m = pd.merge(grp, df_oh, on='ts', how='inner')
        if not m.empty and 'oi' in m.columns and m['oi'].mean() > 0:
            implied_price = (m['oi_value'] / m['oi']).mean()
            actual_price = m['close'].mean()
            price_ratio = implied_price / actual_price if actual_price > 0 else 0
        else:
            implied_price = 0
            actual_price = 0
            price_ratio = 0
            
        print(f"  {yr}: rows={len(grp)} | Mean OI_Value=${mean_oi/1e6:,.1f}M | OI_chg std={volatility_of_oi:.4f} | Zeros={zeros} | Implied/Actual Price Ratio={price_ratio:.3f}")

conn.close()
