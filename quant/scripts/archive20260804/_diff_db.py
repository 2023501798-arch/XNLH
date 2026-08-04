#!/usr/bin/env python3
"""Compare old DB (Aug 2) vs new DB (Aug 3) for backtest period."""
import sqlite3, hashlib

DB_OLD = r'D:\XNLH\data\alpha_os.db'       # Aug 2, 22:58
DB_NEW = r'D:\XNLH\quant\data\alpha_os.db'  # Aug 3, 07:59

for label, db_path in [('OLD (Aug 2)', DB_OLD), ('NEW (Aug 3)', DB_NEW)]:
    print(f"\n=== {label}: {db_path} ===")
    conn = sqlite3.connect(db_path)
    c = conn.cursor()
    
    for table in ['ohlcv_1h', 'open_interest']:
        for sym in ['BTC', 'HYPE', 'ZEC']:
            if table == 'ohlcv_1h':
                c.execute(f"SELECT ts, open, high, low, close, volume FROM {table} WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts")
            else:
                c.execute(f"SELECT ts, oi_value FROM {table} WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts")
            rows = c.fetchall()
            h = hashlib.md5(str(rows).encode()).hexdigest()
            print(f"  {table:>15} {sym:>5}: {len(rows):>6} rows  MD5={h}")
    conn.close()

# Now find the actual differences
print("\n=== DIFF DETAILS ===")
conn_old = sqlite3.connect(DB_OLD)
conn_new = sqlite3.connect(DB_NEW)

for table in ['ohlcv_1h', 'open_interest']:
    for sym in ['BTC', 'HYPE', 'ZEC']:
        if table == 'ohlcv_1h':
            cols = "ts, open, high, low, close, volume"
        else:
            cols = "ts, oi_value"
        
        c_old = conn_old.cursor()
        c_new = conn_new.cursor()
        
        c_old.execute(f"SELECT {cols} FROM {table} WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts")
        c_new.execute(f"SELECT {cols} FROM {table} WHERE symbol='{sym}' AND ts >= '2025-06-01' AND ts <= '2026-07-31' ORDER BY ts")
        
        old_rows = c_old.fetchall()
        new_rows = c_new.fetchall()
        
        if old_rows == new_rows:
            print(f"  {table} {sym}: IDENTICAL ({len(old_rows)} rows)")
        else:
            print(f"  {table} {sym}: DIFFERENT! old={len(old_rows)} new={len(new_rows)}")
            # Find specific differences
            old_dict = {r[0]: r[1:] for r in old_rows}
            new_dict = {r[0]: r[1:] for r in new_rows}
            
            diffs = 0
            for ts in sorted(set(old_dict.keys()) | set(new_dict.keys())):
                if ts not in new_dict:
                    if diffs < 5:
                        print(f"    REMOVED: {ts} {old_dict[ts]}")
                    diffs += 1
                elif ts not in old_dict:
                    if diffs < 5:
                        print(f"    ADDED:   {ts} {new_dict[ts]}")
                    diffs += 1
                elif old_dict[ts] != new_dict[ts]:
                    if diffs < 10:
                        print(f"    CHANGED: {ts}")
                        print(f"      old: {old_dict[ts]}")
                        print(f"      new: {new_dict[ts]}")
                    diffs += 1
            if diffs > 10:
                print(f"    ... and {diffs - 10} more differences")
            print(f"    Total differences: {diffs}")

conn_old.close()
conn_new.close()
