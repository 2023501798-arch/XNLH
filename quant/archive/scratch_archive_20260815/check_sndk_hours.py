import sqlite3, sys
sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
rows = conn.execute("SELECT ts, volume FROM ohlcv_1h WHERE symbol='SNDK' AND ts >= '2026-08-10' AND ts <= '2026-08-11' ORDER BY ts").fetchall()
print('SNDK 24h window (2026-08-10):')
for ts, vol in rows:
    hour = ts[11:13]
    in_session = '13' <= hour <= '20'
    flag = '*** MARKET' if in_session else '          '
    print(f'  {ts}  vol={vol:>10.0f}  {flag}')
conn.close()
