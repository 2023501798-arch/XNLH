"""
Diagnose Root Cause of Live vs Backtest Score Mismatch
======================================================
Investigates why Live Score and Backtest Score differ significantly for 2026-07-25 02:00 UTC and earlier.
"""
import sqlite3
import pandas as pd
import numpy as np

def main():
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    # Fetch last 10 signals from trading_log.db
    signals = conn_log.execute("SELECT * FROM signals ORDER BY rowid DESC LIMIT 10").fetchall()
    print("=================== LIVE SIGNALS IN TRADING_LOG.DB ===================")
    for s in signals:
        print(f"TS: {s['ts']} | Symbol: {s['symbol']:5s} | Dir: {s['direction']:5s} | Score: {s['score']:+.6f} | Reason: {s['reason']}")

    print("\n=================== INVESTIGATING BTC AT 2026-07-25 02:00 UTC ===================")
    # 1. Backtest calculation method
    limit = (24 + 48) * 6
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol="BTC" ORDER BY ts DESC LIMIT ?', conn_os, params=(limit,))
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()

    # Method A: Direct 6h resample on raw 5-minute data (OLD ALPHA_ENGINE METHOD)
    oi_6h_old = oi.resample('6h').last().dropna()
    factor_old = oi_6h_old['oi_value'].pct_change(1)
    print(f"Old AlphaEngine Method 6H Tail Factors:\n{factor_old.tail(4)}")

    # Method B: 1H resample then 6H resample (NEW ALIGNED METHOD)
    oi_1h = oi.resample('1h').last().dropna()
    oi_6h_new = oi_1h.resample('6h').last().dropna()
    factor_new = oi_6h_new['oi_value'].pct_change(1)
    print(f"\nNew Aligned Method 6H Tail Factors:\n{factor_new.tail(4)}")

    # Method C: What raw 5-min OI changes were happening around 02:00:11 UTC?
    oi_around_02 = pd.read_sql(
        'SELECT ts, oi_value FROM open_interest WHERE symbol="BTC" AND ts >= "2026-07-25 01:50:00" AND ts <= "2026-07-25 02:10:00" ORDER BY ts',
        conn_os
    )
    print(f"\nRaw OI around 02:00 UTC:\n{oi_around_02}")

    conn_os.close()
    conn_log.close()

if __name__ == '__main__':
    main()
