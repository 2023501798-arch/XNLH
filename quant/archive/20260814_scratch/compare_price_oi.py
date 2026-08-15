"""对比 DB1 和 DB2 的 BTC 价格 + OI 值，找出真正的差异"""
import sqlite3

DB1 = 'd:/XNLH/data/alpha_os.db'
DB2 = 'd:/XNLH/quant/data/alpha_os.db'

conn1 = sqlite3.connect(DB1)
conn2 = sqlite3.connect(DB2)

print("=== BTC OHLCV 价格对比 (同一时间戳) ===")
print(f"{'Timestamp':<28} {'DB1 close':>12} {'DB2 close':>12} {'Diff':>10}")
print("-" * 65)

# 采样几个不同时期的时间戳
for month in ['2022-06-01T00:00:00', '2023-06-01T00:00:00', '2024-01-01T00:00:00',
              '2024-06-01T00:00:00', '2025-06-01T00:00:00', '2026-01-01T00:00:00']:
    r1 = conn1.execute("SELECT close FROM ohlcv_1h WHERE symbol='BTC' AND ts=?", (month,)).fetchone()
    r2 = conn2.execute("SELECT close FROM ohlcv_1h WHERE symbol='BTC' AND ts=?", (month,)).fetchone()
    if r1 and r2:
        diff = r2[0] - r1[0]
        print(f"  {month:<26} {r1[0]:>12.2f} {r2[0]:>12.2f} {diff:>+10.2f}")
    else:
        print(f"  {month:<26} {str(r1):>12} {str(r2):>12}")

print("\n=== BTC OI 值对比 (同一时间戳) ===")
print(f"{'Timestamp':<28} {'DB1 OI':>15} {'DB2 OI':>15} {'Diff':>15}")
print("-" * 70)

for month in ['2022-06-01T00:00:00', '2023-06-01T00:00:00', '2024-01-01T00:00:00',
              '2024-06-01T00:00:00', '2025-06-01T00:00:00', '2026-01-01T00:00:00']:
    r1 = conn1.execute("SELECT oi_value FROM open_interest WHERE symbol='BTC' AND ts=?", (month,)).fetchone()
    r2 = conn2.execute("SELECT oi_value FROM open_interest WHERE symbol='BTC' AND ts=?", (month,)).fetchone()
    if r1 and r2:
        diff = r2[0] - r1[0]
        print(f"  {month:<26} {r1[0]:>15,.0f} {r2[0]:>15,.0f} {diff:>+15,.0f}")
    else:
        print(f"  {month:<26} DB1={'has' if r1 else 'none':>6} DB2={'has' if r2 else 'none':>6}")

print("\n=== ETH OHLCV 价格对比 ===")
for month in ['2022-06-01T00:00:00', '2024-01-01T00:00:00', '2025-06-01T00:00:00']:
    r1 = conn1.execute("SELECT close FROM ohlcv_1h WHERE symbol='ETH' AND ts=?", (month,)).fetchone()
    r2 = conn2.execute("SELECT close FROM ohlcv_1h WHERE symbol='ETH' AND ts=?", (month,)).fetchone()
    if r1 and r2:
        diff = r2[0] - r1[0]
        print(f"  {month:<26} DB1={r1[0]:>10.2f} DB2={r2[0]:>10.2f} diff={diff:>+.2f}")

print("\n=== ETH OI 值对比 ===")
for month in ['2022-06-01T00:00:00', '2024-01-01T00:00:00', '2025-06-01T00:00:00']:
    r1 = conn1.execute("SELECT oi_value FROM open_interest WHERE symbol='ETH' AND ts=?", (month,)).fetchone()
    r2 = conn2.execute("SELECT oi_value FROM open_interest WHERE symbol='ETH' AND ts=?", (month,)).fetchone()
    if r1 and r2:
        diff = r2[0] - r1[0]
        print(f"  {month:<26} DB1={r1[0]:>15,.0f} DB2={r2[0]:>15,.0f} diff={diff:>+.0f}")

print("\n=== ZEC 数据对比 ===")
for table in ['ohlcv_1h', 'open_interest']:
    r1 = conn1.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {table} WHERE symbol='ZEC'").fetchone()
    r2 = conn2.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {table} WHERE symbol='ZEC'").fetchone()
    print(f"  {table}: DB1={r1[0]} rows ({r1[1]} -> {r1[2]})")
    print(f"  {table}: DB2={r2[0]} rows ({r2[1]} -> {r2[2]})")

print("\n=== HYPE 数据对比 ===")
for table in ['ohlcv_1h', 'open_interest']:
    r1 = conn1.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {table} WHERE symbol='HYPE'").fetchone()
    r2 = conn2.execute(f"SELECT COUNT(*), MIN(ts), MAX(ts) FROM {table} WHERE symbol='HYPE'").fetchone()
    print(f"  {table}: DB1={r1[0]} rows ({r1[1]} -> {r1[2]})")
    print(f"  {table}: DB2={r2[0]} rows ({r2[1]} -> {r2[2]})")

conn1.close()
conn2.close()
