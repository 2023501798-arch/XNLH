"""Fix remaining 18 ZEC rows where oi_value < oi (still swapped)."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

# Find all remaining incorrect rows
rows = conn.execute("""
    SELECT ts, oi, oi_value FROM open_interest
    WHERE symbol='ZEC' AND ts < '2026-07-13'
    AND oi_value < oi AND oi_value > 0
""").fetchall()

print(f'Found {len(rows)} incorrect rows:')
for r in rows:
    print(f'  {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}')

# Swap them
if rows:
    conn.execute("""
        UPDATE open_interest
        SET oi = oi_value,
            oi_value = oi
        WHERE symbol = 'ZEC'
          AND ts < '2026-07-13'
          AND oi_value < oi
          AND oi_value > 0
    """)
    conn.commit()
    print(f'\nSwapped {len(rows)} rows')

    # Verify
    remaining = conn.execute("""
        SELECT COUNT(*) FROM open_interest
        WHERE symbol='ZEC' AND ts < '2026-07-13'
        AND oi_value < oi AND oi_value > 0
    """).fetchone()[0]
    print(f'Remaining incorrect: {remaining}')

    # Show fixed rows
    print('\nFixed rows:')
    for r in rows:
        row = conn.execute(
            "SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ZEC' AND ts=?",
            (r[0],)
        ).fetchone()
        ratio = row[2] / row[1] if row[1] > 0 else 0
        status = '✅' if ratio > 100 else '❌'
        print(f'  {row[0]}  oi={row[1]:>15,.2f}  oi_value={row[2]:>20,.2f}  ratio={ratio:>8.1f}  {status}')
else:
    print('All rows already correct!')

conn.close()
