"""交易时段指纹识别回归 (2026-08-24 执行线)
================================================
覆盖: KR 型/US 型量能分布判定、数据不足返回 None、
美盘例外覆盖优先于指纹、新标的自动归类。
"""
import os
import sqlite3
import time
from pathlib import Path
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
    import quant.core.sessions as sb
    import quant.config.session_detect as sd

    monkeypatch.setattr(sb, 'KR_STOCK_CODES', set())
    monkeypatch.setattr(sd, '_default_db', lambda: db)

    # 新标的 + KR 型量能 → 指纹判 KR
    assert sb._is_korean_symbol('NEWKR') is True
    # 美盘例外覆盖优先于指纹
    monkeypatch.setattr(sb, 'US_SESSION_OVERRIDE', {'NEWKR'})
    assert sb._is_korean_symbol('NEWKR') is False


def test_ohlcv_1h_schema_detected_properly(tmp_path):
    """测试现役 alpha_os.db / hyperliquid_1h.db 的 ohlcv_1h 表结构 (TEXT ts)。"""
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


def test_jp_symbols_classify_kr_window(tmp_path, monkeypatch):
    """T-FIX-13 蓝本侧回归: 日股必须落在 KR 同时窗, 且**不依赖成交量指纹**。

    Python 蓝本 `classify_session` 无独立 JP 类型 (冻结层), 日股经 JP_STOCK_CODES
    显式映射为 'KR' —— 与 Rust 引擎 `signal_session_is_kr` 的 Jp 显式映射同窗
    (UTC 0..6), 两侧收益口径一致。

    本测试把指纹数据源换成"美股压倒性"的库以证明显式映射优先于指纹:
    修复前 KIOXIA/SOFTBANK 只靠 `detect_by_volume`, 数据一偏即静默翻 'US',
    而 `is_eod`/东证假日仍按 JP 规则 → T-42 式割裂复现。
    """
    db = _make_db(tmp_path, kr_v=10.0, us_v=100.0, sym='KIOXIA')
    clear_cache()
    import quant.core.sessions as sb
    import quant.config.session_detect as sd

    monkeypatch.setattr(sd, '_default_db', lambda: db)
    # 指纹被引向 US 仍须返回 KR —— 显式映射替代"恰好落对窗口"。
    assert sb.classify_session('KIOXIA') == 'KR'
    assert sb.classify_session('XYZ-KIOXIA') == 'KR'
    assert sb.classify_session('SOFTBANK') == 'KR'
    assert sb.classify_session('XYZ-SOFTBANK') == 'KR'
    # 对照: 美股与冻结例外不得被带偏。
    assert sb.classify_session('XYZ-SNDK') == 'US'



@pytest.fixture
def session_sources(tmp_path, monkeypatch):
    """Keep all discovered layouts private while using the real resolver/consumer."""
    import config.paths as paths
    import config.session_detect as sd

    selected = tmp_path / 'selected'
    legacy = tmp_path / 'legacy'
    (legacy / 'quant' / 'config').mkdir(parents=True)
    (legacy / 'data').mkdir()
    monkeypatch.setattr(sd, '__file__', str(legacy / 'quant' / 'config' / 'session_detect.py'))
    monkeypatch.setattr(paths, 'DATA_DIR', selected)
    monkeypatch.setattr(paths, 'DB_ALPHA_OS', str(selected / 'alpha_os.db'))
    monkeypatch.setenv('XNLH_DATA_DIR', str(selected))
    clear_cache()
    yield sd, paths, selected, legacy / 'data'
    clear_cache()


def _source_db(directory, name='alpha_os.db', market='KR'):
    directory.mkdir(parents=True, exist_ok=True)
    db = Path(_make_db(directory, kr_v=100 if market == 'KR' else 10,
                       us_v=100 if market == 'US' else 10, sym='SOURCECHECK'))
    target = directory / name
    db.rename(target)
    return target


def test_session_explicit_missing_directory_does_not_discover_legacy(session_sources):
    sd, _, selected, legacy = session_sources
    old = _source_db(legacy)
    before = old.read_bytes()
    assert sd.detect_by_volume('SOURCECHECK') is None
    assert Path(sd._default_db()).parent == selected
    assert not selected.exists()
    assert old.read_bytes() == before


def test_session_real_classify_consumer_respects_missing_selected_source(session_sources):
    sd, _, selected, legacy = session_sources
    from quant.core.sessions import classify_session

    old = _source_db(legacy)
    before = old.read_bytes()
    assert classify_session('XYZ-SOURCECHECK') == 'US'
    assert sd.detect_by_volume('SOURCECHECK') is None
    assert not selected.exists()
    assert old.read_bytes() == before


def test_session_current_environment_overrides_previously_imported_paths(session_sources, monkeypatch):
    sd, paths, selected, legacy = session_sources
    _source_db(legacy, market='KR')
    chosen = _source_db(selected, name='hyperliquid_1h.db', market='US')
    monkeypatch.setattr(paths, 'DATA_DIR', legacy)
    monkeypatch.setattr(paths, 'DB_ALPHA_OS', str(legacy / 'alpha_os.db'))
    assert Path(sd._default_db()) == chosen
    assert sd.detect_by_volume('SOURCECHECK') == 'US'


def test_session_default_cache_is_bound_to_resolved_source(session_sources, monkeypatch):
    sd, _, selected, legacy = session_sources
    _source_db(selected, name='hyperliquid_1h.db', market='KR')
    _source_db(legacy, name='hyperliquid_1h.db', market='US')
    assert sd.detect_by_volume('SOURCECHECK') == 'KR'
    monkeypatch.setenv('XNLH_DATA_DIR', str(legacy))
    assert sd.detect_by_volume('SOURCECHECK') == 'US'
    monkeypatch.setenv('XNLH_DATA_DIR', str(selected))
    assert sd.detect_by_volume('SOURCECHECK') == 'KR'


def test_session_relative_explicit_file_cache_tracks_working_directory(session_sources, monkeypatch):
    sd, _, selected, legacy = session_sources
    _source_db(selected, market='KR')
    _source_db(legacy, market='US')
    monkeypatch.chdir(selected)
    assert sd.detect_by_volume('SOURCECHECK', db_path='alpha_os.db') == 'KR'
    monkeypatch.chdir(legacy)
    assert sd.detect_by_volume('SOURCECHECK', db_path='alpha_os.db') == 'US'


def test_session_explicit_file_precedes_default_and_missing_file_never_falls_back(session_sources):
    sd, _, selected, legacy = session_sources
    _source_db(legacy, market='KR')
    chosen = _source_db(selected, market='US')
    assert sd.detect_by_volume('SOURCECHECK', db_path=chosen) == 'US'
    missing = selected / 'absent.db'
    assert sd.detect_by_volume('SOURCECHECK', db_path=missing) is None
    assert not missing.exists()


@pytest.mark.parametrize('name', ['hyperliquid_1h.db', 'alpha_os.db'])
def test_session_selected_role_and_legacy_alias_compatibility(session_sources, monkeypatch, name):
    sd, _, selected, legacy = session_sources
    _source_db(legacy, market='US')
    chosen = _source_db(selected, name=name, market='KR')
    assert Path(sd._default_db()) == chosen
    assert sd.detect_by_volume('SOURCECHECK') == 'KR'
    if name == 'alpha_os.db':
        (selected / 'hyperliquid_1h.db').symlink_to('alpha_os.db')
        clear_cache()
        assert sd.detect_by_volume('SOURCECHECK') == 'KR'
    monkeypatch.delenv('XNLH_DATA_DIR')
    assert sd.detect_by_volume('SOURCECHECK') == 'KR'


@pytest.mark.parametrize('bad_kind', ['empty', 'corrupt', 'directory'])
def test_session_present_invalid_preferred_role_is_not_replaced(session_sources, bad_kind):
    sd, _, selected, legacy = session_sources
    _source_db(legacy, market='KR')
    _source_db(selected, market='KR')
    preferred = selected / 'hyperliquid_1h.db'
    if bad_kind == 'directory':
        preferred.mkdir()
    else:
        preferred.write_bytes(b'' if bad_kind == 'empty' else b'not a SQLite database')
    before = sorted(str(p.relative_to(selected)) for p in selected.rglob('*'))
    assert sd.detect_by_volume('SOURCECHECK') is None
    assert sorted(str(p.relative_to(selected)) for p in selected.rglob('*')) == before


def test_session_without_environment_keeps_legacy_discovery(session_sources, monkeypatch):
    sd, _, selected, legacy = session_sources
    chosen = _source_db(legacy, market='KR')
    monkeypatch.delenv('XNLH_DATA_DIR')
    assert Path(sd._default_db()) == chosen
    assert sd.detect_by_volume('SOURCECHECK') == 'KR'
    assert not selected.exists()


def test_session_relative_selected_directory_stays_selected(session_sources, monkeypatch):
    sd, _, selected, legacy = session_sources
    _source_db(legacy, market='KR')
    monkeypatch.chdir(selected.parent)
    monkeypatch.setenv('XNLH_DATA_DIR', selected.name)
    assert sd.detect_by_volume('SOURCECHECK') is None
    assert Path(sd._default_db()).parent == selected
    assert not selected.exists()


def test_session_explicit_filename_uri_characters_remain_filename(session_sources):
    sd, _, selected, _ = session_sources
    # '?' is illegal on Windows NTFS, while '#', '%', and ' ' remain URI-special characters on both OSes.
    filename = 'market #1 %.db' if os.name == 'nt' else 'market #1?.db'
    chosen = _source_db(selected, name=filename, market='KR')
    before = chosen.read_bytes()
    assert sd.detect_by_volume('SOURCECHECK', db_path=chosen) == 'KR'
    assert chosen.read_bytes() == before
    assert sorted(p.name for p in selected.iterdir()) == [filename]


def test_session_cache_respects_requested_lookback(session_sources):
    sd, _, selected, _ = session_sources
    chosen = _source_db(selected, market='KR')
    with sqlite3.connect(chosen) as conn:
        conn.execute('DELETE FROM ohlcv WHERE ts > ?', (int(time.time() * 1000) - 3 * 86400000,))
    assert sd.detect_by_volume('SOURCECHECK', db_path=chosen, lookback_days=1) is None
    assert sd.detect_by_volume('SOURCECHECK', db_path=chosen, lookback_days=30) == 'KR'


@pytest.mark.parametrize('use_wal', [False, True])
def test_session_cached_result_tracks_selected_file_changes(session_sources, use_wal):
    sd, _, selected, _ = session_sources
    chosen = _source_db(selected, market='KR')
    with sqlite3.connect(chosen) as writer:
        if use_wal:
            assert writer.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
        assert sd.detect_by_volume('SOURCECHECK', db_path=chosen) == 'KR'
        writer.execute(
            "UPDATE ohlcv SET volume=CASE "
            "WHEN CAST(strftime('%H', ts / 1000.0, 'unixepoch') AS INT) BETWEEN 13 AND 20 "
            "THEN 1000 ELSE 1 END")
        writer.commit()
        if use_wal:
            assert Path(str(chosen) + '-wal').stat().st_size > 0
        assert sd.detect_by_volume('SOURCECHECK', db_path=chosen) == 'US'
