"""
期权保证金计算
==============
模拟币安欧式期权的保证金规则。

币安期权保证金简化规则:
- 买方: 全额权利金 (无杠杆)
- 卖方: max(标的价值 × margin_rate - OTM 金额, 最低保证金)

参考: https://www.binance.com/en/support/faq/options
"""

from typing import List, Optional
from options.backtest.position import OptionLeg, OptionPosition


# ═══════════════════════════════════════════════════════════════
# 单腿保证金
# ═══════════════════════════════════════════════════════════════

def buyer_margin(entry_price: float, quantity: float) -> float:
    """买方保证金 = 权利金全额

    买入期权不需要额外保证金，但需要支付全额权利金。

    Args:
        entry_price: 期权入场价格
        quantity:    合约数量

    Returns:
        保证金金额 (USDT)
    """
    return max(entry_price * quantity, 0)


def seller_margin(
    spot: float,
    strike: float,
    entry_price: float,
    quantity: float,
    is_call: bool,
    margin_rate: float = 0.10,
    min_margin_rate: float = 0.05,
) -> float:
    """卖方保证金 (币安规则简化)

    公式:
        Call: max(spot × margin_rate - max(strike - spot, 0), spot × min_margin_rate) × qty
        Put:  max(spot × margin_rate - max(spot - strike, 0), spot × min_margin_rate) × qty

    OTM 越深，保证金越少 (因为 OTM 金额被扣除)。

    Args:
        spot:             标的现价
        strike:           行权价
        entry_price:      期权价格 (用于最低保证金兜底)
        quantity:         合约数量
        is_call:          True = Call, False = Put
        margin_rate:      基础保证金比例 (默认 10%)
        min_margin_rate:  最低保证金比例 (默认 5%)

    Returns:
        保证金金额 (USDT)
    """
    base = spot * margin_rate

    if is_call:
        otm_amount = max(strike - spot, 0)
    else:
        otm_amount = max(spot - strike, 0)

    margin_per_unit = max(base - otm_amount, spot * min_margin_rate)
    return margin_per_unit * quantity


def leg_margin(
    leg: OptionLeg,
    spot: float,
    margin_rate: float = 0.10,
) -> float:
    """计算单腿保证金

    Args:
        leg:          期权腿
        spot:         标的现价
        margin_rate:  卖方保证金比例

    Returns:
        保证金金额 (USDT)
    """
    if leg.is_long:
        return buyer_margin(leg.entry_price, leg.quantity)
    return seller_margin(
        spot=spot,
        strike=leg.strike,
        entry_price=leg.entry_price,
        quantity=leg.quantity,
        is_call=leg.is_call,
        margin_rate=margin_rate,
    )


# ═══════════════════════════════════════════════════════════════
# 组合保证金
# ═══════════════════════════════════════════════════════════════

def position_margin(
    position: OptionPosition,
    spot: float,
    margin_rate: float = 0.10,
) -> float:
    """组合保证金

    简化规则:
    - 纯买入组合: 各腿权利金之和
    - 含卖出腿: 卖出腿保证金 - 买入腿对冲 (有限风险组合可减免)
    - 垂直价差 (同侧同到期, 一买一卖): 保证金 = 行权价差 × 数量

    Args:
        position:     组合头寸
        spot:         标的现价
        margin_rate:  卖方保证金比例

    Returns:
        保证金金额 (USDT)
    """
    buy_legs = [l for l in position.legs if l.is_long]
    sell_legs = [l for l in position.legs if not l.is_long]

    # 纯买入: 权利金之和
    if not sell_legs:
        return sum(buyer_margin(l.entry_price, l.quantity) for l in buy_legs)

    # 检查是否为垂直价差 (同侧同到期, 一买一卖)
    if len(position.legs) == 2 and len(buy_legs) == 1 and len(sell_legs) == 1:
        b, s = buy_legs[0], sell_legs[0]
        if b.side == s.side and b.expiry_date == s.expiry_date:
            # 垂直价差: 保证金 = 行权价差 × 数量 (有限风险)
            spread_width = abs(b.strike - s.strike)
            qty = min(b.quantity, s.quantity)
            return spread_width * qty

    # Iron Condor / 其他组合: 按最大单边风险
    if len(position.legs) == 4:
        # Iron Condor: 保证金 = max(Call Spread 宽度, Put Spread 宽度) × 数量
        call_legs = [l for l in position.legs if l.is_call]
        put_legs = [l for l in position.legs if not l.is_call]

        if len(call_legs) == 2 and len(put_legs) == 2:
            call_strikes = sorted([l.strike for l in call_legs])
            put_strikes = sorted([l.strike for l in put_legs])
            call_width = call_strikes[1] - call_strikes[0]
            put_width = put_strikes[1] - put_strikes[0]
            qty = min(l.quantity for l in position.legs)
            return max(call_width, put_width) * qty

    # 兜底: 各腿独立计算
    total = 0.0
    for leg in position.legs:
        total += leg_margin(leg, spot, margin_rate)
    return total
