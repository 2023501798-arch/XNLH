import sqlite3
conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
rows = conn.execute("SELECT ts FROM open_interest WHERE symbol='BTC' ORDER BY ts DESC LIMIT 5").fetchall()
print('Latest BTC OI timestamps:')
for r in rows:
    print(r[0])
rows2 = conn.execute("SELECT ts FROM open_interest WHERE symbol='BTC' AND ts >= '2026-08-02 23:00' AND ts <= '2026-08-03 03:00' ORDER BY ts").fetchall()
print('\nBTC OI timestamps around 00:00 UTC Aug 3:')
for r in rows2:
    print(r[0])
conn.close()
