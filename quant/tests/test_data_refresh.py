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


# ===== 2026-08-23 审计修复回归 =====

def test_assert_fresh_listed_exemption(sp_db):
    """退市豁免 (P1): 不在市标的冻结时间线不参与断言 — 防 fail-dead 死锁。"""
    db, now = sp_db
    # BBB 无数据但不在白名单 → 豁免; AAA 新鲜 → 整体通过
    assert dr.assert_fresh(db_path=db, max_age_hours=36,
                           listed=['AAAUSDT']) is True


def test_truncation_detected_and_partial_discarded(sp_db):
    """分页截断显式检出 (P2): 页数用满且探测仍有数据 → 记'断档'失败,
    且部分行不得落库 (防断言通过但尾部静默缺根)。"""
    db, now = sp_db

    def fetch(sym, interval, start=None):
        if sym == 'BBBUSDT':
            # 恒返满页 (1500 行, 多数为 forming 被过滤, 但页满即触发截断判定)
            return [[now - 5 * H + j * H, '1', '2', '0.5', '1.5', '9']
                    for j in range(dr.BATCH)]
        return []

    n, failed = dr.refresh_stock_perp(db_path=db, verbose=False,
                                      fetch_page=fetch)
    assert any(s == 'BBBUSDT' and '断档' in msg for s, msg in failed), failed
    c = sqlite3.connect(db)
    cnt = c.execute('SELECT COUNT(*) FROM ohlcv WHERE symbol=?',
                    ('BBBUSDT',)).fetchone()[0]
    c.close()
    assert cnt == 0, '截断标的部分行不得落库'


def test_metadata_all_interval_semantics(sp_db):
    """元数据全周期口径 (P2): bar_count/last_bar_ts 与原更新器契约一致
    (含存量 15m 行), 不得被 1h-only 口径静默改写。"""
    db, now = sp_db
    c = sqlite3.connect(db)
    c.execute('INSERT INTO ohlcv VALUES (?,?,?,?,?,?,?,?)',
              ('AAAUSDT', '15m', now - 1800_000, 10, 10.5, 9.8, 10.2, 5))
    c.commit()
    c.close()
    dr.refresh_stock_perp(db_path=db, verbose=False,
                          fetch_page=_mock_fetch(now))
    c = sqlite3.connect(db)
    meta = c.execute('SELECT last_bar_ts, bar_count FROM symbols '
                     "WHERE symbol='AAAUSDT'").fetchone()
    c.close()
    assert meta[1] == 3   # 1h×2 (旧+新) + 15m×1
    assert meta[0] == max(now - 2 * H, now - 1800_000)  # 全周期 MAX
