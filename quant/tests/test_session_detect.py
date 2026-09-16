"""交易时段指纹识别回归 (2026-08-24 执行线)
================================================
覆盖: KR 型/US 型量能分布判定、数据不足返回 None、
美盘例外覆盖优先于指纹、新标的自动归类。
"""
import os
import sqlite3
import time
from datetime import datetime, timezone, timedelta

import pytest

from config.session_detect import detect_by_volume, clear_cache


def _make_db(tmp_path, kr_v=0.0, us_v=0.0, days=10, sym='TEST'):
    """造 N 天小时线: KR 窗(0-6h)量 kr_v, US 窗(13-20h)量 us_v, 其余 1。"""
    db = str(tmp_path / 'stock_perp.db')
    conn = sqlite3.connect(db)
    conn.execute(
        'CREATE TABLE ohlcv (symbol TEXT, interval TEXT, ts INTEGER, '
        'open REAL, high REAL, low REAL, close REAL, volume REAL)')
    now = datetime.now(timezone.utc)
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for d in range(1, days + 1):
        base = day0 - timedelta(days=d)
        for h in range(24):
            ts = int((base + timedelta(hours=h)).timestamp() * 1000)
            if h < 7:
                v = kr_v
            elif 13 <= h < 21:
                v = us_v
            else:
                v = 1.0
            conn.execute('INSERT INTO ohlcv VALUES (?,?,?,?,?,?,?,?)',
                         (sym + 'USDT', '1h', ts, 1, 1, 1, 1, v))
    conn.commit()
    conn.close()
    return db


def test_kr_dominant_volume_detected_as_kr(tmp_path):
    db = _make_db(tmp_path, kr_v=100.0, us_v=10.0)
    clear_cache()
    assert detect_by_volume('TEST', db_path=db) == 'KR'


def test_us_dominant_volume_detected_as_us(tmp_path):
    db = _make_db(tmp_path, kr_v=10.0, us_v=100.0)
    clear_cache()
    assert detect_by_volume('TEST', db_path=db) == 'US'


def test_insufficient_data_returns_none(tmp_path):
    """全部数据落在两个判定窗口之外 → 总量为零 → 无法判定返回 None。"""
    db = str(tmp_path / 'sparse.db')
    conn = sqlite3.connect(db)
    conn.execute(
        'CREATE TABLE ohlcv (symbol TEXT, interval TEXT, ts INTEGER, '
        'open REAL, high REAL, low REAL, close REAL, volume REAL)')
    now = datetime.now(timezone.utc)
    day0 = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for d in range(1, 6):
        base = day0 - timedelta(days=d)
        for h in range(8, 13):  # UTC 8-12: 两窗口之外
            ts = int((base + timedelta(hours=h)).timestamp() * 1000)
            conn.execute('INSERT INTO ohlcv VALUES (?,?,?,?,?,?,?,?)',
                         ('SPARSEUSDT', '1h', ts, 1, 1, 1, 1, 100))
    conn.commit()
    conn.close()
    clear_cache()
    assert detect_by_volume('SPARSE', db_path=db) is None


def test_override_and_fingerprint_in_throat(tmp_path, monkeypatch):
    """咽喉函数三级判定: 种子 > 美盘例外 > 指纹。"""
    db = _make_db(tmp_path, kr_v=100.0, us_v=10.0, sym='NEWKR')
    clear_cache()
    from trading import signal_builder as sb
    import config.session_detect as sd

    monkeypatch.setattr(sb, 'KR_STOCK_CODES', set())
    monkeypatch.setattr(sd, '_default_db', lambda: db)

    # 新标的 + KR 型量能 → 指纹判 KR
    assert sb._is_korean_symbol('NEWKR') is True
    # 美盘例外覆盖优先于指纹
    monkeypatch.setattr(sb, 'US_SESSION_OVERRIDE', {'NEWKR'})
    assert sb._is_korean_symbol('NEWKR') is False


def test_ohlcv_1h_schema_detected_properly(tmp_path):
    """测试现役 alpha_os.db / hyperliquid_1h.db 的 ohlcv_1h 表结构 (TEXT ts)."""
    db = str(tmp_path / 'alpha_os.db')
    conn = sqlite3.connect(db)
    conn.execute(
        'CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, '
        'low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))'
    )
    now = datetime.now(timezone.utc)
    for d in range(1, 10):
        day = now - timedelta(days=d)
        for h in range(24):
            ts_str = (day.replace(hour=h, minute=0, second=0)).strftime('%Y-%m-%d %H:%M:%S')
            vol = 100.0 if (13 <= h < 21) else 10.0
            conn.execute('INSERT INTO ohlcv_1h VALUES (?, ?, 1, 1, 1, 1, ?)',
                         (ts_str, 'XYZ-ORCL', vol))
    conn.commit()
    conn.close()
    clear_cache()
    assert detect_by_volume('ORCL', db_path=db) == 'US'

