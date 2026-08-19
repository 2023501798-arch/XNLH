# -*- coding: utf-8 -*-
"""
防接盘开盘执行过滤器 (Anti-Trap Execution Filter) — v3.0 生产级
=============================================================================
核心使命: 解决动量策略在 T 日开盘面对跳空溢价时的"接最后一棒"问题。

入场规则三阶过滤:
1. 平开 / 低开 / 微高开 (Gap <= +0.5%):
   - 9:30 EST (13:30 UTC) 开盘第 1 分钟允许直接市价单打入 (无获利盘踩踏风险)
2. 温和高开 (+0.5% < Gap < +3.0% 亏损重灾区):
   - 必须等待开盘 15 分钟 (9:45 EST / 13:45 UTC), 严格同时满足以下 3 个条件才允许入场:
     (1) 15 分钟收盘价 > 15 分钟 VWAP (确认均价有真实买盘托底)
     (2) 15 分钟最新价 > 9:30 开盘价 (确认没有被开盘砸破)
     (3) 15 分钟成交量 > 过去 20 日 15M 平均成交量 * 1.0 (确认有持续主动买盘)
3. 极端高开 / 过热跳空 (Gap >= +3.0%):
   - 坚决取消交易, 杜绝高位接盘加速盘

v3.0 增强:
  - 完整审计日志 (每次决策记录 symbol/decision/gap/timestamp)
  - 批量评估接口 (支持多标的并行过滤)
  - 决策枚举标准化 (DIRECT_BUY / WAIT_15M_VWAP / CANCEL_OVERHEAT / APPROVED / REJECTED)
"""

from typing import Dict, Any, Tuple, Optional, List
from enum import Enum
import numpy as np
from datetime import datetime, timezone


class GapDecision(Enum):
    """跳空评估决策枚举"""
    DIRECT_BUY = 'DIRECT_BUY'           # 直接市价入场
    WAIT_15M_VWAP = 'WAIT_15M_VWAP'     # 等待 15 分钟 VWAP 确认
    CANCEL_OVERHEAT = 'CANCEL_OVERHEAT' # 取消入场


class ConfirmDecision(Enum):
    """15 分钟确认决策枚举"""
    APPROVED = 'APPROVED'   # 确认通过, 允许入场
    REJECTED = 'REJECTED'   # 确认失败, 拒绝入场


class AntiTrapExecutionFilter:
    """
    防接盘开盘执行过滤器 (生产级 v3.0)

    参数从 strategy_config.py v3.0 factor_params['gap_filter'] 读取:
      gap_filter = [0.005, 0.030]  # [直接入场上限, 取消下限]
    """

    def __init__(self,
                 direct_buy_gap_max: float = 0.5,
                 vwap_wait_gap_max: float = 3.0,
                 vol_surge_threshold: float = 1.0):
        """
        :param direct_buy_gap_max: 直接市价买入的跳空上限 (百分比, 默认 +0.5%)
        :param vwap_wait_gap_max: 允许等待 VWAP 确认的跳空上限 (百分比, 默认 +3.0%, 超过直接取消)
        :param vol_surge_threshold: 15分钟成交量相比基准均量的放大倍数 (默认 1.0x)
        """
        self.direct_buy_gap_max = direct_buy_gap_max
        self.vwap_wait_gap_max = vwap_wait_gap_max
        self.vol_surge_threshold = vol_surge_threshold
        self._audit_log: List[Dict[str, Any]] = []

    @classmethod
    def from_config(cls, gap_filter: list) -> 'AntiTrapExecutionFilter':
        """
        从 strategy_config 的 gap_filter 参数构造
        gap_filter = [0.005, 0.030] → direct_buy_gap_max=0.5%, vwap_wait_gap_max=3.0%
        """
        return cls(
            direct_buy_gap_max=gap_filter[0] * 100.0 if gap_filter[0] < 1.0 else gap_filter[0],
            vwap_wait_gap_max=gap_filter[1] * 100.0 if gap_filter[1] < 1.0 else gap_filter[1],
        )

    def evaluate_initial_gap(self, open_price: float, prev_close_price: float = None,
                             symbol: str = '', prev_close: float = None) -> Tuple[str, float]:
        """
        在 9:30 EST (13:30 UTC) 开盘瞬间评估跳空幅度

        :param open_price: 今日开盘价
        :param prev_close_price: 昨日收盘价 (兼容 prev_close 别名)
        :param symbol: 标的代码 (审计用)
        :return: (action, gap_pct)
                 action in ['DIRECT_BUY', 'WAIT_15M_VWAP', 'CANCEL_OVERHEAT']
        """
        if prev_close_price is None and prev_close is not None:
            prev_close_price = prev_close

        if prev_close_price is None or prev_close_price <= 0 or open_price <= 0:
            self._log_audit(symbol, 'CANCEL_OVERHEAT', 0.0, 'Invalid prices')
            return GapDecision.CANCEL_OVERHEAT.value, 0.0

        gap_pct = (open_price / prev_close_price - 1.0) * 100.0

        if gap_pct <= self.direct_buy_gap_max:
            action = GapDecision.DIRECT_BUY.value
        elif gap_pct < self.vwap_wait_gap_max:
            action = GapDecision.WAIT_15M_VWAP.value
        else:
            action = GapDecision.CANCEL_OVERHEAT.value

        self._log_audit(symbol, action, gap_pct, f'Open={open_price:.2f} PrevClose={prev_close_price:.2f}')
        return action, gap_pct

    def evaluate_15m_confirmation(self,
                                  open_price: float,
                                  bar_15m: Dict[str, Any],
                                  avg_15m_volume: float,
                                  symbol: str = '') -> Tuple[bool, str]:
        """
        在 9:45 EST (13:45 UTC) 评估第一根 15 分钟 K 线是否满足 3 重强化确认

        :param open_price: 9:30 的开盘价
        :param bar_15m: 包含 {'open', 'high', 'low', 'close', 'volume', 'vwap'} 的字典
        :param avg_15m_volume: 该标的过去 20 日首根 15M 的平均成交量
        :param symbol: 标的代码 (审计用)
        :return: (is_approved, reason)
        """
        close_15m = bar_15m.get('close', 0.0)
        vwap_15m = bar_15m.get('vwap', 0.0)
        vol_15m = bar_15m.get('volume', 0.0)

        # 兼容性计算: 若未直接提供 VWAP, 使用典型价格 Typical Price = (High + Low + Close)/3 近似
        if vwap_15m <= 0:
            h = bar_15m.get('high', close_15m)
            l = bar_15m.get('low', close_15m)
            vwap_15m = (h + l + close_15m) / 3.0

        # 条件 1: 15M 收盘价 > 15M VWAP
        cond1 = close_15m > vwap_15m
        if not cond1:
            reason = f"REJECT_VWAP_BELOW (Close {close_15m:.2f} <= VWAP {vwap_15m:.2f})"
            self._log_audit(symbol, 'REJECTED', 0.0, reason)
            return False, reason

        # 条件 2: 15M 最新价 > 9:30 开盘价
        cond2 = close_15m > open_price
        if not cond2:
            reason = f"REJECT_OPEN_BELOW (Close {close_15m:.2f} <= Open {open_price:.2f})"
            self._log_audit(symbol, 'REJECTED', 0.0, reason)
            return False, reason

        # 条件 3: 15M 成交量有支撑
        if avg_15m_volume > 0:
            cond3 = vol_15m >= (avg_15m_volume * self.vol_surge_threshold)
            if not cond3:
                reason = f"REJECT_LOW_VOLUME (Vol {vol_15m:.0f} < Avg {avg_15m_volume:.0f})"
                self._log_audit(symbol, 'REJECTED', 0.0, reason)
                return False, reason
        else:
            cond3 = True  # 若无历史基准数据则宽大通过

        reason = "APPROVED_15M_CONFIRMED"
        self._log_audit(symbol, 'APPROVED', 0.0, reason)
        return True, reason

    def evaluate_batch(self, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        批量评估多标的的跳空过滤 (开盘瞬间调用)

        :param candidates: [{'symbol', 'open_price', 'prev_close'}, ...]
        :return: [{'symbol', 'action', 'gap_pct', 'approved': bool}, ...]
        """
        results = []
        for c in candidates:
            action, gap_pct = self.evaluate_initial_gap(
                c['open_price'], c['prev_close_price'], c.get('symbol', '')
            )
            results.append({
                'symbol': c.get('symbol', ''),
                'action': action,
                'gap_pct': round(gap_pct, 2),
                'approved': action == GapDecision.DIRECT_BUY.value,
                'needs_15m_wait': action == GapDecision.WAIT_15M_VWAP.value,
            })
        return results

    def get_audit_log(self) -> List[Dict[str, Any]]:
        """获取审计日志 (每次过滤决策的完整记录)"""
        return self._audit_log.copy()

    def clear_audit_log(self):
        """清空审计日志"""
        self._audit_log.clear()

    def _log_audit(self, symbol: str, decision: str, gap_pct: float, detail: str):
        """记录审计日志"""
        self._audit_log.append({
            'timestamp': datetime.now(timezone.utc).isoformat(),
            'symbol': symbol,
            'decision': decision,
            'gap_pct': round(gap_pct, 2),
            'detail': detail,
        })
