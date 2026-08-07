"""Check what entry_time actually looks like in the trades table."""
import sqlite3

conn = sqlite3.connect('/opt/xnlh/data/trading_log.db')

# Check the most recent trades and their entry_time format
rows = conn.execute("""
    SELECT trade_id, symbol, entry_time, exit_time, exit_type,
           typeof(entry_time), typeof(exit_time)
    FROM trades
    WHERE trade_id NOT LIKE 'RECON_%'
    ORDER BY exit_time DESC LIMIT 10
""").fetchall()

print('Recent trades entry_time / exit_time analysis:')
for r in rows:
    print(f'  {r[0][:8]} {r[1]:5} entry={r[2]:30} exit={r[3]:30} type_e={r[5]} type_x={r[6]} exit_type={r[4]}')

# Check if entry_time looks like a bar timestamp vs actual time
print('\nEntry time pattern analysis:')
for r in rows:
    entry = r[2] or ''
    exit_t = r[3] or ''
    # Check if entry time ends with :08.xxxxxx (suggesting datetime.now())
    # or ends with :00:00 (suggesting bar timestamp)
    if ':08.' in entry or ':06.' in entry or ':07.' in entry:
        pattern = 'datetime.now()'
    elif entry.endswith('T00:00:00') or entry.endswith('T06:00:00') or entry.endswith('T12:00:00') or entry.endswith('T18:00:00'):
        pattern = 'bar_timestamp'
    else:
        pattern = '???'
    print(f'  {r[0][:8]} {r[1]:5} entry={entry[:25]} → {pattern}')

conn.close()
