"""Quick OI data check."""
import sqlite3

conn = sqlite3.connect('D:/XNLH/data/alpha_os.db')

for sym in ['BTC', 'HYPE', 'ZEC']:
    rows = conn.execute(
        'SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? ORDER BY ts DESC LIMIT 5',
        (sym,)
    ).fetchall()
    print(f'\n{sym} OI 最近5条:')
    print(f'  {"ts":<28} {"oi":>15} {"oi_value":>15} {"ratio(oi_val/oi)":>15}')
    for r in rows:
        oi = r[1] or 0
        oi_val = r[2] or 0
        ratio = oi_val / oi if oi > 0 else 0
        print(f'  {r[0]:<28} {oi:>15,.2f} {oi_val:>15,.2f} {ratio:>15,.1f}')

    # Also check around the fix date
    rows2 = conn.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts >= '2026-07-12' AND ts <= '2026-07-15' ORDER BY ts LIMIT 5",
        (sym,)
    ).fetchall()
    print(f'\n{sym} OI 修复前 (7/12-7/15):')
    for r in rows2:
        oi = r[1] or 0
        oi_val = r[2] or 0
        ratio = oi_val / oi if oi > 0 else 0
        print(f'  {r[0]:<28} {oi:>15,.2f} {oi_val:>15,.2f} {ratio:>15,.1f}')

conn.close()
