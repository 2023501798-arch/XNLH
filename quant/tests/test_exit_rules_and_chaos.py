"""
Exit Rules 纯函数测试 + 真实故障注入混沌测试 (Phase 3 重写)
=============================================================
取代 test_chaos_exchange_20260817.py 的五个假测试:
  - 故障在"调用期间"持续存在 (不再提前复位)
  - 断言 TradingEngine 的行为而非 stub 自身
  - pytest 断言失败即红 (不依赖返回值)
"""
import os
import sys
import pytest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from trading.exit_rules import evaluate_exit, parse_entry_dt

NOW = datetime(2026, 8, 22, 15, 0, tzinfo=timezone.utc)


# ============================================================
# Part A: evaluate_exit 纯函数 (与 SLTPEngine 出场优先级对照)
# ============================================================

class TestEvaluateExit:

    def test_no_exit_when_healthy(self):
        assert evaluate_exit(1, 100.0, 100.0, 100.5, stop_price=97.0,
                             entry_time=NOW - timedelta(minutes=30), now_utc=NOW) is None

    def test_dynamic_sl_absolute_price(self):
        r = evaluate_exit(1, 96.9, 100.0, 100.5, stop_price=97.0, now_utc=NOW)
        assert r == ('fixed_sl', pytest.approx(-0.031))

    def test_short_stop_direction(self):
        r = evaluate_exit(-1, 103.1, 100.0, 99.0, stop_price=103.0, now_utc=NOW)
        assert r is not None and r[0] == 'fixed_sl'

    def test_trailing_from_peak(self):
        # peak=105, price 跌回 103.3 → 回撤 1.62% > 1.5%
        r = evaluate_exit(1, 103.3, 100.0, 105.0, stop_price=95.0, now_utc=NOW)
        assert r is not None and r[0] == 'trailing_sl'

    def test_trailing_disabled_when_zero(self):
        assert evaluate_exit(1, 90.0, 100.0, 105.0, stop_price=80.0,
                             trailing_pct=0, take_profit_pct=0, now_utc=NOW) is None

    def test_tp_priority_after_sl(self):
        # 同时击穿 SL 与 TP 不可能, 但 SL 必须先于 TP 判定
        r = evaluate_exit(1, 94.0, 100.0, 100.0, stop_price=97.0,
                          take_profit_pct=0.15, now_utc=NOW)
        assert r[0] == 'fixed_sl'

    def test_timeout(self):
        entry = NOW - timedelta(hours=4)
        r = evaluate_exit(1, 100.0, 100.0, 100.2, stop_price=90.0,
                          entry_time=entry, max_hold_hours=3, now_utc=NOW)
        assert r is not None and r[0] == 'timeout'

    def test_none_entry_time_never_timeouts(self):
        assert evaluate_exit(1, 100.0, 100.0, 100.2, stop_price=90.0,
                             entry_time=None, now_utc=NOW) is None

    def test_priority_order_sl_before_trailing(self):
        # 同 bar 双触发: SL 绝对价先判
        r = evaluate_exit(1, 96.0, 100.0, 105.0, stop_price=97.0, now_utc=NOW)
        assert r[0] == 'fixed_sl'


# ============================================================
# Part B: 混沌故障注入 — 打真实 RiskController/引擎协作路径
# ============================================================

class TestChaosRiskController:
    """故障注入点: current_prices 缺失 / 崩溃价 / stop_price 类型异常。"""

    def _mk_controller(self):
        from trading.risk import RiskController
        return RiskController()

    def test_missing_price_position_unprotected_warning(self, capsys):
        rc = self._mk_controller()
        exits = rc.check_position_exits(
            {'SNDK': {'side': 'long', 'entry_price': 100.0, 'quantity': 1}},
            {}, mode='shadow')
        captured = capsys.readouterr()
        assert 'unprotected' in captured.out
        assert exits == []

    def test_zero_entry_price_skipped(self):
        rc = self._mk_controller()
        exits = rc.check_position_exits(
            {'SNDK': {'side': 'long', 'entry_price': 0, 'quantity': 1}}, {'SNDK': 99}, mode='shadow')
        assert exits == []

    def test_synthetic_fixed_sl_without_stop_price(self):
        # 无动态止损价 → 冻结 3% 百分比兜底必须触发
        rc = self._mk_controller()
        exits = rc.check_position_exits(
            {'SNDK': {'side': 'long', 'entry_price': 100.0, 'peak_price': 100.0}},
            {'SNDK': 96.5}, mode='shadow')
        assert len(exits) == 1 and exits[0]['reason'] == 'fixed_sl'

    def test_string_stop_price_does_not_crash(self):
        # 故障注入: stop_price 是脏字符串 → 引擎不得崩溃 (由 evaluate_exit 内 None 化路径消化)
        rc = self._mk_controller()
        try:
            exits = rc.check_position_exits(
                {'SNDK': {'side': 'long', 'entry_price': 100.0, 'peak_price': 100.0,
                          'stop_price': 'garbage'}},
                {'SNDK': 96.5}, mode='shadow')
                # 若抛异常则本测试红; 若能处理, 必须给出 fixed_sl 判定或安全跳过
            assert isinstance(exits, list)
        except TypeError:
            pytest.fail("dirty stop_price crashed check_position_exits — engine must be defensive")

    def test_short_side_full_chain(self):
        rc = self._mk_controller()
        exits = rc.check_position_exits(
            {'SPCX': {'side': 'short', 'entry_price': 50.0, 'peak_price': 49.0}},
            {'SPCX': 52.0}, mode='shadow')
        assert len(exits) >= 1 and exits[0]['reason'] in ('fixed_sl', 'trailing_sl')
