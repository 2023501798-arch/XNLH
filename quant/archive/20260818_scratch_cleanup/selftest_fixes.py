"""P0/P1 修复验证 — ShadowExchange 算术自测 + 连亏熔断 + portfolio_manager 保证金口径。
使用临时数据目录, 不触碰真实账本。"""
import os
import sys
import shutil
import tempfile

tmp = tempfile.mkdtemp(prefix='xnLH_selftest_')
os.environ['XNLH_DATA_DIR'] = tmp
sys.path.insert(0, r'd:\XNLH\quant')

from trading.models import Order, Direction, OrderType
from trading.shadow_exchange import ShadowExchange
from trading.strategy_config import LEVERAGE

PASS = []
FAIL = []

def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'PASS' if cond else 'FAIL'}] {name} {detail}")

print('=== T1: ShadowExchange 2x 杠杆开平仓算术 ===')
ex = ShadowExchange()
ex.set_price('SNDK', 100.0)
ex.set_price('SPCX', 50.0)

def mk_order(oid, sym, d, qty):
    return Order(id=oid, symbol=sym, direction=d, order_type=OrderType.MARKET,
                 quantity=qty, price=None, intent=None)

# SNDK: 保证金预算 750 -> 名义 1500 -> qty 15 @100
o1 = mk_order('t1', 'SNDK', Direction.LONG, 15.0)
ex.submit_order(o1)
b = ex.get_balance()
check('SNDK 开仓后 free=250', abs(b['free'] - 250.0) < 1e-9, f"free={b['free']}")
check('SNDK 占用保证金=750 (名义1500/2)', abs(b['used'] - 750.0) < 1e-9, f"used={b['used']}")

# SPCX: 保证金预算 250 -> 名义 500 -> qty 10 @50
o2 = mk_order('t2', 'SPCX', Direction.LONG, 10.0)
ex.submit_order(o2)
b = ex.get_balance()
check('SPCX 开仓后 free=0', abs(b['free'] - 0.0) < 1e-9, f"free={b['free']}")
check('双仓 used=1000', abs(b['used'] - 1000.0) < 1e-9, f"used={b['used']}")

# mark-to-market: SNDK 110 (+150), SPCX 45 (-50)
ex.set_price('SNDK', 110.0)
ex.set_price('SPCX', 45.0)
ex.get_positions()
b = ex.get_balance()
check('equity=1100 (free0+used1000+浮盈100)', abs(b['total'] - 1100.0) < 1e-9, f"total={b['total']}")

# 平 SNDK @110: raw=150, fee_e=0.75, fee_x=0.825 -> pnl=148.425
o3 = mk_order('t3', 'SNDK', Direction.FLAT, 15.0)
info = ex.submit_order(o3)
check('SNDK 平仓 pnl=148.425', info and abs(info['pnl'] - 148.425) < 1e-9, f"pnl={info['pnl'] if info else None}")
b = ex.get_balance()
check('平仓后 free=898.425 (无腐蚀)', abs(b['free'] - 898.425) < 1e-9, f"free={b['free']}")

# 平 SPCX @45: raw=-50, fee_e=0.25, fee_x=0.225 -> pnl=-50.475
o4 = mk_order('t4', 'SPCX', Direction.FLAT, 10.0)
info2 = ex.submit_order(o4)
check('SPCX 平仓 pnl=-50.475', info2 and abs(info2['pnl'] - (-50.475)) < 1e-9, f"pnl={info2['pnl'] if info2 else None}")
b = ex.get_balance()
expected_total = 1000 + 148.425 - 50.475
check('终态 equity=1097.95 = 1000+净盈亏', abs(b['total'] - expected_total) < 1e-9, f"total={b['total']}")

print('=== T2: get_price (P0-1) ===')
check('get_price 返回最新价', ex.get_price('SNDK') == 110.0)

print('=== T3: 连续亏损熔断 (P0-2) ===')
from trading.drawdown_monitor import DrawdownMonitor
dm = DrawdownMonitor()
dm.record_trade_result(-0.01)
dm.record_trade_result(-0.02)
check('2 连亏不熔断', not dm.is_stopped)
dm.record_trade_result(-0.005)
check('3 连亏触发熔断', dm.is_stopped, f"reason={dm.stop_reason}")
dm2 = DrawdownMonitor()  # 重启恢复
check('重启后连亏计数恢复=3', dm2.consecutive_losses == 3, f"n={dm2.consecutive_losses}")
check('重启后熔断状态恢复', dm2.is_stopped)
dm2.record_trade_result(0.02)
check('盈利重置连亏计数 (但熔断需冷却/手动复位)', dm2.consecutive_losses == 0 and dm2.is_stopped)

print('=== T4: portfolio_manager 保证金口径 (P1-4) ===')
from trading.portfolio_manager import PortfolioRiskManager
pm = PortfolioRiskManager(max_portfolio_exposure=1.0, max_concurrent_positions=2, max_single_pos_weight=0.80)
ok, w, r = pm.evaluate_order('SNDK', 'LONG', 0.75, {}, 1000.0, 1000.0)
check('SNDK 0.75 首仓批准', ok and abs(w - 0.75) < 1e-9, r)
# SNDK 持仓: qty15@100 -> margin 750
pos = {'SNDK': {'quantity': 15, 'entry_price': 100}}
ok, w, r = pm.evaluate_order('SPCX', 'LONG', 0.25, pos, 1000.0, 250.0)
check('SPCX 0.25 次仓批准 (free=250 等额)', ok and abs(w - 0.25) < 1e-9, r)
ok, w, r = pm.evaluate_order('SPCX', 'LONG', 0.30, pos, 1000.0, 250.0)
check('SPCX 0.30 超预算自动缩到 0.25', ok and abs(w - 0.25) < 1e-9, r)
ok, w, r = pm.evaluate_order('SPCX', 'LONG', 0.25, pos, 1000.0, 100.0)
check('free 不足时拒绝', not ok, r)

print('=== T5: order_manager 杠杆 sizing ===')
from trading.order_manager import OrderManager
from trading.models import TradeIntent
from datetime import datetime, timezone
om = OrderManager()
intent = TradeIntent(symbol='SNDK', direction=Direction.LONG, weight=0.75, score=1.0,
                     confidence=0.8, alpha_name='dual_mode_1h', stop_loss=0.03,
                     take_profit=0.99, trailing_sl=0.015, timeout_hours=3, reason='t')
order = om.process_intent(intent, 100.0, 1000.0, {}, available_free_margin=None)
check('SNDK notional=1500 (qty15@100, 2x)', order and abs(order.quantity - 15.0) < 1e-6, f"qty={order.quantity if order else None}")
intent2 = TradeIntent(symbol='SPCX', direction=Direction.LONG, weight=0.25, score=1.0,
                      confidence=0.8, alpha_name='dual_mode_1h', stop_loss=0.03,
                      take_profit=0.99, trailing_sl=0.015, timeout_hours=3, reason='t')
order2 = om.process_intent(intent2, 50.0, 1000.0, {'SNDK': {'quantity': 15, 'side': 'long'}}, available_free_margin=250.0)
check('SPCX 扫尾: notional≤490 (qty≤9.8)', order2 and order2.quantity <= 9.8 + 1e-9, f"qty={order2.quantity if order2 else None}")

print()
print(f'RESULT: {len(PASS)} passed, {len(FAIL)} failed')
if FAIL:
    print('FAILED:', FAIL)
shutil.rmtree(tmp, ignore_errors=True)
sys.exit(1 if FAIL else 0)
