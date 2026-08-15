import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
for t in ['open_interest', 'funding_rate']:
    try:
        cnt, mn, mx = conn.execute(f'SELECT COUNT(*), MIN(ts), MAX(ts) FROM {t}').fetchone()
        print(f'{t}: rows={cnt} range={mn} ~ {mx}')
        for s in ['HYPE', 'ZEC', 'ETH']:
            r = conn.execute(f"SELECT COUNT(*) FROM {t} WHERE symbol='{s}' AND ts >= '2026-07-01'").fetchone()[0]
            print(f'  {s}: {r} rows since 2026-07')
    except Exception as e:
        print(t, 'ERR', e)

rows = conn.execute("SELECT ts, oi_value FROM open_interest WHERE symbol='ETH' AND ts BETWEEN '2026-07-12' AND '2026-08-03' ORDER BY ts LIMIT 3").fetchall()
print('ETH oi @bug window sample:', rows)
rows = conn.execute("SELECT ts, rate FROM funding_rate WHERE symbol='ZEC' ORDER BY ts DESC LIMIT 2").fetchall()
print('ZEC funding latest:', rows)
conn.close()
