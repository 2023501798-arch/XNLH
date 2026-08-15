"""对比 D:\XNLH\shabi 和 D:\XNLH\data 两个 alpha_os.db"""
import sqlite3

DB1 = 'D:/XNLH/data/alpha_os.db'      # 本地 data/
DB2 = 'D:/XNLH/shabi/alpha_os.db'     # 服务器拉的

c1 = sqlite3.connect(DB1)
c2 = sqlite3.connect(DB2)

print('=' * 80)
print(f'  DB1: {DB1}')
print(f'  DB2: {DB2}')
print('=' * 80)

# 1. 表列表
t1 = [t[0] for t in c1.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
t2 = [t[0] for t in c2.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
print(f'\nDB1 tables: {t1}')
print(f'DB2 tables: {t2}')

# 2. OHLCV 对比
print('\n=== OHLCV 行数和范围 ===')
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r1 = c1.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    r2 = c2.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    print(f'  {sym}: DB1={r1[0]} rows ({r1[1]} -> {r1[2]}) | DB2={r2[0]} rows ({r2[1]} -> {r2[2]})')

# 3. Volume 对比
print('\n=== Volume 对比 ===')
for sym in ['BTC', 'ETH']:
    for m in ['2022-06', '2024-01', '2025-06']:
        v1 = c1.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE ?", (sym, f'{m}%')).fetchone()[0]
        v2 = c2.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE ?", (sym, f'{m}%')).fetchone()[0]
        ratio = v1/v2 if v2 and v2 > 0 else 0
        print(f'  {sym} {m}: DB1={v1:,.0f} | DB2={v2:,.0f} | ratio={ratio:.3f}')

# 4. 价格对比
print('\n=== 价格对比 ===')
for sym in ['BTC', 'ETH']:
    for ts in ['2022-06-01T00:00:00', '2024-01-01T00:00:00', '2025-06-01T00:00:00']:
        p1 = c1.execute("SELECT close FROM ohlcv_1h WHERE symbol=? AND ts=?", (sym, ts)).fetchone()
        p2 = c2.execute("SELECT close FROM ohlcv_1h WHERE symbol=? AND ts=?", (sym, ts)).fetchone()
        if p1 and p2:
            diff = abs(p1[0] - p2[0]) / p2[0] * 100 if p2[0] > 0 else 0
            print(f'  {sym} {ts}: DB1={p1[0]:.2f} | DB2={p2[0]:.2f} | diff={diff:.4f}%')
        else:
            print(f'  {sym} {ts}: DB1={p1} | DB2={p2}')

# 5. OI 对比
print('\n=== OI 行数和范围 ===')
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r1 = c1.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    r2 = c2.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    print(f'  {sym}: DB1={r1[0]} rows ({r1[1]} -> {r1[2]}) | DB2={r2[0]} rows ({r2[1]} -> {r2[2]})')

# 6. OI 值对比
print('\n=== OI 值对比 ===')
for sym in ['BTC', 'ETH']:
    for ts in ['2022-06-01T00:00:00', '2024-01-01T00:00:00', '2025-06-01T00:00:00']:
        o1 = c1.execute("SELECT oi_value FROM open_interest WHERE symbol=? AND ts=?", (sym, ts)).fetchone()
        o2 = c2.execute("SELECT oi_value FROM open_interest WHERE symbol=? AND ts=?", (sym, ts)).fetchone()
        if o1 and o2:
            diff = abs(o1[0] - o2[0])
            print(f'  {sym} {ts}: DB1={o1[0]:,.0f} | DB2={o2[0]:,.0f} | diff={diff:,.0f}')
        else:
            print(f'  {sym} {ts}: DB1={o1} | DB2={o2}')

c1.close()
c2.close()
