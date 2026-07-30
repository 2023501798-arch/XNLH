"""
Test BTC Flat Execution Path
============================
Simulates Engine tick and inspects why BTC FLAT signal closes or retains position.
"""
import sys
import os
import sqlite3
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, '/opt/xnlh')

from trading.alpha_engine import AlphaEngine
from trading.models import Direction

def main():
    conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
    alpha = AlphaEngine()
    
    sig = alpha._compute_signal(conn, 'BTC')
    conn.close()

    print("=================== LIVE ALPHA ENGINE FOR BTC ===================")
    if sig:
        print(f"BTC Signal: Direction={sig.direction.name} | Score={sig.score:.6f} | Reason={sig.reason}")
    else:
        print("BTC Signal: None (Signal locked or returned None)")

if __name__ == '__main__':
    main()
