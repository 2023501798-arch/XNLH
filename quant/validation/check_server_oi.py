"""Check server OI data."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

for sym in ['BTC', 'HYPE', 'ZEC']:
    rows = conn.execute(
        'SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 5',
        (sym,)
    ).fetchall()
    print(f'\n{sym} OI (server, latest 5):')
    print(f'  {"ts":<28} {"oi":>20} {"oi_value":>20}')
    for r in rows:
        oi = r[1] or 0
        oi_val = r[2] or 0
        print(f'  {r[0]:<28} {oi:>20,.2f} {oi_val:>20,.2f}')

    # Check around fix date
    rows2 = conn.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts >= '2026-08-03' ORDER BY ts LIMIT 5",
        (sym,)
    ).fetchall()
    if rows2:
        print(f'\n{sym} OI (server, after fix 8/03):')
        for r in rows2:
            oi = r[1] or 0
            oi_val = r[2] or 0
            print(f'  {r[0]:<28} {oi:>20,.2f} {oi_val:>20,.2f}')

conn.close()
