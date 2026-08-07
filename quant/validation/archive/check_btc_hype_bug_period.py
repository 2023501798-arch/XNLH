"""Check if BTC/HYPE OI data from 7/12-8/3 is still corrupted."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

for symbol in ['BTC', 'HYPE', 'ZEC']:
    print(f'\n=== {symbol} OI data 7/10 - 8/3 (hourly samples) ===')
    rows = conn.execute("""
        SELECT ts, oi, oi_value FROM open_interest
        WHERE symbol=? AND ts >= '2026-07-10' AND ts <= '2026-08-03'
        AND ts LIKE '%T00:00:00%'
        ORDER BY ts
    """, (symbol,)).fetchall()
    
    for r in rows:
        oi = r[1] or 0
        oi_val = r[2] or 0
        ratio = oi_val / oi if oi > 0 else 0
        # BTC ratio should be ~62000, HYPE ~52, ZEC ~480
        if ratio > 10:
            status = '✅ USDT'
        elif ratio > 0.5 and ratio < 2:
            status = '❌ SAME (bug)'
        elif ratio < 0.1:
            status = '❌ SWAPPED'
        else:
            status = '???'
        print(f'  {r[0]}  oi={oi:>20,.2f}  oi_value={oi_val:>20,.2f}  ratio={ratio:>10.2f}  {status}')

conn.close()
