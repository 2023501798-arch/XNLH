import os
import sys
import hashlib
import json
import subprocess

sys.stdout.reconfigure(encoding='utf-8')

files_to_check = [
    "trading/signal_builder.py",
    "trading/alpha_engine.py",
    "trading/engine.py",
    "trading/drawdown_monitor.py",
    "trading/exchange.py",
    "trading/order_manager.py",
    "trading/db.py",
    "trading/models.py",
    "backtest/engine.py",
    "backtest_cli.py",
    "run_real.py",
    "run_datacollect.py",
    "agent_hub_cli.py",
    "agent_hub/__init__.py",
    "agent_hub/bus.py",
    "agent_hub/db.py",
    "agent_hub/handoff.py",
    "agent_hub/lifecycle.py",
    "agent_hub/registry.py"
]

# 1. 计算本地 MD5
local_hashes = {}
base_local = r'd:\XNLH\quant'
for f in files_to_check:
    path = os.path.join(base_local, f.replace('/', '\\'))
    if os.path.exists(path):
        with open(path, 'rb') as fp:
            local_hashes[f] = hashlib.md5(fp.read()).hexdigest()
    else:
        local_hashes[f] = 'MISSING'

# 2. 从云端拉取云端 MD5
cmd = 'ssh -i ~/.ssh/xnlh-new -p 2222 -o StrictHostKeyChecking=no ubuntu@43.160.193.84 "/opt/xnlh/.venv/bin/python /opt/xnlh/scripts/check_md5.py"'
res = subprocess.run(cmd, capture_output=True, text=True, shell=True)

try:
    cloud_hashes = json.loads(res.stdout.strip())
except Exception as e:
    print(f"解析云端输出失败: {e}\n输出为: {res.stdout}\n错误为: {res.stderr}")
    cloud_hashes = {}

print("="*90)
print("=== 本地 (d:\\XNLH\\quant) vs 云端 (/opt/xnlh) 核心文件 MD5 物理同步全量对比 ===")
print("="*90)

all_match = True
for f in files_to_check:
    l_hash = local_hashes.get(f, 'MISSING')
    c_hash = cloud_hashes.get(f, 'MISSING')
    is_match = (l_hash == c_hash and l_hash != 'MISSING')
    if not is_match:
        all_match = False
    icon = "✅ 100% 一致" if is_match else f"❌ 不一致 (本地: {l_hash[:8]} vs 云端: {c_hash[:8]})"
    print(f"  - {f:<30}: {icon}")

print("\n" + "="*90)
if all_match:
    print("🎉【终极判定】本地与云端所有 19 个核心代码模块与架构文件已实现 100% 绝对物理镜像同步！")
else:
    print("⚠️【发现差异】请根据上述提示重新 SCP 同步！")
print("="*90)
