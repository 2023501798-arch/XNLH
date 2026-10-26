"""
Unit tests for Market Calendar & Holiday Guard
"""
import os
import pytest
from datetime import date
from config.market_calendar import is_market_holiday, US_HOLIDAYS_2026, KR_HOLIDAYS_2026


def test_us_labor_day_2026():
    """测试 2026-09-07 美国劳动节: 美股标的拦截, 韩股标的正常"""
    target = date(2026, 9, 7)
    
    # 美股标的必须判定为休市
    for sym in ['LITEUSDT', 'ORCLUSDT', 'AAPL', 'NVDA', 'AMDUSDT']:
        is_hol, name = is_market_holiday(sym, target)
        assert is_hol is True, f"{sym} should be holiday on {target}"
        assert "Labor Day" in name

    # 韩股标的不受美股劳动节影响 (注: DRAM, SAMSUNG, KORU 均属系统内的韩股时段标的)
    for sym in ['SAMSUNGUSDT', 'KORUUSDT', 'DRAMUSDT']:
        is_hol, _ = is_market_holiday(sym, target)
        assert is_hol is False, f"{sym} should NOT be holiday on {target}"


def test_kr_hangul_day_2026():
    """测试 2026-10-09 韩文节: 韩股标的拦截, 美股标的正常"""
    target = date(2026, 10, 9)
    
    # 韩股标的必须判定为休市
    for sym in ['SAMSUNGUSDT', 'KORUUSDT', 'DRAMUSDT']:
        is_hol, name = is_market_holiday(sym, target)
        assert is_hol is True, f"{sym} should be holiday on {target}"
        assert "Hangul Day" in name

    # 美股标的正常开盘
    for sym in ['LITEUSDT', 'ORCLUSDT', 'AMDUSDT']:
        is_hol, _ = is_market_holiday(sym, target)
        assert is_hol is False, f"{sym} should NOT be holiday on {target}"


def test_regular_trading_day():
    """测试常规交易日 (2026-09-04 今日): 美股与韩股全部正常"""
    target = date(2026, 9, 4)
    
    for sym in ['DRAMUSDT', 'LITEUSDT', 'ORCLUSDT', 'SAMSUNGUSDT', 'KORUUSDT']:
        is_hol, _ = is_market_holiday(sym, target)
        assert is_hol is False, f"{sym} should NOT be holiday on {target}"


def test_engine_holiday_guard_wiring():
    """断言: Holiday Guard 守卫代码已正确编织到 engine.py 的信号处理管线中"""
    import importlib.util
    spec = importlib.util.find_spec('trading.engine')
    assert spec is not None and spec.origin is not None
    engine_path = spec.origin
    with open(engine_path, 'r', encoding='utf-8') as f:
        src = f.read()

    assert 'is_market_holiday' in src
    assert 'BLOCKED_HOLIDAY' in src
    assert 'signal BLOCKED by holiday guard' in src
    # 守卫必须在 allocate (资产组合分配) 之前拦截
    assert src.index('is_market_holiday') < src.index('Portfolio Manager...')


def test_holidays_2027():
    """T-DOC-06: 验证 2027 年法定节假日拦截"""
    # 2027-01-18 美股 MLK Day (周一)
    target_us = date(2027, 1, 18)
    is_hol, name = is_market_holiday('ORCLUSDT', target_us)
    assert is_hol is True
    assert 'Martin Luther King' in name
    # 韩股不受影响
    is_hol_kr, _ = is_market_holiday('SAMSUNGUSDT', target_us)
    assert is_hol_kr is False

    # 2027-03-01 韩股三一节 (周一)
    target_kr = date(2027, 3, 1)
    is_hol_kr, name_kr = is_market_holiday('SAMSUNGUSDT', target_kr)
    assert is_hol_kr is True
    assert 'Independence Movement Day' in name_kr
    # 美股不受影响
    is_hol_us, _ = is_market_holiday('ORCLUSDT', target_kr)
    assert is_hol_us is False

