import sys
sys.path.insert(0, '/opt/xnlh')
import os
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

from trading.strategy_config import UNIVERSE
from trading.regime_gate import regime_gate

status = regime_gate.get_status()
print("=== Regime Gate Status ===")
for sym, s in status.items():
    act = s.get('activity')
    ic = s.get('ic_7d')
    ic_sm = s.get('ic_smooth')
    act_str = f"{act*100:.3f}%" if act else "N/A"
    ic_str = f"{ic:.4f}" if ic else "N/A"
    ic_sm_str = f"{ic_sm:.4f}" if ic_sm else "N/A"
    print(f"  {sym}: state={s['state']}  activity={act_str}  IC={ic_str}  IC_smooth={ic_sm_str}")

tradeable = [s for s in status if status[s]['state'] == 'ACTIVE']
print(f"\nTradeable: {tradeable if tradeable else 'None (all dormant)'}")

for sym in UNIVERSE:
    allowed = regime_gate.check(sym)
    print(f"  check({sym}) = {allowed}")
