"""max_positions 并发上限闸门回归 (2026-08-24)
================================================
背景: 复审发现 max_positions 曾是死配置 (存储从未读取)。修复后在
RiskController.approve 真实执行, 本文件锁定三个语义:

  1. 空仓时 8 个信号只批前 5 个 (同批突发也被闸住, 不只跨周期)
  2. 已有 5 持仓时新信号全拒
  3. FLAT 平仓信号永不受并发闸限制 (先于闸门 continue)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from trading.risk import RiskController
from trading.models import TradeIntent, Direction


def _make_target(sym):
    return TradeIntent(
        symbol=sym, direction=Direction.LONG, weight=0.1,
        score=1.0, confidence=1.0, alpha_name='dual_mode_1h',
        stop_loss=0.03, take_profit=0.08, trailing_sl=0.015,
        timeout_hours=3, reason='gate-test',
    )


@pytest.fixture
def rc(tmp_path, monkeypatch):
    """DB 重定向到 tmp (event_log SIGNAL_REJECTED 不污染本地库) + evaluate_order 放行。"""
    import trading.db as tdb
    monkeypatch.setattr(tdb, 'get_db_path',
                        lambda name='trading_log.db': str(tmp_path / 'trading_log.db'))
    ctrl = RiskController()
    ctrl.max_positions = 5
    # 并发闸单测: 剥离组合层权重逻辑, 只验证闸门本身
    ctrl.portfolio_manager.evaluate_order = lambda *a, **k: (True, 0.1, 'ok')
    return ctrl


def test_same_cycle_burst_capped_at_five(rc):
    """空仓 + 同批 8 个信号 → 恰好批准 5 个, 后 3 个因并发满被拒。"""
    targets = [_make_target(f'SYM{i}') for i in range(8)]
    intents = rc.approve(targets, current_positions={}, daily_pnl_pct=0)
    assert len(intents) == 5, f'应批准 5 个, 实际 {len(intents)}'


def test_existing_positions_count_toward_cap(rc):
    """已有 5 个持仓 → 新开仓信号全部被拒。"""
    existing = {f'S{i}': {'quantity': 1.0} for i in range(5)}
    targets = [_make_target('NEW1'), _make_target('NEW2')]
    intents = rc.approve(targets, current_positions=existing, daily_pnl_pct=0)
    assert intents == [], '并发已满时不得批准任何新开仓'


def test_flat_exit_not_blocked_by_cap(rc):
    """FLAT 平仓信号不受并发闸限制 — 闸门之前已 continue。"""
    existing = {f'S{i}': {'quantity': 1.0} for i in range(5)}
    flat = TradeIntent(
        symbol='S0', direction=Direction.FLAT, weight=0,
        score=0, confidence=1.0, alpha_name='dual_mode_1h',
        stop_loss=0.03, take_profit=0.08, trailing_sl=0.015,
        timeout_hours=3, reason='exit', risk_notes='Auto-approved exit',
    )
    intents = rc.approve([flat], current_positions=existing, daily_pnl_pct=0)
    assert len(intents) == 1 and intents[0].direction == Direction.FLAT


def test_risk_controller_loads_max_positions_from_config():
    """验证 RiskController 默认自动从 strategy_config 读取 max_positions=5。"""
    ctrl = RiskController()
    assert ctrl.max_positions == 5
    assert ctrl.portfolio_manager.max_concurrent_positions == 5

