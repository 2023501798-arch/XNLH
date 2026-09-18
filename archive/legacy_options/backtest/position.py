"""
期权持仓管理
============
OptionLeg:     单腿期权头寸
OptionPosition: 多腿组合头寸 (1-4 腿)

所有定价复用 options/pricing.py 的 BS 函数 (铁律: 回测/实盘同一函数)。
"""

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

from options.pricing import (
    call_price, put_price,
    delta as bs_delta,
    gamma as bs_gamma,
    theta as bs_theta,
    vega as bs_vega,
)


@dataclass
class OptionLeg:
    """单腿期权头寸

    Attributes:
        leg_id:       唯一标识
        side:         'CALL' / 'PUT'
        direction:    +1 = 买入 (long), -1 = 卖出 (short)
        strike:       行权价
        expiry_date:  到期日 (date 对象)
        entry_price:  入场时 BS 理论价
        quantity:     合约数量 (正数)
        entry_iv:     入场时 IV
        entry_spot:   入场时标的价格
        entry_date:   入场日期
    """
    side: str
    direction: int
    strike: float
    expiry_date: date
    entry_price: float
    quantity: float
    entry_iv: float
    entry_spot: float
    entry_date: date
    leg_id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @property
    def is_call(self) -> bool:
        return self.side == 'CALL'

    @property
    def is_long(self) -> bool:
        return self.direction == 1

    def dte(self, current_date: date) -> int:
        """剩余到期天数"""
        return max((self.expiry_date - current_date).days, 0)

    def is_expired(self, current_date: date) -> bool:
        """是否已到期"""
        return current_date >= self.expiry_date

    def mark_price(self, spot: float, iv: float, r: float,
                   current_date: date) -> float:
        """BS 盯市价格

        Args:
            spot: 当前标的价格
            iv:   当前 IV
            r:    无风险利率
            current_date: 当前日期
        """
        dte_days = self.dte(current_date)
        if dte_days <= 0:
            # 到期: 内在价值
            return self.intrinsic(spot)
        t = dte_days / 365.0
        if self.is_call:
            return call_price(spot, self.strike, t, r, iv)
        return put_price(spot, self.strike, t, r, iv)

    def intrinsic(self, spot: float) -> float:
        """到期内在价值"""
        if self.is_call:
            return max(spot - self.strike, 0)
        return max(self.strike - spot, 0)

    def leg_pnl(self, spot: float, iv: float, r: float,
                current_date: date) -> float:
        """单腿盈亏 (含方向)

        买方: (current_price - entry_price) × quantity
        卖方: (entry_price - current_price) × quantity
        """
        current_price = self.mark_price(spot, iv, r, current_date)
        return self.direction * (current_price - self.entry_price) * self.quantity

    def leg_greeks(self, spot: float, iv: float, r: float,
                   current_date: date) -> dict:
        """单腿 Greeks (含方向和数量)"""
        dte_days = self.dte(current_date)
        if dte_days <= 0:
            # 到期: Greeks 归零 (除了到期 delta)
            return {
                'delta': self.direction * self.quantity * (
                    1.0 if (self.is_call and spot > self.strike) else
                    -1.0 if (not self.is_call and spot < self.strike) else
                    0.0
                ),
                'gamma': 0.0,
                'theta': 0.0,
                'vega': 0.0,
            }

        t = dte_days / 365.0
        mult = self.direction * self.quantity
        return {
            'delta': mult * bs_delta(spot, self.strike, t, r, iv, self.is_call),
            'gamma': mult * bs_gamma(spot, self.strike, t, r, iv),
            'theta': mult * bs_theta(spot, self.strike, t, r, iv, self.is_call),
            'vega': mult * bs_vega(spot, self.strike, t, r, iv),
        }

    def __repr__(self) -> str:
        dir_str = 'Long' if self.is_long else 'Short'
        return (f"OptionLeg({dir_str} {self.side} K={self.strike:.0f} "
                f"exp={self.expiry_date} qty={self.quantity:.4f})")


class OptionPosition:
    """多腿组合头寸 (1-4 腿)

    支持:
    - 单腿: Long Call, Short Put, 等
    - 双腿: Bull Call Spread, Strangle, Straddle
    - 四腿: Iron Condor, Iron Butterfly

    Args:
        legs:     组合的各腿
        name:     策略名称
        entry_date: 组合建仓日期
    """

    def __init__(self, legs: List[OptionLeg], name: str = '',
                 entry_date: Optional[date] = None):
        if not legs:
            raise ValueError("OptionPosition 至少需要 1 腿")
        if len(legs) > 4:
            raise ValueError("OptionPosition 最多支持 4 腿")

        self.legs = legs
        self.name = name or self._auto_name()
        self.entry_date = entry_date or legs[0].entry_date
        self.position_id = uuid.uuid4().hex[:8]
        self.closed = False
        self.close_date: Optional[date] = None
        self.close_reason: str = ''

    def _auto_name(self) -> str:
        """根据腿自动命名"""
        n = len(self.legs)
        if n == 1:
            leg = self.legs[0]
            dir_str = 'Long' if leg.is_long else 'Short'
            return f"{dir_str} {leg.side}"
        if n == 2:
            sides = {l.side for l in self.legs}
            dirs = {l.direction for l in self.legs}
            if sides == {'CALL', 'PUT'} and dirs == {-1}:
                return 'Short Strangle'
            if sides == {'CALL', 'PUT'} and dirs == {1}:
                return 'Long Straddle'
            if len(sides) == 1 and len(dirs) == 2:
                side = sides.pop()
                return f"{'Bull' if side == 'CALL' else 'Bear'} {side} Spread"
            return f"{n}-Leg Combo"
        return f"{n}-Leg Combo"

    @property
    def expiry_date(self) -> date:
        """最近到期日"""
        return min(leg.expiry_date for leg in self.legs)

    @property
    def max_expiry_date(self) -> date:
        """最远到期日"""
        return max(leg.expiry_date for leg in self.legs)

    def is_expired(self, current_date: date) -> bool:
        """所有腿是否都已到期"""
        return all(leg.is_expired(current_date) for leg in self.legs)

    def any_expired(self, current_date: date) -> bool:
        """任一腿是否已到期"""
        return any(leg.is_expired(current_date) for leg in self.legs)

    def entry_cost(self) -> float:
        """建仓净成本 (买方付出为正, 卖方收入为负)"""
        return sum(
            leg.direction * leg.entry_price * leg.quantity
            for leg in self.legs
        )

    def mark_to_market(self, spot: float, iv_func, r: float,
                       current_date: date) -> float:
        """组合盯市价值 (所有腿的当前市值之和, 含方向)

        Args:
            spot:         当前标的价格
            iv_func:      callable(spot, strike, dte) -> iv
            r:            无风险利率
            current_date: 当前日期
        """
        total = 0.0
        for leg in self.legs:
            dte = leg.dte(current_date)
            iv = iv_func(spot, leg.strike, dte)
            price = leg.mark_price(spot, iv, r, current_date)
            total += leg.direction * price * leg.quantity
        return total

    def pnl(self, spot: float, iv_func, r: float,
            current_date: date) -> float:
        """组合盈亏

        PnL = 当前市值 - 入场成本
        """
        current_value = self.mark_to_market(spot, iv_func, r, current_date)
        entry_value = self.entry_cost()
        return current_value - entry_value

    def pnl_pct(self, spot: float, iv_func, r: float,
                current_date: date) -> float:
        """组合盈亏百分比 (相对于最大风险)"""
        max_risk = self.max_risk()
        if max_risk <= 0:
            return 0.0
        return self.pnl(spot, iv_func, r, current_date) / max_risk * 100

    def max_risk(self) -> float:
        """最大风险金额 (正值)

        买方: 最大风险 = 权利金支出
        卖方: 简化计算 = 权利金收入的 10 倍 (真实值需要保证金模块)
        """
        cost = self.entry_cost()
        if cost > 0:
            # 净买入: 最大风险 = 权利金
            return cost
        # 净卖出: 用保证金估算
        return abs(cost) * 10

    def net_greeks(self, spot: float, iv_func, r: float,
                   current_date: date) -> dict:
        """组合 Greeks"""
        totals = {'delta': 0.0, 'gamma': 0.0, 'theta': 0.0, 'vega': 0.0}
        for leg in self.legs:
            dte = leg.dte(current_date)
            iv = iv_func(spot, leg.strike, dte)
            greeks = leg.leg_greeks(spot, iv, r, current_date)
            for k in totals:
                totals[k] += greeks[k]
        return totals

    def intrinsic_at_expiry(self, spot: float) -> float:
        """到期时组合内在价值"""
        return sum(
            leg.direction * leg.intrinsic(spot) * leg.quantity
            for leg in self.legs
        )

    def close(self, current_date: date, reason: str = 'manual') -> None:
        """标记平仓"""
        self.closed = True
        self.close_date = current_date
        self.close_reason = reason

    def __repr__(self) -> str:
        status = 'CLOSED' if self.closed else 'OPEN'
        legs_str = ', '.join(str(l) for l in self.legs)
        return f"OptionPosition({self.name} [{status}] {legs_str})"
