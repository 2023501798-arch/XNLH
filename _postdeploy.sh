#!/bin/bash
# 部署后验收探针 (只读; 用后即删)
DB=/opt/xnlh/data/trading_log.db
echo "=== [1] 服务与二进制 ==="
systemctl is-active xnlh-real xnlh-dashboard
sha256sum /opt/xnlh/bin/xnlh-real /opt/xnlh/bin/xnlh-ops | cut -c1-24,66-
echo
echo "=== [2] 引擎启动与池装载 (journal/trading.log 尾部) ==="
grep -aE "Engine\] Loaded|Dynamic pool rotation|Pool reload failed|Initial cycle|Boot" /opt/xnlh/data/logs/trading.log | tail -6
echo
echo "=== [3] 当前持仓 (最新快照批次) ==="
sqlite3 -header $DB "SELECT ts, symbol, size, entry_price, mark_price, ROUND(notional_pct,1) pct, equity FROM position_snapshots WHERE ts=(SELECT MAX(ts) FROM position_snapshots) ORDER BY symbol;"
echo
echo "=== [4] shadow_state 风控键 (两持仓) ==="
sqlite3 $DB "SELECT key, substr(value,1,60) FROM shadow_state WHERE key LIKE 'sl\_%' ESCAPE '\' OR key LIKE 'peak\_%' ESCAPE '\' OR key IN ('exposure_pct') ORDER BY key;"
echo
echo "=== [5] 最近事件 (开仓/SL) ==="
sqlite3 -header $DB "SELECT id, substr(timestamp,1,19), event_type, symbol, substr(data,1,70) FROM event_log ORDER BY id DESC LIMIT 10;"
echo
echo "=== [6] 最近信号 ==="
sqlite3 -header $DB "SELECT substr(ts,1,19), symbol, direction, status FROM signals ORDER BY rowid DESC LIMIT 10;"
echo
echo "=== [7] 链上挂单 (新 ops 二进制) ==="
cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops cancel-all 2>&1 | grep -vE "HL Client|WS Feed" | head -8
echo
echo "=== [8] 新 reconcile 全量 (验证两处修复) ==="
cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops reconcile 2>&1 | grep -vE "HL Client|WS Feed" | sed -n '1,28p'
echo
echo "=== [9] 心跳/doctor ==="
tail -2 /opt/xnlh/data/logs/heartbeat.log
tail -4 /opt/xnlh/data/logs/doctor.log
