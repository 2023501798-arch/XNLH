"""Check server OI data across bug period and post-fix."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/alpha_os.db')

for sym in ['BTC', 'HYPE', 'ZEC']:
    # Check key time points: pre-bug (7/11), bug period (7/13, 7/24, 8/01), post-fix (8/03)
    checkpoints = ['2026-07-11', '2026-07-13', '2026-07-24', '2026-08-01', '2026-08-03']

    print(f'\n{"="*70}')
    print(f'  {sym} OI Data History')
    print(f'{"="*70}')
    print(f'  {"date":<14} {"oi (token amt)":>20} {"oi_value (USDT)":>20} {"correct?"}')

    for cp in checkpoints:
        rows = conn.execute(
            "SELECT ts, oi, oi_value FROM open_interest WHERE symbol=? AND ts LIKE ? ORDER BY ts LIMIT 1",
            (sym, f'{cp}%')
        ).fetchall()
        if rows:
            r = rows[0]
            oi = r[1] or 0
            oi_val = r[2] or 0
            # Heuristic: if oi_value < 1000 for BTC, it's token amount (wrong)
            # If oi_value > 1B for BTC, it's USDT value (correct)
            if sym == 'BTC':
                correct = 'USDT' if oi_val > 1e9 else ('TOKEN' if oi_val < 1e6 else '?')
            elif sym == 'HYPE':
                correct = 'USDT' if oi_val > 1e8 else ('TOKEN' if oi_val < 1e7 else '?')
            elif sym == 'ZEC':
                correct = 'USDT' if oi_val > 1e8 else ('TOKEN' if oi_val < 1e6 else '?')
            print(f'  {r[0]:<14} {oi:>20,.2f} {oi_val:>20,.2f} {correct}')
        else:
            print(f'  {cp:<14} {"(no data)":>20} {"(no data)":>20}')

    # Count rows in each period
    for period_name, start, end in [
        ('pre-bug (before 7/13)', '2026-01-01', '2026-07-13'),
        ('bug period (7/13-8/03)', '2026-07-13', '2026-08-03'),
        ('post-fix (after 8/03)', '2026-08-03', '2026-12-31'),
    ]:
        cnt = conn.execute(
            "SELECT COUNT(*) FROM open_interest WHERE symbol=? AND ts >= ? AND ts < ?",
            (sym, start, end)
        ).fetchone()[0]
        print(f'  {period_name}: {cnt} rows')

conn.close()
