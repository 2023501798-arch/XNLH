#!/bin/bash
echo "=== Services ==="
systemctl is-active xnlh-real xnlh-dashboard xnlh-data 2>/dev/null

echo "=== Last 10 log lines ==="
tail -10 /opt/xnlh/data/logs/trading.log 2>/dev/null

echo "=== DB row counts ==="
/opt/xnlh/.venv/bin/python -c "
import sqlite3
c = sqlite3.connect('/opt/xnlh/data/alpha_os.db')
for sym in ['SNDK', 'SPCX']:
    n = c.execute('SELECT COUNT(1) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()[0]
    last = c.execute('SELECT MAX(ts) FROM ohlcv_1h WHERE symbol=?', (sym,)).fetchone()[0]
    print(f'{sym}: {n} bars, last={last}')
c.close()
"

echo "=== Trading log DB ==="
/opt/xnlh/.venv/bin/python -c "
import sqlite3
c = sqlite3.connect('/opt/xnlh/data/trading_log.db')
tables = c.execute('SELECT name FROM sqlite_master WHERE type=\"table\"').fetchall()
print('tables:', [t[0] for t in tables])
for t in ['trades', 'signals', 'shadow_state', 'shadow_positions']:
    try:
        n = c.execute(f'SELECT COUNT(1) FROM {t}').fetchone()[0]
        print(f'  {t}: {n} rows')
    except:
        print(f'  {t}: N/A')
c.close()
"
