#!/usr/bin/env python3
"""
对比 DB1 vs DB2 的价格来源:
1. DB1 vs DB2 价格差异模式 (是基差还是完全不同的数据)
2. 对比 Binance Futures API 实时价格
3. 检查 DB2 的 ohlcv_binance 表
"""
import sqlite3
import pandas as pd
import requests

DB1 = 'd:/XNLH/data/alpha_os.db'
DB2 = 'd:/XNLH/quant/data/alpha_os.db'

c1 = sqlite3.connect(DB1)
c2 = sqlite3.connect(DB2)

print("=" * 90)
print("  PRICE SOURCE INVESTIGATION")
print("=" * 90)

# 1. 检查 DB2 的 ohlcv_binance 表
print("\n  1. DB2 ohlcv_binance table:")
try:
    cols = c2.execute("PRAGMA table_info(ohlcv_binance)").fetchall()
    print(f"    Columns: {[(c[1], c[2]) for c in cols]}")
    row = c2.execute("SELECT COUNT(*) FROM ohlcv_binance").fetchone()
    print(f"    Rows: {row[0]}")
    sample = c2.execute("SELECT * FROM ohlcv_binance LIMIT 5").fetchall()
    for s in sample:
        print(f"    Sample: {s}")
    syms = c2.execute("SELECT DISTINCT symbol FROM ohlcv_binance").fetchall()
    print(f"    Symbols: {[s[0] for s in syms]}")
except Exception as e:
    print(f"    Error: {e}")

# 2. 对比 DB1 vs DB2 vs Binance Futures API
print(f"\n  2. DB1 vs DB2 vs Binance Futures API (klines):")

# 取 DB1 和 DB2 在特定时间点的 BTC 价格
for sym, binance_sym in [('BTC', 'BTCUSDT'), ('ETH', 'ETHUSDT')]:
    # 取 2024-01-15 00:00 UTC 附近的 1H K线
    for ts_str in ['2024-01-15 00:00', '2024-06-15 12:00']:
        # DB1
        r1 = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '{ts_str}%' LIMIT 1", c1)
        # DB2
        r2 = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '{ts_str}%' LIMIT 1", c2)
        
        print(f"\n    {sym} @ {ts_str}:")
        if not r1.empty:
            print(f"      DB1: open={r1['open'].iloc[0]:.2f} high={r1['high'].iloc[0]:.2f} low={r1['low'].iloc[0]:.2f} close={r1['close'].iloc[0]:.2f} vol={r1['volume'].iloc[0]:.0f}")
        if not r2.empty:
            print(f"      DB2: open={r2['open'].iloc[0]:.2f} high={r2['high'].iloc[0]:.2f} low={r2['low'].iloc[0]:.2f} close={r2['close'].iloc[0]:.2f} vol={r2['volume'].iloc[0]:.0f}")
        
        if not r1.empty and not r2.empty:
            cd = abs(r1['close'].iloc[0] - r2['close'].iloc[0]) / r2['close'].iloc[0] * 100
            vd = abs(r1['volume'].iloc[0] - r2['volume'].iloc[0]) / max(r2['volume'].iloc[0], 1) * 100
            print(f"      Close diff: {cd:.3f}%  Vol diff: {vd:.1f}%")

# 3. Volume 模式分析 — Spot vs Futures 的 volume 单位不同
print(f"\n  3. Volume pattern (Spot vs Futures detection):")
print(f"  (Futures volume = quote asset, Spot volume = base asset — 值差 10-100x)")
for sym in ['BTC', 'ETH']:
    # DB1
    v1 = c1.execute(f"SELECT AVG(volume) FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '2024-01%'").fetchone()[0]
    # DB2
    v2 = c2.execute(f"SELECT AVG(volume) FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '2024-01%'").fetchone()[0]
    ratio = v1 / v2 if v2 and v2 > 0 else 0
    print(f"    {sym} 2024-01 avg volume: DB1={v1:,.0f}  DB2={v2:,.0f}  ratio(DB1/DB2)={ratio:.4f}")
    
    # 2025-06
    v1b = c1.execute(f"SELECT AVG(volume) FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '2025-06%'").fetchone()[0]
    v2b = c2.execute(f"SELECT AVG(volume) FROM ohlcv_1h WHERE symbol='{sym}' AND ts LIKE '2025-06%'").fetchone()[0]
    ratio2 = v1b / v2b if v2b and v2b > 0 else 0
    print(f"    {sym} 2025-06 avg volume: DB1={v1b:,.0f}  DB2={v2b:,.0f}  ratio(DB1/DB2)={ratio2:.4f}")

# 4. 检查 DB2 是否有 5min 数据
print(f"\n  4. DB2 ohlcv_5m table:")
try:
    cols = c2.execute("PRAGMA table_info(ohlcv_5m)").fetchall()
    print(f"    Columns: {[(c[1], c[2]) for c in cols]}")
    row = c2.execute("SELECT COUNT(*) FROM ohlcv_5m").fetchone()
    print(f"    Rows: {row[0]}")
    syms = c2.execute("SELECT DISTINCT symbol FROM ohlcv_5m").fetchall()
    print(f"    Symbols: {[s[0] for s in syms]}")
    # 起止时间
    for s in syms:
        r = c2.execute(f"SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_5m WHERE symbol='{s[0]}'").fetchone()
        print(f"      {s[0]}: {r[0]} -> {r[1]} ({r[2]} rows)")
except Exception as e:
    print(f"    Error: {e}")

# 5. 检查 DB1 有没有 5min
print(f"\n  5. DB1 ohlcv_5m table:")
try:
    cols = c1.execute("PRAGMA table_info(ohlcv_5m)").fetchall()
    print(f"    Columns: {[(c[1], c[2]) for c in cols]}")
except:
    print(f"    DB1 does NOT have ohlcv_5m table")

c1.close()
c2.close()
print(f"\n{'='*90}")
print("  DONE.")
