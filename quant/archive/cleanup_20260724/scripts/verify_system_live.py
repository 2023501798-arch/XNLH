import sys
import os
import sqlite3
import json
from datetime import datetime, timezone

sys.path.insert(0, '/opt/xnlh')
sys.path.insert(0, '.')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data' if os.path.exists('/opt/xnlh/data') else 'data'

def main():
    print("=" * 60)
    print("        LIVE SYSTEM INTEGRITY VERIFICATION TEST        ")
    print("=" * 60)
    
    # 1. Test Alpha Engine Repeated Calls (Lock Check)
    print("\n[TEST 1: Alpha Engine Lock & Signal Deduplication Test]")
    from trading.alpha_engine import AlphaEngine
    engine = AlphaEngine()
    
    symbols = ['BTC', 'HYPE', 'ZEC']
    print("  -> First Call to generate_signals()...")
    signals_1 = engine.generate_signals(symbols)
    print(f"     Result 1: {[(s.symbol, s.direction.name) for s in signals_1]}")
    
    print("  -> Second Call immediately to generate_signals() (Simulating 10s poll)...")
    signals_2 = engine.generate_signals(symbols)
    print(f"     Result 2: {[(s.symbol, s.direction.name) for s in signals_2]}")
    
    if len(signals_2) == 0:
        print("  ✅ VERIFICATION PASSED: Deduplication lock successfully suppressed repeated signals!")
    else:
        print("  ❌ VERIFICATION FAILED: Repeated signals detected!")

    # 2. Check Decision Log Order & Timestamps
    print("\n[TEST 2: Decision Log Timestamp Order Verification]")
    from trading.db import get_connection
    with get_connection("trading_log.db") as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM decision_log ORDER BY ts DESC LIMIT 3").fetchall()
        print("  Top 3 Decision Log Entries:")
        for r in rows:
            print(f"     ts={r['ts']} | symbol={r['portfolio']} | risk={r['risk']} | score={r['score']}")
            
    # 3. Check Trades Table (No unclosed / None exit_price rows)
    print("\n[TEST 3: Closed Trades Table Hygiene Verification]")
    with get_connection("trading_log.db") as conn:
        conn.row_factory = sqlite3.Row
        null_exits = conn.execute("SELECT COUNT(*) FROM trades WHERE exit_price IS NULL").fetchone()[0]
        print(f"  Unclosed rows in trades table: {null_exits}")
        if null_exits == 0:
            print("  ✅ VERIFICATION PASSED: No unclosed trade entries contaminating history!")
        else:
            print("  ❌ VERIFICATION FAILED: Unclosed rows present in trades table!")

    print("\n" + "=" * 60)
    print("               VERIFICATION TEST COMPLETE              ")
    print("=" * 60)

if __name__ == '__main__':
    main()
