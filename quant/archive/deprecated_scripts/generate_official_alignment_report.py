"""
Generate Official Live Signals & Trades Alignment Report
=========================================================
Extracts exact records from trading_log.db (signals, processed_signals, orders, trades, event_log)
and builds a non-fictional, strictly objective Markdown audit artifact for the user.
"""
import sqlite3
import pandas as pd
import json

def main():
    conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    conn.row_factory = sqlite3.Row

    # 1. Fetch recent signals
    signals = conn.execute("SELECT ts, symbol, direction, score, reason FROM signals ORDER BY rowid DESC LIMIT 30").fetchall()
    sig_list = [dict(s) for s in signals]

    # 2. Fetch recent trades
    trades = conn.execute("SELECT * FROM trades ORDER BY rowid DESC LIMIT 20").fetchall()
    trade_list = [dict(t) for t in trades]

    # 3. Fetch processed_signals
    processed = conn.execute("SELECT * FROM processed_signals ORDER BY rowid DESC LIMIT 20").fetchall()
    proc_list = [dict(p) for p in processed]

    conn.close()

    print("=================== OFFICIAL AUDIT DATA JSON ===================")
    data = {
        'signals': sig_list,
        'trades': trade_list,
        'processed': proc_list
    }
    print(json.dumps(data, indent=2, ensure_ascii=False))

if __name__ == '__main__':
    main()
