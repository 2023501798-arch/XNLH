"""
对比旧数据(被覆盖前)和新数据的差异
现在 DB 已经被 Futures K 线覆盖了，但 OI 表没动
检查 OI 表的数据范围和来源
"""
import sqlite3
import pandas as pd

DB = 'd:/XNLH/quant/data/alpha_os.db'
conn = sqlite3.connect(DB)

# 1. OHLCV 表 — 现在是 Futures K 线
print("=== ohlcv_1h 表 (新 Futures K 线) ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = conn.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()
    if r[0] > 0:
        vol = conn.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE '2024-01%'", (sym,)).fetchone()[0]
        print(f"  {sym}: {r[0]} rows | {r[1]} -> {r[2]} | 2024-01 avg vol={vol}")

# 2. OI 表 — 没有被覆盖
print("\n=== open_interest 表 (原始 OI) ===")
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = conn.execute('SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?', (sym,)).fetchone()
    if r[0] > 0:
        # 看几个样本值
        samples = conn.execute("SELECT ts, oi_value FROM open_interest WHERE symbol=? ORDER BY ts LIMIT 3", (sym,)).fetchall()
        print(f"  {sym}: {r[0]} rows | {r[1]} -> {r[2]}")
        for s in samples:
            print(f"    {s[0]} = {s[1]}")

# 3. 关键问题：OHLCV 的时间范围 vs OI 的时间范围
print("\n=== 时间范围对齐检查 ===")
for sym in ['BTC', 'ETH', 'ZEC']:
    ohlcv_range = conn.execute('SELECT MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()
    oi_range = conn.execute('SELECT MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?', (sym,)).fetchone()
    if ohlcv_range[0] and oi_range[0]:
        # 交集起点
        overlap_start = max(ohlcv_range[0], oi_range[0])
        overlap_end = min(ohlcv_range[1], oi_range[1])
        print(f"  {sym}:")
        print(f"    OHLCV: {ohlcv_range[0]} -> {ohlcv_range[1]}")
        print(f"    OI:    {oi_range[0]} -> {oi_range[1]}")
        print(f"    Overlap: {overlap_start} -> {overlap_end}")

# 4. OI 数据频率检查
print("\n=== OI 数据频率 (BTC 最近 100 条) ===")
rows = conn.execute("SELECT ts FROM open_interest WHERE symbol='BTC' ORDER BY ts DESC LIMIT 100").fetchall()
if len(rows) > 2:
    from datetime import datetime
    tss = [datetime.fromisoformat(r[0].replace('T', ' ')) for r in rows]
    diffs = [(tss[i] - tss[i+1]).total_seconds() / 3600 for i in range(len(tss)-1)]
    print(f"  Time gaps (hours): min={min(diffs):.1f}, max={max(diffs):.1f}, mode={max(set(diffs), key=diffs.count):.1f}")

# 5. 检查 OI 值的量级 — 这是合约 OI 还是现货?
print("\n=== OI 值量级 (BTC 2024-01) ===")
rows = conn.execute("SELECT ts, oi_value FROM open_interest WHERE symbol='BTC' AND ts LIKE '2024-01%' ORDER BY ts LIMIT 5").fetchall()
for r in rows:
    print(f"  {r[0]} = {r[1]:,.0f}")

print("\n=== OI 值量级 (ETH 2024-01) ===")
rows = conn.execute("SELECT ts, oi_value FROM open_interest WHERE symbol='ETH' AND ts LIKE '2024-01%' ORDER BY ts LIMIT 5").fetchall()
for r in rows:
    print(f"  {r[0]} = {r[1]:,.0f}")

# 6. 检查 OI 和 OHLCV 的 join 情况 — build_signal 内部做 inner join
print("\n=== build_signal inner join 后的有效数据量 ===")
for sym in ['BTC', 'ETH', 'ZEC']:
    # 模拟 build_signal 的 inner join
    r = conn.execute(f"""
        SELECT COUNT(*) FROM (
            SELECT DISTINCT ohlcv.ts FROM ohlcv_1h ohlcv
            INNER JOIN open_interest oi ON ohlcv.ts = oi.ts AND ohlcv.symbol = oi.symbol
            WHERE ohlcv.symbol = ?
        )
    """, (sym,)).fetchone()
    ohlcv_count = conn.execute('SELECT COUNT(*) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()[0]
    oi_count = conn.execute('SELECT COUNT(*) FROM open_interest WHERE symbol=?', (sym,)).fetchone()[0]
    print(f"  {sym}: OHLCV={ohlcv_count}, OI={oi_count}, join={r[0]}")

conn.close()
