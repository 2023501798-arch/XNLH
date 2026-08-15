import sqlite3
c = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    r = c.execute("SELECT COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h WHERE symbol=?", (sym,)).fetchone()
    v = c.execute("SELECT AVG(volume) FROM ohlcv_1h WHERE symbol=? AND ts LIKE '2024-01%'", (sym,)).fetchone()[0]
    print(f"{sym}: {r[0]} rows | {r[1]} -> {r[2]} | 2024-01 vol={v}")
c.close()
