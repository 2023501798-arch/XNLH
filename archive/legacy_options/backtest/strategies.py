"""
内置策略信号生成器
==================
每个函数返回 OptionPosition 表示开仓, None 表示不操作。

铁律: 这些函数回测/实盘共用同一代码。
      不要为回测和实盘各写一份 "差不多" 的信号函数。

函数签名 (统一接口, 供 OptionsBacktestEngine.run 调用):
    signal_func(
        spot: float,
        iv: float,
        current_date: date,
        positions: List[OptionPosition],
        equity: float,
        **kwargs
    ) -> Optional[OptionPosition]

kwargs 中策略特定参数:
    dte:              到期天数 (默认 7)
    otm_pct:          OTM 程度 (默认 0.0 = ATM)
    capital_per_trade: 每笔投入资金
    cooldown_days:    冷却期 (两笔交易间最少间隔天数)
"""

from datetime import date, timedelta
from typing import List, Optional

from options.pricing import call_price, put_price
from options.backtest.position import OptionLeg, OptionPosition


# ═══════════════════════════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════════════════════════

def _in_cooldown(
    positions: List[OptionPosition],
    current_date: date,
    cooldown_days: int,
) -> bool:
    """检查是否在冷却期内 (避免连续开仓)"""
    if cooldown_days <= 0:
        return False
    for pos in positions:
        if (current_date - pos.entry_date).days < cooldown_days:
            return True
    return False


def _make_leg(
    side: str,
    direction: int,
    spot: float,
    strike: float,
    dte: int,
    iv: float,
    r: float,
    quantity: float,
    current_date: date,
) -> Optional[OptionLeg]:
    """构建单腿并定价, 价格 <= 0 返回 None"""
    t = dte / 365.0
    is_call = (side == 'CALL')
    if not (strike > 0):  # P5 修复 (2026-08-22 回炉): strike<=0 或 NaN 直接拒绝, 防 log(nan/neg)
        return None
    price = call_price(spot, strike, t, r, iv) if is_call else put_price(spot, strike, t, r, iv)
    if not (price > 0):  # P5 修复 (2026-08-22 回炉): NaN 穿透防御, not(x>0) 同时拦截 NaN 与非正值
        return None

    expiry = current_date + timedelta(days=dte)
    return OptionLeg(
        side=side,
        direction=direction,
        strike=strike,
        expiry_date=expiry,
        entry_price=price,
        quantity=quantity,
        entry_iv=iv,
        entry_spot=spot,
        entry_date=current_date,
    )


# ═══════════════════════════════════════════════════════════════
# 单腿策略
# ═══════════════════════════════════════════════════════════════

def signal_long_call(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 7,
    otm_pct: float = 0.0,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """买入看涨期权

    每天都开仓 (除非冷却期或已有持仓)。
    ATM (otm_pct=0) 或 OTM (otm_pct>0)。
    """
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    strike = spot * (1 + otm_pct)
    t = dte / 365.0
    price = call_price(spot, strike, t, r, iv)
    if price <= 0:
        return None

    qty = capital_per_trade / price

    leg = _make_leg('CALL', +1, spot, strike, dte, iv, r, qty, current_date)
    if leg is None:
        return None
    return OptionPosition(legs=[leg], name='Long Call', entry_date=current_date)


def signal_long_put(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 7,
    otm_pct: float = 0.0,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """买入看跌期权"""
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    strike = spot * (1 - otm_pct)
    t = dte / 365.0
    price = put_price(spot, strike, t, r, iv)
    if price <= 0:
        return None

    qty = capital_per_trade / price

    leg = _make_leg('PUT', +1, spot, strike, dte, iv, r, qty, current_date)
    if leg is None:
        return None
    return OptionPosition(legs=[leg], name='Long Put', entry_date=current_date)


def signal_short_call(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 7,
    otm_pct: float = 0.05,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """卖出看涨期权 (OTM)"""
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    strike = spot * (1 + otm_pct)
    t = dte / 365.0
    price = call_price(spot, strike, t, r, iv)
    if price <= 0:
        return None

    qty = capital_per_trade / price

    leg = _make_leg('CALL', -1, spot, strike, dte, iv, r, qty, current_date)
    if leg is None:
        return None
    return OptionPosition(legs=[leg], name='Short Call', entry_date=current_date)


def signal_short_put(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 7,
    otm_pct: float = 0.05,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """卖出看跌期权 (OTM)"""
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    strike = spot * (1 - otm_pct)
    t = dte / 365.0
    price = put_price(spot, strike, t, r, iv)
    if price <= 0:
        return None

    qty = capital_per_trade / price

    leg = _make_leg('PUT', -1, spot, strike, dte, iv, r, qty, current_date)
    if leg is None:
        return None
    return OptionPosition(legs=[leg], name='Short Put', entry_date=current_date)


# ═══════════════════════════════════════════════════════════════
# 多腿策略
# ═══════════════════════════════════════════════════════════════

def signal_short_strangle(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 7,
    otm_call: float = 0.05,
    otm_put: float = 0.05,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """卖出宽跨式 (Short Strangle = Short OTM Call + Short OTM Put)"""
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    call_strike = spot * (1 + otm_call)
    put_strike = spot * (1 - otm_put)
    t = dte / 365.0

    c_price = call_price(spot, call_strike, t, r, iv)
    p_price = put_price(spot, put_strike, t, r, iv)
    total_premium = c_price + p_price
    if total_premium <= 0:
        return None

    qty = capital_per_trade / total_premium

    call_leg = _make_leg('CALL', -1, spot, call_strike, dte, iv, r, qty, current_date)
    put_leg = _make_leg('PUT', -1, spot, put_strike, dte, iv, r, qty, current_date)

    if call_leg is None or put_leg is None:
        return None

    return OptionPosition(
        legs=[call_leg, put_leg],
        name='Short Strangle',
        entry_date=current_date,
    )


def signal_bull_call_spread(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 14,
    long_otm: float = 0.0,
    short_otm: float = 0.05,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """牛市看涨价差 (Bull Call Spread = Long ATM Call + Short OTM Call)"""
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    long_strike = spot * (1 + long_otm)
    short_strike = spot * (1 + short_otm)
    t = dte / 365.0

    long_price = call_price(spot, long_strike, t, r, iv)
    short_price = call_price(spot, short_strike, t, r, iv)
    net_debit = long_price - short_price

    if net_debit <= 0:
        return None

    qty = capital_per_trade / net_debit

    long_leg = _make_leg('CALL', +1, spot, long_strike, dte, iv, r, qty, current_date)
    short_leg = _make_leg('CALL', -1, spot, short_strike, dte, iv, r, qty, current_date)

    if long_leg is None or short_leg is None:
        return None

    return OptionPosition(
        legs=[long_leg, short_leg],
        name='Bull Call Spread',
        entry_date=current_date,
    )


def signal_iron_condor(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 14,
    otm_call: float = 0.05,
    otm_put: float = 0.05,
    wing_width: float = 0.03,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """铁秃鹰 (Iron Condor)

    = Short Call Spread + Short Put Spread
    = Short OTM Call + Long further OTM Call
    + Short OTM Put  + Long further OTM Put
    """
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    short_call_k = spot * (1 + otm_call)
    long_call_k = spot * (1 + otm_call + wing_width)
    short_put_k = spot * (1 - otm_put)
    long_put_k = spot * (1 - otm_put - wing_width)

    t = dte / 365.0

    # 各腿定价
    sc_price = call_price(spot, short_call_k, t, r, iv)
    lc_price = call_price(spot, long_call_k, t, r, iv)
    sp_price = put_price(spot, short_put_k, t, r, iv)
    lp_price = put_price(spot, long_put_k, t, r, iv)

    net_credit = (sc_price - lc_price) + (sp_price - lp_price)
    if net_credit <= 0:
        return None

    qty = capital_per_trade / net_credit

    legs = []
    for side, direction, strike in [
        ('CALL', -1, short_call_k),
        ('CALL', +1, long_call_k),
        ('PUT', -1, short_put_k),
        ('PUT', +1, long_put_k),
    ]:
        leg = _make_leg(side, direction, spot, strike, dte, iv, r, qty, current_date)
        if leg is None:
            return None
        legs.append(leg)

    return OptionPosition(
        legs=legs,
        name='Iron Condor',
        entry_date=current_date,
    )


def signal_bear_put_spread(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 14,
    long_otm: float = 0.0,
    short_otm: float = 0.05,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """熊市看跌价差 (Bear Put Spread = Long ATM Put + Short OTM Put)"""
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    long_strike = spot * (1 - long_otm)
    short_strike = spot * (1 - short_otm)
    t = dte / 365.0

    long_price = put_price(spot, long_strike, t, r, iv)
    short_price = put_price(spot, short_strike, t, r, iv)
    net_debit = long_price - short_price

    if net_debit <= 0:
        return None

    qty = capital_per_trade / net_debit

    long_leg = _make_leg('PUT', +1, spot, long_strike, dte, iv, r, qty, current_date)
    short_leg = _make_leg('PUT', -1, spot, short_strike, dte, iv, r, qty, current_date)

    if long_leg is None or short_leg is None:
        return None

    return OptionPosition(
        legs=[long_leg, short_leg],
        name='Bear Put Spread',
        entry_date=current_date,
    )


def signal_long_straddle(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 7,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """买入平值跨式 (Long Straddle = Long ATM Call + Long ATM Put)
    做多波动率，博弈重大事件突破破位。
    """
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    strike = spot
    t = dte / 365.0

    c_price = call_price(spot, strike, t, r, iv)
    p_price = put_price(spot, strike, t, r, iv)
    total_debit = c_price + p_price

    if total_debit <= 0:
        return None

    qty = capital_per_trade / total_debit

    call_leg = _make_leg('CALL', +1, spot, strike, dte, iv, r, qty, current_date)
    put_leg = _make_leg('PUT', +1, spot, strike, dte, iv, r, qty, current_date)

    if call_leg is None or put_leg is None:
        return None

    return OptionPosition(
        legs=[call_leg, put_leg],
        name='Long Straddle',
        entry_date=current_date,
    )


def signal_jade_lizard(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 14,
    otm_put: float = 0.05,
    otm_call: float = 0.05,
    call_spread_width: float = 0.03,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """翡翠蜥蜴 (Jade Lizard)
    = Short OTM Put + Short Bear Call Spread (Short Call + Long further Call)
    核心特性: 总权利金消除上方无限风险。
    """
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    put_strike = spot * (1 - otm_put)
    short_call_k = spot * (1 + otm_call)
    long_call_k = spot * (1 + otm_call + call_spread_width)
    t = dte / 365.0

    sp_price = put_price(spot, put_strike, t, r, iv)
    sc_price = call_price(spot, short_call_k, t, r, iv)
    lc_price = call_price(spot, long_call_k, t, r, iv)

    net_credit = sp_price + (sc_price - lc_price)
    if net_credit <= 0:
        return None

    qty = capital_per_trade / net_credit

    legs = []
    for side, direction, strike in [
        ('PUT', -1, put_strike),
        ('CALL', -1, short_call_k),
        ('CALL', +1, long_call_k),
    ]:
        leg = _make_leg(side, direction, spot, strike, dte, iv, r, qty, current_date)
        if leg is None:
            return None
        legs.append(leg)

    return OptionPosition(
        legs=legs,
        name='Jade Lizard',
        entry_date=current_date,
    )


def signal_iron_butterfly(
    spot: float,
    iv: float,
    current_date: date,
    positions: List[OptionPosition],
    equity: float,
    *,
    dte: int = 14,
    wing_width: float = 0.05,
    capital_per_trade: float = 1000,
    cooldown_days: int = 0,
    r: float = 0.045,
    **kwargs,
) -> Optional[OptionPosition]:
    """铁蝶式 (Iron Butterfly)
    = Short ATM Call + Short ATM Put + Long OTM Call + Long OTM Put
    高赔率窄幅震荡区间收租。
    """
    if _in_cooldown(positions, current_date, cooldown_days):
        return None

    atm_strike = spot
    long_call_k = spot * (1 + wing_width)
    long_put_k = spot * (1 - wing_width)
    t = dte / 365.0

    sc_price = call_price(spot, atm_strike, t, r, iv)
    sp_price = put_price(spot, atm_strike, t, r, iv)
    lc_price = call_price(spot, long_call_k, t, r, iv)
    lp_price = put_price(spot, long_put_k, t, r, iv)

    net_credit = (sc_price - lc_price) + (sp_price - lp_price)
    if net_credit <= 0:
        return None

    qty = capital_per_trade / net_credit

    legs = []
    for side, direction, strike in [
        ('CALL', -1, atm_strike),
        ('PUT', -1, atm_strike),
        ('CALL', +1, long_call_k),
        ('PUT', +1, long_put_k),
    ]:
        leg = _make_leg(side, direction, spot, strike, dte, iv, r, qty, current_date)
        if leg is None:
            return None
        legs.append(leg)

    return OptionPosition(
        legs=legs,
        name='Iron Butterfly',
        entry_date=current_date,
    )
