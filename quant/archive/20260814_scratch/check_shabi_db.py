import sqlite3

DB = 'D:/XNLH/shabi/alpha_os.db'
conn = sqlite3.connect(DB)

print('=' * 70)
print(f'  DB: {DB}')
print('=' * 70)

# 表列表
tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
print(f'Tables: {[t[0] for t in tables]}')

# OHLCV
print('\n=== ohlcv_1h ===')
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    if r[0] > 0:
        v = conn.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE '2024-01%'", (sym,)).fetchone()[0]
        print(f'  {sym}: {r[0]} rows | {r[1]} -> {r[2]} | 2024-01 avg vol={v}')

# OI
print('\n=== open_interest ===')
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = conn.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM open_interest WHERE symbol=?", (sym,)).fetchone()
    if r[0] > 0:
        print(f'  {sym}: {r[0]} rows | {r[1]} -> {r[2]}')

# 价格样本
print('\n=== BTC price samples ===')
for m in ['2022-06-01T00:00:00', '2024-01-01T00:00:00', '2025-06-01T00:00:00']:
    r = conn.execute("SELECT close FROM ohlcv_1h WHERE symbol='BTC' AND ts=?", (m,)).fetchone()
    print(f'  {m}: close={r[0] if r else "NONE"}')

# Volume 对比 — 关键判断 spot vs futures
print('\n=== Volume 量级 (判断 spot vs futures) ===')
for sym in ['BTC', 'ETH']:
    for m in ['2022-06', '2024-01', '2025-06']:
        v = conn.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE ?", (sym, f'{m}%')).fetchone()[0]
        print(f'  {sym} {m}: avg vol = {v:,.0f}' if v else f'  {sym} {m}: NO DATA')

conn.close()
