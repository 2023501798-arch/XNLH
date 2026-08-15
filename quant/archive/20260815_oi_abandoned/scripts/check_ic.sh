#!/bin/bash
source /opt/xnlh/.env
curl -s -u "$DASHBOARD_USER:$DASHBOARD_PASS" http://localhost:5002/api/ic_scanner
echo ""
echo "==="
curl -s -u "$DASHBOARD_USER:$DASHBOARD_PASS" http://localhost:5002/api/health
