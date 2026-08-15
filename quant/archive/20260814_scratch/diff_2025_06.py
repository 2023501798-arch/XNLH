"""
逐条对比 shabi/ 和 data/ 两个DB在2025-06之后的差异
找出导致回测结果天差地别的根源
"""
import sqlite3
import pandas as pd
import numpy as np

DB1 = 'D:/XNLH/data/alpha_os.db'      # 本地 data/
DB2 = 'D:/XNLH/shabi/alpha_os.db'     # 服务器拉的

c1 = sqlite3.connect(DB1)
c2 = sqlite3.connect(DB2)

print("=" * 80)
print("  2025-06 之后逐条对比")
print("=" * 80)

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    print(f"\n{'='*60}")
    print(f"  {sym}")
    print(f"{'='*60}")

    # OHLCV 逐条对比
    r1 = c1.execute("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? AND ts >= '2025-06-01' ORDER BY ts", (sym,)).fetchall()
    r2 = c2.execute("SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol=? AND ts >= '2025-06-01' ORDER BY ts", (sym,)).fetchall()

    print(f"  OHLCV rows: DB1={len(r1)}, DB2={len(r2)}")

    # 找时间戳不一样的
    ts1 = set(r[0] for r in r1)
    ts2 = set(r[0] for r in r2)
    only_db1 = ts1 - ts2
    only_db2 = ts2 - ts1
    common = ts1 & ts2
    print(f"  Common timestamps: {len(common)}")
    if only_db1:
        print(f"  Only in DB1: {len(only_db1)} (e.g. {sorted(only_db1)[:3]})")
    if only_db2:
        print(f"  Only in DB2: {len(only_db2)} (e.g. {sorted(only_db2)[:3]})")

    # 对比共同时间戳的 close 价格
    d1 = {r[0]: r for r in r1}
    d2 = {r[0]: r for r in r2}

    price_diffs = []
    vol_diffs = []
    big_price_diffs = []

    for ts in sorted(common):
        r1_row = d1[ts]
        r2_row = d2[ts]
        close1, close2 = r1_row[4], r2_row[4]
        vol1, vol2 = r1_row[5], r2_row[5]

        if close2 > 0:
            pdiff = abs(close1 - close2) / close2 * 100
        else:
            pdiff = 0

        if vol2 > 0:
            vdiff = vol1 / vol2
        else:
            vdiff = 0

        price_diffs.append(pdiff)
        vol_diffs.append(vdiff)

        if pdiff > 0.5:
            big_price_diffs.append((ts, close1, close2, pdiff, vol1, vol2))

    print(f"  Price diff: mean={np.mean(price_diffs):.4f}%, max={np.max(price_diffs):.4f}%, >0.5%: {len(big_price_diffs)}")
    print(f"  Vol ratio: mean={np.mean(vol_diffs):.3f}, min={np.min(vol_diffs):.3f}, max={np.max(vol_diffs):.3f}")

    if big_price_diffs:
        print(f"  Big price diffs (>0.5%):")
        for ts, c1_val, c2_val, diff, v1, v2 in big_price_diffs[:10]:
            print(f"    {ts}: DB1={c1_val:.2f} DB2={c2_val:.2f} diff={diff:.2f}% vol: DB1={v1:.1f} DB2={v2:.1f}")

    # OI 逐条对比
    r1_oi = c1.execute("SELECT ts, oi_value FROM open_interest WHERE symbol=? AND ts >= '2025-06-01' ORDER BY ts", (sym,)).fetchall()
    r2_oi = c2.execute("SELECT ts, oi_value FROM open_interest WHERE symbol=? AND ts >= '2025-06-01' ORDER BY ts", (sym,)).fetchall()

    print(f"  OI rows: DB1={len(r1_oi)}, DB2={len(r2_oi)}")

    ts1_oi = set(r[0] for r in r1_oi)
    ts2_oi = set(r[0] for r in r2_oi)
    common_oi = ts1_oi & ts2_oi
    only_db1_oi = ts1_oi - ts2_oi
    only_db2_oi = ts2_oi - ts1_oi
    print(f"  OI common: {len(common_oi)}, only DB1: {len(only_db1_oi)}, only DB2: {len(only_db2_oi)}")

    d1_oi = {r[0]: r[1] for r in r1_oi}
    d2_oi = {r[0]: r[1] for r in r2_oi}

    oi_diffs = []
    big_oi_diffs = []
    for ts in sorted(common_oi):
        o1 = d1_oi[ts]
        o2 = d2_oi[ts]
        if o2 > 0:
            odiff = abs(o1 - o2) / o2 * 100
        else:
            odiff = 0
        oi_diffs.append(odiff)
        if odiff > 1.0:
            big_oi_diffs.append((ts, o1, o2, odiff))

    if oi_diffs:
        print(f"  OI diff: mean={np.mean(oi_diffs):.4f}%, max={np.max(oi_diffs):.4f}%, >1%: {len(big_oi_diffs)}")
        if big_oi_diffs:
            print(f"  Big OI diffs (>1%):")
            for ts, o1, o2, diff in big_oi_diffs[:10]:
                print(f"    {ts}: DB1={o1:,.0f} DB2={o2:,.0f} diff={diff:.2f}%")

c1.close()
c2.close()
