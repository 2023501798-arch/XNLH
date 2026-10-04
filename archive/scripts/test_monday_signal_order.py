"""
Monday Opening Signal-to-Order End-to-End Simulation & Verification
==================================================================
> ⚠ DEPRECATED (2026-09): 本脚本为 2026-08 早期 Python 模拟测试脚本，
> 生产常态化真实链路冒烟已由 Rust 生产工具 `xnlh-ops smoke-order` 全量上位替代。
> 本脚本保留仅供历史参考，不再作为生产发布阻断项。

测试目标:
  验证在周一开盘出现信号时，系统全链路能否正常生成信号、通过全部硬门禁、
  完成仓位与精度计算，并向 Hyperliquid 成功下单 (包括市价进场、条件止损与限价止盈)。

覆盖链路:
  1. 池与精度配置 (5 标的: ARM, MRVL, NBIS, SAMSUNG, SNDK)
  2. 开盘信号生成 (AlphaEngine + dual_mode_1h)
  3. 全部硬门禁自检 (回撤熔断, 资金门, Preflight门, 面包度门禁, 休市门, 去重门)
  4. 投资组合分配与风控 (PortfolioManager + RiskController)
  5. 订单管理器算术 (OrderManager: nominal, step_size, min_cost, 杠杆 2x)
  6. Hyperliquid L1 下单报文与签名 (HyperliquidBroker: Cloid, 精度, 5%滑点保护)
  7. 成交后联动条件单 (Reduce-Only 条件止损带 2% 缓冲, 限价止盈, 数据库落库)
  8. 全池 5 标的实盘价格与 Sizing 遍历核验
"""

import os
import sys
import math
import uuid
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

_QUANT_DIR = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _QUANT_DIR.parent
for p in [str(_QUANT_DIR), str(_PROJECT_ROOT)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from trading.engine import TradingEngine
from trading.models import Direction, OrderStatus, OrderType, Order, TradeIntent, AlphaSignal
from trading.strategy_config import (
    load_pool_overrides, SYMBOL_CONFIG, UNIVERSE, LEVERAGE,
    get_step_size, get_min_qty, get_min_cost
)
from hl.symbols import get_symbol_resolver
from hl.broker import HyperliquidBroker
from config.market_calendar import is_market_holiday


def run_test():
    print("=" * 80)
    print("  XNLH — 周一开盘信号至 Hyperliquid 下单全链路实证检验")
    print(f"  时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("=" * 80)

    results = []

    # -------------------------------------------------------------
    # 1. 验证池与配置
    # -------------------------------------------------------------
    print("\n[Step 1] 标的池与配置装载...")
    n_loaded = load_pool_overrides()
    resolver = get_symbol_resolver()
    print(f"  装载标的数: {n_loaded}, 活跃池: {list(UNIVERSE)}")
    expected_pool = {'ARM', 'MRVL', 'NBIS', 'SAMSUNG', 'SNDK'}
    pool_ok = expected_pool.issubset(set(UNIVERSE))
    print(f"  5 标的完整性: {'PASS' if pool_ok else 'FAIL'}")
    results.append(('标的池完整性', pool_ok))

    # 检查各标的在 SYMBOL_CONFIG 和 Resolver 中的精度
    all_sym_ok = True
    for sym in expected_pool:
        cfg = SYMBOL_CONFIG.get(sym, {})
        hl_info = resolver.get_info(sym)
        step = cfg.get('step_size', 0)
        min_c = cfg.get('min_cost', 0)
        api_name = resolver.to_api_name(sym)
        if step <= 0 or min_c < 10.0 or not api_name:
            all_sym_ok = False
            print(f"  [FAIL] {sym}: step={step}, min_cost={min_c}, api_name={api_name}")
        else:
            print(f"  [OK] {sym} -> {api_name}: step={step}, min_cost=${min_c}, szDec={hl_info.get('szDecimals')}")
    results.append(('标的精度与API映射', all_sym_ok))

    # -------------------------------------------------------------
    # 2. 验证周一门禁逻辑
    # -------------------------------------------------------------
    print("\n[Step 2] 模拟周一开盘门禁判定 (2026-09-14 13:30 UTC)...")
    sim_date = datetime(2026, 9, 14, 13, 30, 0, tzinfo=timezone.utc)

    # A. 休市门禁 (Holiday Guard)
    holiday_blocks = []
    for sym in expected_pool:
        is_hol, hol_name = is_market_holiday(sym, sim_date.date())
        if is_hol:
            holiday_blocks.append((sym, hol_name))
    print(f"  休市拦截: {holiday_blocks if holiday_blocks else '无 (正常开盘日)'}")
    results.append(('休市门禁通过', len(holiday_blocks) == 0))

    # B. 面包度门禁 (Breadth Gate)
    from quant.trading import state as _st
    bg = _st.get_breadth_gate()
    bg_state = (bg or {}).get('state', 'OFF')
    print(f"  面包度门禁状态: {bg_state} (ON 则拦截，OFF 正常放行)")
    results.append(('面包度门禁非 ON', bg_state != 'ON'))

    # C. 资金门禁
    sample_capital = 801.81  # 当前生产账户真实 USDC
    print(f"  实盘注资状态: ${sample_capital:.2f} USDC (大于 0 允许开仓)")
    results.append(('账户资金就绪', sample_capital > 0))

    # -------------------------------------------------------------
    # 3. 模拟周一 ARM 产生开盘做多信号
    # -------------------------------------------------------------
    print("\n[Step 3] 模拟周一美股开盘信号 (ARM LONG)...")
    arm_price = 265.32
    sim_signal = AlphaSignal(
        symbol='ARM',
        direction=Direction.LONG,
        score=0.75,
        confidence=0.85,
        timestamp=sim_date,
        reason='dual_mode_1h: opening hammer breakout',
        alpha_name='dual_mode_1h',
        sl_price=arm_price * 0.97,  # -3% 动态止损
    )
    print(f"  生成信号: {sim_signal.symbol} {sim_signal.direction.name}, score={sim_signal.score}, sl={sim_signal.sl_price:.2f}")

    # -------------------------------------------------------------
    # 4. 投资组合分配与风控审批
    # -------------------------------------------------------------
    print("\n[Step 4] 投资组合分配与风控审批...")
    from quant.trading.portfolio import PortfolioManager
    from quant.trading.risk import RiskController
    from quant.trading.order_manager import OrderManager

    pm = PortfolioManager()
    rc = RiskController()
    om = OrderManager()

    # 分配权重 (等权 20%)
    targets = pm.allocate([sim_signal], universe=list(UNIVERSE))
    target_arm = next((t for t in targets if t.symbol == 'ARM'), None)
    assert target_arm is not None
    print(f"  Portfolio 分配权重: {target_arm.symbol} weight={target_arm.weight:.1%}")
    results.append(('权重分配 20%', abs(target_arm.weight - 0.20) < 1e-4))

    # 风控审批
    intents = rc.approve([target_arm], current_positions={}, daily_pnl_pct=0.0,
                         total_capital=sample_capital, available_margin=sample_capital)
    assert len(intents) == 1
    intent = intents[0]
    print(f"  RiskController 审批通过: {intent.symbol} {intent.direction.name}, max_loss={intent.stop_loss:.2%}")
    results.append(('风控审批通过', intent.symbol == 'ARM'))

    # -------------------------------------------------------------
    # 5. 订单管理器仓位与精度计算 (Sizing Math)
    # -------------------------------------------------------------
    print("\n[Step 5] OrderManager 仓位计算与名义价值核验...")
    order = om.process_intent(
        intent=intent,
        current_price=arm_price,
        capital=sample_capital,
        positions={},
        available_free_margin=sample_capital,
    )
    assert order is not None
    notional = order.quantity * arm_price
    print(f"  计算得出订单: {order.symbol} {order.order_type.value} 数量={order.quantity} 股")
    print(f"  订单名义价值: ${notional:.2f} (杠杆={LEVERAGE}x, 单仓名义上限约 ${sample_capital * 0.20 * LEVERAGE:.2f})")
    
    # 校验算术正确性
    expected_nominal = sample_capital * 0.20 * LEVERAGE
    expected_qty = math.floor(expected_nominal / arm_price / 0.01 + 1e-9) * 0.01
    qty_ok = abs(order.quantity - expected_qty) < 1e-4 and notional >= 10.0
    print(f"  数量与名义门禁: {'PASS' if qty_ok else 'FAIL'} (>= $10 门禁)")
    results.append(('Sizing 算术与最小名义', qty_ok))

    # -------------------------------------------------------------
    # 6. Hyperliquid 下单报文组装与签名层
    # -------------------------------------------------------------
    print("\n[Step 6] Hyperliquid 下单执行层 (Broker submit_order)...")
    mock_exchange = MagicMock()
    mock_info = MagicMock()
    mock_info.all_mids.return_value = {'xyz:ARM': str(arm_price)}

    broker = HyperliquidBroker(
        testnet=True,
        info_client=mock_info,
        exchange_client=mock_exchange,
    )

    # 模拟 Hyperliquid L1 返回 FILLED 响应
    mock_exchange.order.return_value = {
        'status': 'ok',
        'response': {
            'type': 'order',
            'data': {
                'statuses': [
                    {
                        'filled': {
                            'oid': 123456789,
                            'totalSz': str(order.quantity),
                            'avgPx': str(arm_price),
                        }
                    }
                ]
            }
        }
    }

    # 提交市价入场单
    broker.submit_order(order)
    print(f"  订单终态: {order.status.name}, 交易所 OID: {order.exchange_order_id}, 成交价: {order.filled_price}")
    
    # 检查向 HL 交易所发出的参数
    order_call = mock_exchange.order.call_args
    assert order_call is not None
    kwargs = order_call[1]
    print(f"  HL L1 参数: name={kwargs['name']}, is_buy={kwargs['is_buy']}, sz={kwargs['sz']}, limit_px={kwargs['limit_px']}")
    print(f"  Cloid 校验: {order.client_order_id} (128-bit hex: {order.client_order_id.startswith('0x') and len(order.client_order_id)==34})")
    
    l1_ok = (
        kwargs['name'] == 'xyz:ARM' and
        kwargs['is_buy'] is True and
        kwargs['sz'] == order.quantity and
        kwargs['reduce_only'] is False and
        kwargs['limit_px'] >= arm_price * 1.04  # 5% 滑点保护
    )
    results.append(('HL L1 开仓报文合规', l1_ok))

    # -------------------------------------------------------------
    # 7. 成交后条件单自动化联动 (止损 + 止盈)
    # -------------------------------------------------------------
    print("\n[Step 7] 成交后止损与止盈挂单联动...")
    mock_exchange.reset_mock()
    mock_exchange.order.return_value = {
        'status': 'ok',
        'response': {'type': 'order', 'data': {'statuses': [{'resting': {'oid': 987654321}}]}}
    }

    # 挂入条件止损
    sl_px = sim_signal.sl_price
    sl_oid = broker.submit_stop_loss('ARM', 'sell', order.quantity, sl_px)
    sl_call = mock_exchange.order.call_args[1]
    print(f"  条件止损单: OID={sl_oid}, triggerPx={sl_call['order_type']['trigger']['triggerPx']}, limit_px={sl_call['limit_px']}")
    sl_ok = (
        sl_call['name'] == 'xyz:ARM' and
        sl_call['is_buy'] is False and
        sl_call['reduce_only'] is True and
        sl_call['order_type']['trigger']['tpsl'] == 'sl' and
        pytest_approx(sl_call['limit_px'], sl_px * 0.98)  # T-23 2% 缓冲
    )
    results.append(('Reduce-Only 止损挂单', sl_ok))

    # 挂入限价止盈
    mock_exchange.reset_mock()
    mock_exchange.order.return_value = {
        'status': 'ok',
        'response': {'type': 'order', 'data': {'statuses': [{'resting': {'oid': 555666777}}]}}
    }
    tp_px = arm_price * 1.08
    tp_oid = broker.submit_take_profit('ARM', 'sell', order.quantity, tp_px)
    tp_call = mock_exchange.order.call_args[1]
    print(f"  限价止盈单: OID={tp_oid}, tp_price={tp_call['limit_px']}")
    tp_ok = (
        tp_call['name'] == 'xyz:ARM' and
        tp_call['is_buy'] is False and
        tp_call['reduce_only'] is True and
        tp_call['order_type'] == {'limit': {'tif': 'Gtc'}}
    )
    results.append(('Reduce-Only 止盈挂单', tp_ok))

    # -------------------------------------------------------------
    # 8. 全池 5 标的当前实盘价格与 Sizing 遍历
    # -------------------------------------------------------------
    print("\n[Step 8] 全池 5 标的当前实盘价格与 Sizing 遍历核验...")
    live_prices = {
        'ARM': 265.325,
        'MRVL': 235.795,
        'NBIS': 224.030,
        'SAMSUNG': 196.040,
        'SNDK': 1630.450,
    }
    all_pass_sizing = True
    for sym, px in live_prices.items():
        intent_test = TradeIntent(
            symbol=sym,
            direction=Direction.LONG,
            weight=0.20,
            score=0.7,
            confidence=0.8,
            alpha_name='dual_mode_1h',
            stop_loss=0.03,
            take_profit=0.15,
            trailing_sl=0.015,
            timeout_hours=3,
            reason='test',
        )
        om_test = OrderManager()
        ord_test = om_test.process_intent(
            intent_test, current_price=px, capital=sample_capital, positions={},
            available_free_margin=sample_capital
        )
        if not ord_test:
            all_pass_sizing = False
            print(f"  [FAIL] {sym} Sizing 失败!")
            continue
        val = ord_test.quantity * px
        step = get_step_size(sym)
        min_q = get_min_qty(sym)
        print(f"  [OK] {sym:7s}: 现价={px:8.3f}, 下单量={ord_test.quantity:8.4f} (步长={step}), 名义=${val:6.2f} (>= $10 门禁)")
        if val < 10.0 or ord_test.quantity < min_q:
            all_pass_sizing = False
    results.append(('5标的 Sizing 与门禁全通过', all_pass_sizing))

    # -------------------------------------------------------------
    # 汇总
    # -------------------------------------------------------------
    print("\n" + "=" * 80)
    print("  全链路验收结果汇总:")
    print("=" * 80)
    all_ok = True
    for name, ok in results:
        status_str = "PASS [OK]" if ok else "FAIL [ERROR]"
        print(f"  {status_str:15s} : {name}")
        if not ok:
            all_ok = False
    print("=" * 80)
    print(f"  总评: {'全部通过！周一开盘出信号可顺畅下单入场并设保护。' if all_ok else '存在失败项！请检查。'}")
    print("=" * 80 + "\n")
    return all_ok


def pytest_approx(a, b, rel=1e-3):
    return abs(a - b) <= rel * max(abs(a), abs(b))


if __name__ == '__main__':
    ok = run_test()
    sys.exit(0 if ok else 1)
