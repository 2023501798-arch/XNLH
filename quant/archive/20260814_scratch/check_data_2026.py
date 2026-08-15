"""Check data completeness for 2026.1.1-7.31 backtest."""
import sqlite3
import pandas as pd

DB_PATH = r"D:\XNLH\data\alpha_os.db"
conn = sqlite3.connect(DB_PATH)

start = "2026-01-01"
end = "2026-07-31 23:59:59"

for sym in ["ETH", "ZEC", "HYPE"]:
    # OHLCV
    df = pd.read_sql(f"SELECT ts FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '{start}' AND ts <= '{end}' ORDER BY ts", conn)
    expected_h = 7 * 31 * 24 + 28 * 24  # Jan-Jul 2026: 31+28+31+30+31+30+31 = 212 days * 24 = 5088
    print(f"{sym} OHLCV: {len(df)} rows, {df['ts'].min() if len(df) else 'N/A'} -> {df['ts'].max() if len(df) else 'N/A'}")
    
    # Check for gaps
    if len(df) > 1:
        ts = pd.to_datetime(df['ts'])
        diffs = ts.diff().dropna()
        gaps = diffs[diffs != pd.Timedelta(hours=1)]
        if len(gaps) > 0:
            print(f"  GAPS: {len(gaps)} gaps found")
            for i, (idx, g) in enumerate(gaps.items()):
                if i < 5:
                    print(f"    {ts.iloc[idx-1]} -> {ts.iloc[idx]} (gap={g})")
        else:
            print(f"  No gaps - data is continuous")
    
    # OI
    oi = pd.read_sql(f"SELECT ts FROM open_interest WHERE symbol='{sym}' AND ts >= '{start}' AND ts <= '{end}' ORDER BY ts", conn)
    print(f"{sym} OI: {len(oi)} rows, {oi['ts'].min() if len(oi) else 'N/A'} -> {oi['ts'].max() if len(oi) else 'N/A'}")
    
    # Check OI gaps
    if len(oi) > 1:
        ts_oi = pd.to_datetime(oi['ts'])
        diffs_oi = ts_oi.diff().dropna()
        gaps_oi = diffs_oi[diffs_oi != pd.Timedelta(hours=1)]
        if len(gaps_oi) > 0:
            print(f"  OI GAPS: {len(gaps_oi)} gaps found")
            for i, (idx, g) in enumerate(gaps_oi.items()):
                if i < 5:
                    print(f"    {ts_oi.iloc[idx-1]} -> {ts_oi.iloc[idx]} (gap={g})")
        else:
            print(f"  No OI gaps - data is continuous")

conn.close()
