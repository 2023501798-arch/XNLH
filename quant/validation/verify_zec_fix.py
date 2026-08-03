"""Verify ZEC OI fix is correct across full history."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# Check ZEC at every hour on 7/12 to see if swap was consistent
print('ZEC 7/12 full day (after fix):')
rows = conn.execute("""
    SELECT ts, oi, oi_value FROM open_interest
    WHERE symbol='ZEC' AND ts LIKE '2026-07-12%'
    ORDER BY ts
""").fetchall()
for r in rows:
    oi = r[1] or 0
    oi_val = r[2] or 0
    ratio = oi_val / oi if oi > 0 else 0
    status = '✅' if ratio > 100 else ('❌' if ratio < 0.01 else '~')
    print(f'  {r[0]}  oi={oi:>20,.2f}  oi_value={oi_val:>20,.2f}  ratio={ratio:>10.4f}  {status}')

# Count how many ZEC rows pre-7/13 are correct vs incorrect
print('\nZEC pre-7/13 row count by status:')
total = conn.execute("SELECT COUNT(*) FROM open_interest WHERE symbol='ZEC' AND ts < '2026-07-13'").fetchone()[0]
correct = conn.execute("""
    SELECT COUNT(*) FROM open_interest
    WHERE symbol='ZEC' AND ts < '2026-07-13'
    AND oi_value > oi
""").fetchone()[0]
incorrect = conn.execute("""
    SELECT COUNT(*) FROM open_interest
    WHERE symbol='ZEC' AND ts < '2026-07-13'
    AND oi_value < oi AND oi_value > 0
""").fetchone()[0]
print(f'  Total: {total}')
print(f'  Correct (oi_value > oi): {correct}')
print(f'  Incorrect (oi_value < oi): {incorrect}')

# Check if there are different timestamp formats
print('\nTimestamp format check (ZEC 7/12):')
rows = conn.execute("""
    SELECT DISTINCT length(ts) as len, substr(ts, 1, 30) as sample
    FROM open_interest
    WHERE symbol='ZEC' AND ts LIKE '2026-07-12%'
    LIMIT 5
""").fetchall()
for r in rows:
    print(f'  length={r[0]}  sample={r[1]}')

conn.close()
