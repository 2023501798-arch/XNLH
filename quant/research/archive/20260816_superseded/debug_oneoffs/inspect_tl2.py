import sqlite3

conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
r = conn.execute("SELECT MIN(ts), MAX(ts), COUNT(*) FROM ohlcv_1h WHERE symbol='BTC'").fetchone()
print('BTC 1h:', r)
n_days = None
if r[0] and r[1]:
    from datetime import datetime
    d1 = datetime.fromisoformat(r[0].replace('T', ' '))
    d2 = datetime.fromisoformat(r[1].replace('T', ' '))
    n_days = (d2 - d1).days
print('days:', n_days)
oi = conn.execute("SELECT COUNT(*) FROM open_interest WHERE symbol='BTC'").fetchone()
fr = conn.execute("SELECT COUNT(*) FROM funding_rate WHERE symbol='BTC'").fetchone()
print('OI rows:', oi, 'FR rows:', fr)
conn.close()
