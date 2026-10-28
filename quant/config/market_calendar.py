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


import hashlib
import json
from functools import lru_cache
from pathlib import Path

# Resolve from the deployed project root, never cwd or a retired config copy.
_CONTRACTS_DIR = Path(__file__).resolve().parents[2] / 'contracts'
RULES_PATH = _CONTRACTS_DIR / 'market-calendar.rules.json'
SESSIONS_PATH = _CONTRACTS_DIR / 'market-calendar.sessions.json'

def _unique(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise ValueError('duplicate calendar key: '+key)
        result[key] = value
    return result

_RULES = json.loads(RULES_PATH.read_bytes(), object_pairs_hook=_unique)
CALENDAR_VERSION = _RULES['version']

# Compatibility names remain for real importers, derived from the sole rule source.
def _holiday_alias(market, year):
    return {date.fromisoformat(day): reason for day,reason in _RULES['markets'][market]['holidays'].items()
            if date.fromisoformat(day).year == year}

US_HOLIDAYS_2026 = _holiday_alias('US',2026)
US_HOLIDAYS_2027 = _holiday_alias('US',2027)
KR_HOLIDAYS_2026 = _holiday_alias('KR',2026)
KR_HOLIDAYS_2027 = _holiday_alias('KR',2027)
US_EARLY_CLOSES = {date.fromisoformat(day) for day in _RULES['markets']['US']['early_closes']}

@lru_cache(maxsize=1)
def _calendar():
    raw = SESSIONS_PATH.read_bytes()
    table = json.loads(raw,object_pairs_hook=_unique)
    if (table.get('schema') != 1 or table.get('version') != CALENDAR_VERSION
            or table.get('rules_sha256') != hashlib.sha256(RULES_PATH.read_bytes()).hexdigest()
            or table.get('start') != _RULES['start'] or table.get('end') != _RULES['end']):
        raise ValueError('calendar artifact/rules identity mismatch')
    return table, hashlib.sha256(raw).hexdigest()

def session_schedule(market: str, day: date) -> dict:
    """Query the generated cash calendar; never changes strategy/engine rules."""
    result = dict(market=market,date=day.isoformat(),version=CALENDAR_VERSION,
                  valid=False,trading_day=False,reason='unsupported_calendar',
                  open_utc=None,close_utc=None,engine_eod_utc=None)
    if market not in _RULES['markets']:
        return result
    table, digest = _calendar()
    if not table['start'] <= day.isoformat() <= table['end']:
        return result
    row = table['days'][market].get(day.isoformat())
    if row is None or type(row.get('trading_day')) is not bool or not row.get('reason'):
        raise ValueError('missing or invalid calendar row')
    if row['trading_day']:
        times = [datetime.strptime(row[k],'%Y-%m-%d %H:%M:%S') for k in ('open_utc','close_utc','regular_close_utc')]
        if not times[0] < times[1] <= times[2] or any(t.date()!=day for t in times):
            raise ValueError('invalid calendar interval')
    elif any(row.get(k) is not None for k in ('open_utc','close_utc','regular_close_utc')):
        raise ValueError('closed calendar row carries session')
    result.update(row,valid=True,timezone=_RULES['markets'][market]['timezone'],calendar_sha256=digest)
    # Current engine policy is unchanged until batch B; never confuse it with an early cash close.
    result['engine_eod_utc'] = (row['regular_close_utc'] if market=='US' else day.isoformat()+' 06:00:00') if row['trading_day'] else None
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
    table, digest = _calendar()
    return dict(asof=now.strftime('%Y-%m-%d %H:%M:%S'), version=CALENDAR_VERSION,
                calendar_sha256=digest, rules_sha256=table['rules_sha256'],
                coverage=dict(start=table['start'],end=table['end']),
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
