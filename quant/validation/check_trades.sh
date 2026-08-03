#!/bin/bash
echo "=== Trades with full timestamps ==="
sqlite3 -header -separator '|' /opt/xnlh/data/trading_log.db "
SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, exit_type, entry_time, exit_time
FROM trades
WHERE trade_id NOT LIKE 'RECON_%'
ORDER BY exit_time DESC
LIMIT 15;"

echo ""
echo "=== Current UTC time ==="
date -u

echo ""
echo "=== Next 6H bar ==="
python3 -c "
from datetime import datetime, timezone, timedelta
now = datetime.now(timezone.utc)
next_6h = (now.replace(hour=(now.hour // 6 + 1) * 6, minute=0, second=0, microsecond=0))
if next_6h.day != now.day:
    next_6h = next_6h + timedelta(days=1)
print(f'Now: {now.strftime(\"%Y-%m-%d %H:%M:%S\")} UTC')
print(f'Next 6H bar: {next_6h.strftime(\"%Y-%m-%d %H:%M:%S\")} UTC')
print(f'Wait: {(next_6h - now).total_seconds() / 60:.0f} min')
"

echo ""
echo "=== Latest OI data check ==="
sqlite3 -header -separator '|' /opt/xnlh/data/alpha_os.db "
SELECT symbol, ts, oi, oi_value FROM open_interest
WHERE ts LIKE '2026-08-03T1%' 
ORDER BY ts DESC LIMIT 6;"
