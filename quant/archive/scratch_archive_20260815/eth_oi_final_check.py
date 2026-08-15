import sqlite3
conn = sqlite3.connect(r'd:\XNLH\data\alpha_os.db')
rows = conn.execute("""
    SELECT MIN(oi_value), MAX(oi_value), AVG(oi_value), COUNT(*)
    FROM open_interest WHERE symbol='ETH' AND ts >= '2026-07-12T05' AND ts <= '2026-08-03'
""").fetchone()
print(f'ETH oi_value in 07-12~08-03: min={rows[0]:,.0f} max={rows[1]:,.0f} avg={rows[2]:,.0f} n={rows[3]}')

sub = conn.execute("""
    SELECT ts, oi_value FROM open_interest
    WHERE symbol='ETH' AND ts >= '2026-07-12T05' AND ts <= '2026-08-03' AND oi_value < 1000000000
    ORDER BY ts LIMIT 12
""").fetchall()
print(f'rows below 1B: {len(sub)}')
for r in sub:
    print(' ', r[0], f'{r[1]:,.0f}')

sub2 = conn.execute("""
    SELECT ts, oi_value FROM open_interest
    WHERE symbol='ETH' AND ts >= '2026-07-13' AND ts <= '2026-07-29'
    ORDER BY ts
""").fetchall()
vals = [r[1] for r in sub2]
print(f'\n07-13~07-29 deep window: n={len(vals)} min={min(vals):,.0f} max={max(vals):,.0f} median={sorted(vals)[len(vals)//2]:,.0f}')
for r in sub2[:4] + sub2[-4:]:
    print(' ', r[0], f'{r[1]:,.0f}')
conn.close()
