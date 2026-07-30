"""
Verify Timestamp Alignment Shift between Live Logs and 6H Bar Times
====================================================================
"""
import sqlite3
import pandas as pd

def main():
    conn_os = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn_log.row_factory = sqlite3.Row

    # Fetch all BTC signals from live log
    signals = conn_log.execute("SELECT ts, symbol, direction, score FROM signals WHERE symbol='BTC' ORDER BY rowid DESC LIMIT 15").fetchall()
    
    # Fetch 6H factor history from alpha_os
    limit = 100 * 6
    oi = pd.read_sql('SELECT ts, oi_value FROM open_interest WHERE symbol="BTC" ORDER BY ts DESC LIMIT ?', conn_os, params=(limit,))
    oi['ts'] = pd.to_datetime(oi['ts'])
    oi = oi.set_index('ts').sort_index()
    oi_1h = oi.resample('1h').last().dropna()
    oi_6h = oi_1h.resample('6h').last().dropna()
    factor = oi_6h['oi_value'].pct_change(1).dropna()

    print("=================== LIVE SIGNALS VS 6H BAR FACTORS ===================")
    for s in signals:
        live_ts = s['ts']
        live_score = s['score']
        
        # Find closest matching factor value in historical 6H series
        diffs = (factor - live_score).abs()
        best_match_ts = diffs.idxmin()
        best_match_val = factor.loc[best_match_ts]
        diff_val = abs(best_match_val - live_score)

        print(f"Live TS: {live_ts[:19]} | Live Score: {live_score:+.6f} ==> Matched 6H Bar: [{best_match_ts}] Score: {best_match_val:+.6f} (Diff: {diff_val:.8f})")

    conn_os.close()
    conn_log.close()

if __name__ == '__main__':
    main()
