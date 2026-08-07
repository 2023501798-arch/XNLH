"""
Fix ZEC OI data: swap oi and oi_value for rows before 2026-07-13.

Problem: Before 7/13, ZEC's oi_value column stored token amount instead of USDT value.
         The oi and oi_value columns are swapped for ZEC pre-7/13 data.

Fix: For ZEC rows where ts < '2026-07-13', swap oi and oi_value.

Safety: Backup first, verify before/after, only touch ZEC pre-7/13 rows.
"""
import sqlite3
import shutil
from datetime import datetime

DB_PATH = '/opt/xnlh/data/alpha_os.db'
BACKUP_PATH = f'/opt/xnlh/data/alpha_os.db.bak_zec_fix_{datetime.now().strftime("%Y%m%d_%H%M%S")}'

# Step 1: Backup
print(f'Step 1: Backing up to {BACKUP_PATH}')
shutil.copy2(DB_PATH, BACKUP_PATH)
print(f'  Done. Size: {shutil.os.path.getsize(BACKUP_PATH):,} bytes')

conn = sqlite3.connect(DB_PATH)

# Step 2: Count affected rows
count = conn.execute(
    "SELECT COUNT(*) FROM open_interest WHERE symbol='ZEC' AND ts < '2026-07-13'"
).fetchone()[0]
print(f'\nStep 2: ZEC rows before 2026-07-13: {count}')

# Step 3: Show sample before fix
print(f'\nStep 3: Sample BEFORE fix:')
rows = conn.execute(
    "SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ZEC' AND ts < '2026-07-13' ORDER BY ts LIMIT 3"
).fetchall()
for r in rows:
    print(f'  {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}')

# Step 4: Swap oi and oi_value for ZEC pre-7/13
print(f'\nStep 4: Swapping oi <-> oi_value for ZEC pre-7/13...')
conn.execute("""
    UPDATE open_interest
    SET oi = oi_value,
        oi_value = oi
    WHERE symbol = 'ZEC'
      AND ts < '2026-07-13'
""")
conn.commit()
print(f'  Swapped {count} rows')

# Step 5: Verify after fix
print(f'\nStep 5: Sample AFTER fix:')
rows = conn.execute(
    "SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ZEC' AND ts < '2026-07-13' ORDER BY ts LIMIT 3"
).fetchall()
for r in rows:
    print(f'  {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}')

# Step 6: Verify continuity at boundary (7/12 → 7/13)
print(f'\nStep 6: Boundary check (7/12 → 7/13):')
rows = conn.execute("""
    SELECT ts, oi, oi_value FROM open_interest
    WHERE symbol='ZEC' AND ts >= '2026-07-12T20:00:00' AND ts <= '2026-07-13T05:00:00'
    ORDER BY ts
""").fetchall()
for r in rows:
    print(f'  {r[0]}  oi={r[1]:,.2f}  oi_value={r[2]:,.2f}')

# Step 7: Full verification
print(f'\nStep 7: Full verification (monthly samples):')
for month in ['2026-01', '2026-03', '2026-05', '2026-07-01', '2026-07-12', '2026-07-13', '2026-08-01', '2026-08-03']:
    rows = conn.execute(
        "SELECT ts, oi, oi_value FROM open_interest WHERE symbol='ZEC' AND ts LIKE ? ORDER BY ts LIMIT 1",
        (f'{month}%',)
    ).fetchall()
    if rows:
        r = rows[0]
        oi = r[1] or 0
        oi_val = r[2] or 0
        # ZEC price ~$400-500, so oi_value (USDT) should be ~400x oi (token)
        ratio = oi_val / oi if oi > 0 else 0
        status = '✅' if ratio > 100 else '❌'
        print(f'  {r[0]}  oi={oi:>15,.2f}  oi_value={oi_val:>20,.2f}  ratio={ratio:>8.1f}  {status}')

conn.close()
print(f'\nDone. Backup at: {BACKUP_PATH}')
