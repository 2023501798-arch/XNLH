import sqlite3
c = sqlite3.connect('d:/XNLH/quant/data/alpha_os.db')
rows = c.execute("SELECT substr(ts,1,7) as ym, COUNT(*) FROM ohlcv_1h WHERE symbol='ETH' GROUP BY ym ORDER BY ym").fetchall()
print('ETH months:')
for ym, cnt in rows:
    flag = ' *** LOW ***' if cnt < 600 else ''
    print(f'  {ym}: {cnt}{flag}')
c.close()
