"""直接对比 DB1 (data/) 和 DB2 (quant/data/) 的 BTC 数据"""
import sqlite3

DB1 = 'd:/XNLH/data/alpha_os.db'        # DB1 — 之前说是 spot
DB2 = 'd:/XNLH/quant/data/alpha_os.db'  # DB2 — 我刚拉了 futures 覆盖

for label, db in [('DB1 (data/)', DB1), ('DB2 (quant/data/)', DB2)]:
    conn = sqlite3.connect(db)
    print(f"\n{'='*60}")
    print(f"  {label}")
    print(f"  Path: {db}")
    print(f"{'='*60}")

    # 表列表
    tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
    print(f"  Tables: {[t[0] for t in tables]}")

    # BTC OHLCV
    r = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='BTC'").fetchone()
    print(f"  BTC OHLCV: {r[0]} rows | {r[1]} -> {r[2]}")

    # BTC volume samples
    for month in ['2022-06', '2023-06', '2024-01', '2024-06', '2025-06']:
        v = conn.execute(
            f"SELECT AVG(volume) FROM ohlcv_1h WHERE symbol='BTC' AND ts LIKE '{month}%'"
        ).fetchone()[0]
        # 取一条样本
        sample = conn.execute(
            f"SELECT ts, open, close, volume FROM ohlcv_1h WHERE symbol='BTC' AND ts LIKE '{month}%' LIMIT 1"
        ).fetchone()
        if v:
            print(f"    {month}: avg_vol={v:,.0f} | sample: {sample}")
        else:
            print(f"    {month}: NO DATA")

    # ETH
    r = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol='ETH'").fetchone()
    print(f"  ETH OHLCV: {r[0]} rows | {r[1]} -> {r[2]}")
    v = conn.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol='ETH' AND ts LIKE '2024-01%'").fetchone()[0]
    print(f"    ETH 2024-01 avg_vol: {v:,.0f}" if v else "    ETH 2024-01: NO DATA")

    # OI
    r = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol='BTC'").fetchone()
    print(f"  BTC OI: {r[0]} rows | {r[1]} -> {r[2]}")

    conn.close()
