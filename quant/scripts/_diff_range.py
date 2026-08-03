#!/usr/bin/env python3
"""Find exact date range of data corruption in old DB."""
import sqlite3

DB_OLD = r'D:\XNLH\data\alpha_os.db'
DB_NEW = r'D:\XNLH\quant\data\alpha_os.db'

conn_old = sqlite3.connect(DB_OLD)
conn_new = sqlite3.connect(DB_NEW)

for sym in ['BTC', 'HYPE', 'ZEC']:
    c_old = conn_old.cursor()
    c_new = conn_new.cursor()
    
    c_old.execute(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts")
    c_new.execute(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts")
    
    old_rows = c_old.fetchall()
    new_rows = c_new.fetchall()
    
    old_dict = {r[0]: r[1:] for r in old_rows}
    new_dict = {r[0]: r[1:] for r in new_rows}
    
    diffs = []
    for ts in sorted(set(old_dict.keys()) | set(new_dict.keys())):
        if ts not in new_dict:
            diffs.append(('REMOVED', ts))
        elif ts not in old_dict:
            diffs.append(('ADDED', ts))
        elif old_dict[ts] != new_dict[ts]:
            diffs.append(('CHANGED', ts))
    
    if diffs:
        first_diff = diffs[0][1]
        last_diff = diffs[-1][1]
        # Count by month
        from collections import Counter
        by_month = Counter()
        for _, ts in diffs:
            by_month[ts[:7]] += 1
        
        print(f"\n{sym}: {len(diffs)} differences")
        print(f"  First: {first_diff}")
        print(f"  Last:  {last_diff}")
        print(f"  By month:")
        for m in sorted(by_month.keys()):
            print(f"    {m}: {by_month[m]} diffs")
    else:
        print(f"\n{sym}: IDENTICAL")

conn_old.close()
conn_new.close()
