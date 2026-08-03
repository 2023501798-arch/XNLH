#!/bin/bash
echo "=== Equity ==="
sqlite3 /opt/xnlh/data/trading_log.db "SELECT ts, equity FROM equity ORDER BY rowid DESC LIMIT 3;"

echo ""
echo "=== Trade Stats (excl RECON) ==="
sqlite3 /opt/xnlh/data/trading_log.db "SELECT COUNT(*), SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END), SUM(CASE WHEN pnl<=0 THEN 1 ELSE 0 END), ROUND(SUM(pnl),2) FROM trades WHERE exit_price IS NOT NULL AND pnl IS NOT NULL AND trade_id NOT LIKE 'RECON_%';"

echo ""
echo "=== Recent 10 Closed Trades ==="
sqlite3 -header -column /opt/xnlh/data/trading_log.db "SELECT substr(trade_id,1,12) as tid, symbol, direction, ROUND(entry_price,4) as entry, ROUND(exit_price,4) as exit, ROUND(pnl,4) as pnl, exit_type, substr(entry_time,1,16) as entry_ts, substr(exit_time,1,16) as exit_ts FROM trades WHERE exit_price IS NOT NULL AND trade_id NOT LIKE 'RECON_%' ORDER BY exit_time DESC LIMIT 10;"

echo ""
echo "=== Open Positions ==="
sqlite3 /opt/xnlh/data/trading_log.db "SELECT symbol, side, size, entry_price FROM shadow_positions;"

echo ""
echo "=== Signal Locks ==="
sqlite3 /opt/xnlh/data/trading_log.db "SELECT key, value FROM shadow_state WHERE key LIKE 'last_signal_hour_%';"

echo ""
echo "=== Peak Prices ==="
sqlite3 /opt/xnlh/data/trading_log.db "SELECT key, value FROM shadow_state WHERE key LIKE 'peak_price_%';"

echo ""
echo "=== Recent Logs (last 30) ==="
tail -30 /opt/xnlh/data/logs/trading.log
