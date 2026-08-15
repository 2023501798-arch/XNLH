import sqlite3, sys
sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect(r'd:/XNLH/data/us_stocks.db')

for row in conn.execute('SELECT symbol, COUNT(*), MIN(ts), MAX(ts) FROM ohlcv_1h GROUP BY symbol'):
    print(f'{row[0]}: {row[1]} bars | {row[2]} .. {row[3]}')

print()
for sym in ['SNDK', 'MU']:
    hrs = [r[0] for r in conn.execute(
        f"SELECT DISTINCT substr(ts,12,2) FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY 1")]
    print(f'{sym} hour-of-day (UTC): {hrs}')

    dows = {}
    for (ts,) in conn.execute(f"SELECT ts FROM ohlcv_1h WHERE symbol='{sym}'"):
        from datetime import datetime
        d = datetime.strptime(ts, '%Y-%m-%d %H:%M:%S')
        dows[d.strftime('%a')] = dows.get(d.strftime('%a'), 0) + 1
    print(f'{sym} weekday dist: {dows}')

    vols = list(conn.execute(
        f'SELECT MIN(volume), MAX(volume), AVG(volume) FROM ohlcv_1h WHERE symbol=?', (sym,)))[0]
    print(f'{sym} volume min/max/avg: {vols[0]:.0f} / {vols[1]:.0f} / {vols[2]:.0f}')
    print()

# Anchor check: last US close vs current binance price
print('--- anchor check (last bar each symbol) ---')
for sym in ['SNDK', 'MU', 'NVDA', 'SOXL']:
    row = list(conn.execute(
        "SELECT ts, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts DESC LIMIT 1", (sym,)))[0]
    print(f'{sym}: last US close {row[1]} @ {row[0]} UTC')
