#!/usr/bin/env python3
"""
对比两个 alpha_os.db 的差异
DB1: d:/XNLH/data/alpha_os.db (42.8MB)
DB2: d:/XNLH/quant/data/alpha_os.db (61.6MB)
"""
import sqlite3
import pandas as pd
import numpy as np

DB1 = 'd:/XNLH/data/alpha_os.db'
DB2 = 'd:/XNLH/quant/data/alpha_os.db'

print("=" * 90)
print("  DB DIFF: d:/XNLH/data/ (42.8MB)  vs  d:/XNLH/quant/data/ (61.6MB)")
print("=" * 90)

for label, db in [('DB1 (data/)', DB1), ('DB2 (quant/data/)', DB2)]:
    conn = sqlite3.connect(db)
    for tbl in ['ohlcv_1h', 'open_interest']:
        row = conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()
        rng = conn.execute(f"SELECT MIN(ts), MAX(ts) FROM {tbl}").fetchone()
        syms = conn.execute(f"SELECT DISTINCT symbol FROM {tbl}").fetchall()
        print(f"\n  {label} {tbl}:")
        print(f"    Rows: {row[0]}")
        print(f"    Range: {rng[0]} -> {rng[1]}")
        print(f"    Symbols: {[s[0] for s in syms]}")
        
        for sym in [s[0] for s in syms]:
            r = conn.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {tbl} WHERE symbol='{sym}'").fetchone()
            print(f"      {sym}: {r[0]} rows, {r[1]} -> {r[2]}")
    conn.close()

# 逐标的对比价格差异
print(f"\n{'='*90}")
print("  PRICE DIFFERENCES (sample timestamps)")
print(f"{'='*90}")

c1 = sqlite3.connect(DB1)
c2 = sqlite3.connect(DB2)

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    # 抽样: 每年取几个点
    for ts_sample in ['2022-06-15 12:00', '2023-03-15 00:00', '2024-01-15 00:00', 
                      '2024-12-15 00:00', '2025-03-15 00:00']:
        q = f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '{ts_sample}%' LIMIT 1"
        r1 = c1.execute(q).fetchone()
        r2 = c2.execute(q).fetchone()
        
        if r1 or r2:
            ts1 = r1[0] if r1 else "---"
            ts2 = r2[0] if r2 else "---"
            c1_close = r1[4] if r1 else None
            c2_close = r2[4] if r2 else None
            c1_vol = r1[5] if r1 else None
            c2_vol = r2[5] if r2 else None
            
            diff = ""
            if c1_close and c2_close:
                pd_diff = abs(c1_close - c2_close) / c2_close * 100
                diff = f"close diff={c1_close - c2_close:+.1f} ({pd_diff:.3f}%)"
            if c1_vol and c2_vol:
                vdiff = abs(c1_vol - c2_vol) / max(c2_vol, 1) * 100
                diff += f"  vol diff={c1_vol - c2_vol:+.0f} ({vdiff:.1f}%)"
            
            print(f"  {sym} {ts_sample}: DB1 close={c1_close} vol={c1_vol}  |  DB2 close={c2_close} vol={c2_vol}  |  {diff}")

# OI 值对比
print(f"\n{'='*90}")
print("  OI VALUE DIFFERENCES (sample timestamps)")
print(f"{'='*90}")

for sym in ['BTC', 'ETH', 'ZEC']:
    for ts_sample in ['2022-06-15 12:00', '2023-03-15 00:00', '2024-01-15 00:00',
                      '2024-12-15 00:00', '2025-03-15 00:00']:
        q = f"SELECT ts, oi_value FROM open_interest WHERE symbol='{sym}' AND ts LIKE '{ts_sample}%' LIMIT 1"
        r1 = c1.execute(q).fetchone()
        r2 = c2.execute(q).fetchone()
        
        oi1 = r1[1] if r1 else None
        oi2 = r2[1] if r2 else None
        
        diff = ""
        if oi1 and oi2:
            pd_diff = abs(oi1 - oi2) / oi2 * 100
            diff = f"diff={oi1 - oi2:+,.0f} ({pd_diff:.2f}%)"
        
        print(f"  {sym} {ts_sample}: DB1 OI={oi1}  |  DB2 OI={oi2}  |  {diff}")

# 检查列结构差异
print(f"\n{'='*90}")
print("  TABLE SCHEMA")
print(f"{'='*90}")
for label, conn in [('DB1', c1), ('DB2', c2)]:
    for tbl in ['ohlcv_1h', 'open_interest']:
        cols = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
        print(f"  {label} {tbl} columns: {[(c[1], c[2]) for c in cols]}")

# 检查 DB2 是否有 DB1 没有的表
for label, conn in [('DB1', c1), ('DB2', c2)]:
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    print(f"\n  {label} tables: {[t[0] for t in tables]}")

c1.close()
c2.close()
print(f"\n{'='*90}")
print("  DONE.")
