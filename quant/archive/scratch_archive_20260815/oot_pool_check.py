import sqlite3, sys
sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect(r'd:/XNLH/data/semiconductor_data.db')

W_START, W_END = '2026-04-11', '2026-07-03'
for sym in ['SNDK', 'MU']:
    rows = conn.execute(
        f"SELECT ts, close FROM ohlcv_1h WHERE symbol='{sym}' "
        f"AND ts >= '{W_START}' AND ts <= '{W_END}' ORDER BY ts ASC").fetchall()
    up = down = chop = 0
    for i in range(30, len(rows) - 24, 2):
        r24 = (rows[i + 24][1] / rows[i][1] - 1.0) * 100
        if r24 >= 2.5: up += 1
        elif r24 <= -2.5: down += 1
        elif abs(r24) <= 1.2: chop += 1
    print(f'{sym}: bars={len(rows)} | up={up} down={down} chop={chop} (th 2.5/1.2)')
conn.close()
