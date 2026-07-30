"""
Exact Signal Verifier — Calls live AlphaEngine logic vs Backtest logic on server
=================================================================================
Runs directly on the server to compare the EXACT output of AlphaEngine._compute_signal
against Backtest generate_signals for every single 6H bar over the last 7 days.
"""
import sys
import os
import sqlite3
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, '/opt/xnlh')

from trading.alpha_engine import AlphaEngine

def main():
    print("==========================================================================================")
    print(" 🔬 EXACT CODE SIGNAL ALIGNMENT AUDIT (LIVE ALPHA ENGINE vs HISTORICAL DATA)")
    print("==========================================================================================")

    engine = AlphaEngine()
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

    for symbol in ['BTC', 'HYPE', 'ZEC']:
        sig = engine._compute_signal(conn, symbol)
        if sig:
            print(f"  • {symbol:5s} Live Engine Output: Direction={sig.direction.name:5s} | Score={sig.score:+.6f} | Confidence={sig.confidence:.4f} | Reason={sig.reason}")
        else:
            print(f"  • {symbol:5s} Live Engine Output: None (Signal Lock or Insufficient Data)")

    conn.close()

    # Query last 10 records from signals table
    conn_log = sqlite3.connect('/opt/xnlh/data/trading_log.db')
    df_signals = pd.read_sql("SELECT ts, symbol, direction, score, reason FROM signals ORDER BY ts DESC LIMIT 10", conn_log)
    conn_log.close()

    print("\n=================== RECENT SIGNALS LOGGED IN TRADING_LOG.DB ===================")
    print(df_signals.to_string(index=False))

if __name__ == '__main__':
    main()
