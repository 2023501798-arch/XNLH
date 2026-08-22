"""data_refresh 单测 (2026-08-23) — 本地被币安地域屏蔽, mock fetch_page 验证逻辑

覆盖:
  1. 增量拉新: 只插 > 已有 MAX(ts) 的已闭合 bar; forming bar 不入库
  2. symbols 元数据 (last_bar_ts/bar_count) 随之更新
  3. assert_fresh: 新鲜通过 / 陈旧抛异常 (fail-closed 语义)
"""
import os
import sqlite3
import sys
import time

import pytest

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)  # code_check 以 quant/ 为 cwd 跑 pytest, 需根路径 import quant.universe

from quant.universe import data_refresh as dr

H = 3600_000  # 1h in ms


@pytest.fixture
def sp_db(tmp_path):
    """返回 (db_path, now) — 同一 now 供 mock 使用, 避免 ms 级漂移让"旧bar"变"新bar"。"""
    db = str(tmp_path / 'stock_perp.db')
    c = sqlite3.connect(db)
    c.execute('CREATE TABLE ohlcv (symbol TEXT, interval TEXT, ts INTEGER, '
              'open REAL, high REAL, low REAL, close REAL, volume REAL, '
              'PRIMARY KEY (symbol, interval, ts))')
    c.execute('CREATE TABLE symbols (symbol TEXT PRIMARY KEY, base TEXT, '
              'last_bar_ts INTEGER, bar_count INTEGER, updated_at TEXT)')
    now = int(time.time() * 1000)
    # 已有一根 3 小时前的旧 bar; symbols 表两个标的
    c.execute('INSERT INTO ohlcv VALUES (?,?,?,?,?,?,?,?)',
              ('AAAUSDT', '1h', now - 3 * H, 10, 11, 9, 10, 100))
    c.execute('INSERT INTO symbols VALUES (?,?,?,?,?)',
              ('AAAUSDT', 'AAA', now - 3 * H, 1, 'old'))
    c.execute('INSERT INTO symbols VALUES (?,?,?,?,?)',
              ('BBBUSDT', 'BBB', None, None, None))
    c.commit()
    c.close()
    return db, now


def _mock_fetch(now):
    """AAA: 1 根闭合新 bar + 1 根 forming bar; BBB: 2 根闭合新 bar。"""
    def fetch(sym, interval, start=None):
        if sym == 'AAAUSDT':
            return [
                [now - 2 * H, '10', '12', '9', '11', '200'],   # 已闭合, 新
                [now - 3 * H, '10', '11', '9', '10', '100'],   # 已存在 (去重)
                [now,          '11', '13', '10', '12', '50'],  # forming, 丢弃
            ]
        return [
            [now - 2 * H, '5', '6', '4', '5.5', '300'],
            [now - 1 * H, '5.5', '6', '5', '5.8', '310'],
        ]
    return fetch


def test_refresh_incremental_and_forming_bar_dropped(sp_db):
    db, now = sp_db
    n, failed = dr.refresh_stock_perp(db_path=db, verbose=False,
                                      fetch_page=_mock_fetch(now))
    assert failed == []
    c = sqlite3.connect(db)
    rows = c.execute("SELECT ts FROM ohlcv WHERE symbol='AAAUSDT' "
                     "AND interval='1h' ORDER BY ts").fetchall()
    # 旧 1 根 + 新 1 根; forming 与重复都不入库
    assert len(rows) == 2 and rows[-1][0] == now - 2 * H
    meta = c.execute("SELECT last_bar_ts, bar_count FROM symbols "
                     "WHERE symbol='AAAUSDT'").fetchone()
    assert meta[0] == now - 2 * H and meta[1] == 2
    # BBB 之前零数据 → 新增 2 根
    assert c.execute("SELECT COUNT(*) FROM ohlcv WHERE symbol='BBBUSDT'").fetchone()[0] == 2
    c.close()


def test_assert_fresh_pass_and_fail(sp_db):
    db, now = sp_db
    # BBB 无数据 → 陈旧 → 抛异常 (fail-closed)
    with pytest.raises(RuntimeError, match='BBBUSDT'):
        dr.assert_fresh(db_path=db, max_age_hours=36)
    c = sqlite3.connect(db)
    c.execute('INSERT INTO ohlcv VALUES (?,?,?,?,?,?,?,?)',
              ('BBBUSDT', '1h', now - 1 * H, 5, 6, 4, 5, 300))
    c.commit()
    c.close()
    assert dr.assert_fresh(db_path=db, max_age_hours=36) is True
