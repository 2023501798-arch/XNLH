"""
市场法定休市日历 (Market Calendar & Holiday Guard)
===================================================
提供美股 (NYSE/NASDAQ) 与韩股 (KRX) 法定休市日判定。

设计原则:
  1. 静态确定性: 无需外部网络依赖, 毫秒级零开销。
  2. 市场物理隔离: 标的按市场分别判定, 美股休市不影响韩股, 反之亦然。
  3. 宁缺毋滥防御: 在正股法定休市日拦截开仓, 规避加密股票永续合约在死水无量期的假信号与滑点。
"""
from datetime import date, datetime, timezone, timedelta, time
from typing import Tuple, Optional


# === 2026 年度美股休市日历 (NYSE / NASDAQ 官方全日休市) ===
US_HOLIDAYS_2026 = {
    date(2026, 1, 1): "New Year's Day (元旦)",
    date(2026, 1, 19): "Martin Luther King Jr. Day (马丁·路德·金日)",
    date(2026, 2, 16): "Presidents' Day / Washington's Birthday (总统日)",
    date(2026, 4, 3): "Good Friday (耶稣受难日)",
    date(2026, 5, 25): "Memorial Day (阵亡将士纪念日)",
    date(2026, 6, 19): "Juneteenth National Independence Day (六月节独立日)",
    date(2026, 7, 3): "Independence Day observed (独立日补休)",
    date(2026, 9, 7): "Labor Day (劳动节)",
    date(2026, 11, 26): "Thanksgiving Day (感恩节)",
    date(2026, 12, 25): "Christmas Day (圣诞节)",
}

# === 2026 年度韩股休市日历 (KRX 韩国交易所官方全日休市) ===
KR_HOLIDAYS_2026 = {
    date(2026, 1, 1): "New Year's Day (元旦)",
    date(2026, 2, 16): "Seollal Eve (农历除夕)",
    date(2026, 2, 17): "Seollal (农历春节)",
    date(2026, 2, 18): "Seollal (农历初二)",
    date(2026, 3, 2): "Independence Movement Day observed (三一节补休)",
    date(2026, 5, 5): "Children's Day (儿童节)",
    date(2026, 5, 25): "Buddha's Birthday (佛诞节)",
    date(2026, 9, 24): "Chuseok Eve (中秋节前夕)",
    date(2026, 9, 25): "Chuseok (中秋节正日)",
    date(2026, 9, 26): "Chuseok (中秋节翌日)",
    date(2026, 10, 9): "Hangul Day (韩文节)",
    date(2026, 12, 25): "Christmas Day (圣诞节)",
    date(2026, 12, 31): "Year-end Market Closing (年终休市日)",
}


# === 2027 年度美股休市日历 (NYSE / NASDAQ 官方全日休市) (T-DOC-06) ===
US_HOLIDAYS_2027 = {
    date(2027, 1, 1): "New Year's Day (元旦)",
    date(2027, 1, 18): "Martin Luther King Jr. Day (马丁·路德·金日)",
    date(2027, 2, 15): "Presidents' Day / Washington's Birthday (总统日)",
    date(2027, 3, 26): "Good Friday (耶稣受难日)",
    date(2027, 5, 31): "Memorial Day (阵亡将士纪念日)",
    date(2027, 6, 18): "Juneteenth observed (六月节独立日补休)",
    date(2027, 7, 5): "Independence Day observed (独立日补休)",
    date(2027, 9, 6): "Labor Day (劳动节)",
    date(2027, 11, 25): "Thanksgiving Day (感恩节)",
    date(2027, 12, 24): "Christmas Day observed (圣诞节补休)",
}

# === 2027 年度韩股休市日历 (KRX 韩国交易所官方全日休市) (T-DOC-06) ===
KR_HOLIDAYS_2027 = {
    date(2027, 1, 1): "New Year's Day (元旦)",
    date(2027, 2, 8): "Seollal (农历春节)",
    date(2027, 2, 9): "Seollal Substitute Holiday (农历春节补休)",
    date(2027, 3, 1): "Independence Movement Day (三一节)",
    date(2027, 5, 5): "Children's Day (儿童节)",
    date(2027, 5, 13): "Buddha's Birthday (佛诞节)",
    date(2027, 8, 16): "Liberation Day observed (光复节补休)",
    date(2027, 9, 14): "Chuseok Eve (中秋节前夕)",
    date(2027, 9, 15): "Chuseok (中秋节正日)",
    date(2027, 9, 16): "Chuseok翌日 (中秋节翌日)",
    date(2027, 10, 4): "National Foundation Day observed (开天节补休)",
    date(2027, 10, 11): "Hangul Day observed (韩文节补休)",
    date(2027, 12, 31): "Year-end Market Closing (年终休市日)",
}


CALENDAR_VERSION = 'exchange-2026-2027-v1'
# NYSE official 2026-2028 holiday/early-close calendar, published 2025-12-23.
# https://ir.theice.com/press/news-details/2025/NYSE-Group-Announces-2026-2027-and-2028-Holiday-and-Early-Closings-Calendar/
US_EARLY_CLOSES = {date(2026, 11, 27), date(2026, 12, 24), date(2027, 11, 26)}


def session_schedule(market: str, day: date) -> dict:
    """Regular cash-market calendar only; never changes strategy/engine rules."""
    from zoneinfo import ZoneInfo
    result = dict(market=market, date=day.isoformat(), version=CALENDAR_VERSION,
                  valid=False, trading_day=False, reason='unsupported_calendar',
                  open_utc=None, close_utc=None, engine_eod_utc=None)
    if market not in ('US', 'KR') or day.year not in (2026, 2027):
        return result
    zone = ZoneInfo('America/New_York' if market == 'US' else 'Asia/Seoul')
    holidays = ({2026: US_HOLIDAYS_2026, 2027: US_HOLIDAYS_2027} if market == 'US'
                else {2026: KR_HOLIDAYS_2026, 2027: KR_HOLIDAYS_2027})[day.year]
    result.update(valid=True, reason=holidays.get(day, 'weekend' if day.weekday() >= 5 else 'regular'))
    if day.weekday() >= 5 or day in holidays:
        return result
    early = market == 'US' and day in US_EARLY_CLOSES
    opening = datetime.combine(day, time(9, 30) if market == 'US' else time(9), zone)
    closing = datetime.combine(day, time(13) if early else time(16) if market == 'US' else time(15, 30), zone)
    # Mirror existing engine EOD for display; early cash closes do not change it.
    engine_close = datetime.combine(day, time(16), zone) if market == 'US' else datetime.combine(day, time(6), timezone.utc)
    stamp = lambda dt: dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    result.update(trading_day=True, reason='early_close' if early else 'regular',
                  timezone=str(zone), open_utc=stamp(opening), close_utc=stamp(closing),
                  engine_eod_utc=stamp(engine_close))
    return result


def market_clock(now: datetime) -> dict:
    """Bounded read-only preview shared by dashboard and local operations."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    markets = {}
    from zoneinfo import ZoneInfo
    for market, zone in [('US', 'America/New_York'), ('KR', 'Asia/Seoul')]:
        day = now.astimezone(ZoneInfo(zone)).date()
        rows = [session_schedule(market, day + timedelta(days=i)) for i in range(14)]
        today = rows[0]
        state = 'UNKNOWN' if not today['valid'] else 'CLOSED'
        if today['trading_day']:
            a = datetime.fromisoformat(today['open_utc']).replace(tzinfo=timezone.utc)
            b = datetime.fromisoformat(today['close_utc']).replace(tzinfo=timezone.utc)
            state = 'OPEN' if a <= now < b else 'PRE' if now < a else 'CLOSED'
        markets[market] = dict(today, state=state, sessions=[r for r in rows if r['trading_day']])
    return dict(asof=now.strftime('%Y-%m-%d %H:%M:%S'), version=CALENDAR_VERSION,
                strategy_clock='fixed_utc', markets=markets)


def is_regular_session(market: str, now: datetime) -> bool:
    """Cash-market tag; independent of frozen signal and live EOD rules."""
    if market in ('24_7', 'CRYPTO'):
        return True
    if market not in ('US', 'KR'):
        return False
    from zoneinfo import ZoneInfo
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    day = now.astimezone(ZoneInfo('America/New_York' if market == 'US' else 'Asia/Seoul')).date()
    row = session_schedule(market, day)
    if not row['trading_day']:
        return False
    opening = datetime.fromisoformat(row['open_utc']).replace(tzinfo=timezone.utc)
    closing = datetime.fromisoformat(row['close_utc']).replace(tzinfo=timezone.utc)
    return opening <= now < closing


def _is_kr_symbol(symbol: str) -> bool:
    """判断标的是否归属韩股市场"""
    try:
        from trading.signal_builder import _is_korean_symbol
        return _is_korean_symbol(symbol)
    except Exception:
        # Import the authority through its package path; never keep a second
        # hand-maintained fallback list that can omit an active KR symbol.
        from quant.trading.signal_builder import KR_STOCK_CODES
        base = str(symbol).upper().split(':')[-1].removeprefix('XYZ-').removesuffix('USDT')
        return base in KR_STOCK_CODES


def is_market_holiday(symbol: str, target_date: Optional[date] = None) -> Tuple[bool, str]:
    """
    检查指定标的在给定日期是否处于正股交易所法定休市日。

    Args:
        symbol: 标的代码, 例如 'DRAMUSDT' 或 'SAMSUNG'
        target_date: 查询日期 (date 对象, 默认为今日 UTC 日期)

    Returns:
        (is_holiday: bool, holiday_name: str)
    """
    if target_date is None:
        target_date = datetime.now(timezone.utc).date()
    elif isinstance(target_date, datetime):
        target_date = target_date.date()

    is_kr = _is_kr_symbol(symbol)

    if is_kr:
        if target_date in KR_HOLIDAYS_2026:
            return True, f"KRX: {KR_HOLIDAYS_2026[target_date]}"
        if target_date in KR_HOLIDAYS_2027:
            return True, f"KRX: {KR_HOLIDAYS_2027[target_date]}"
    else:
        if target_date in US_HOLIDAYS_2026:
            return True, f"US: {US_HOLIDAYS_2026[target_date]}"
        if target_date in US_HOLIDAYS_2027:
            return True, f"US: {US_HOLIDAYS_2027[target_date]}"

    return False, ""
