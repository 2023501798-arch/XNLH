import sys
import os
import requests

sys.stdout.reconfigure(encoding='utf-8')

endpoints = [
    '/api/overview',
    '/api/signals',
    '/api/orders',
    '/api/trades',
    '/api/equity',
    '/api/position_monitor',
    '/api/health',
    '/api/factors',
    '/api/oi_history',
    '/api/system',
    '/api/system_status',
    '/api/reconciliation',
    '/api/data_center',
    '/api/system_config',
    '/api/ws_data',
    '/api/orderbook',
    '/api/risk_status',
    '/api/data_status'
]

base_url = 'http://127.0.0.1:5002'
auth = ('admin', 'dongerssxx.')

print("="*90)
print("=== XNLH Dashboard Web 看板全量 18+ 接口死角健康度巡检 ===")
print("="*90)

all_ok = True
for ep in endpoints:
    url = f"{base_url}{ep}"
    try:
        r = requests.get(url, auth=auth, timeout=5)
        status = r.status_code
        if status == 200:
            print(f"  - {ep:<30}: ✅ 200 OK  ({len(r.content)} bytes)")
        else:
            all_ok = False
            print(f"  - {ep:<30}: ❌ {status} Error")
    except Exception as e:
        all_ok = False
        print(f"  - {ep:<30}: ❌ 异常: {e}")

print("\n" + "="*90)
if all_ok:
    print("🎉【巡检判定】Web 看板所有后端 API 接口 HTTP 200 全部绿灯，无任何崩溃或隐藏死穴！")
else:
    print("⚠️【发现隐患】请检查上面标 ❌ 的端点！")
print("="*90)
