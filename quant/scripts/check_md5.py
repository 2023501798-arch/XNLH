import os
import hashlib
import json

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

hashes = {}
base = '/opt/xnlh'
for f in files_to_check:
    path = os.path.join(base, f)
    if os.path.exists(path):
        with open(path, 'rb') as fp:
            hashes[f] = hashlib.md5(fp.read()).hexdigest()
    else:
        hashes[f] = 'MISSING'

print(json.dumps(hashes, indent=2))
