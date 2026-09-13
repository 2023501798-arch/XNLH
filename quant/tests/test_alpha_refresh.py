"""refresh_alpha_os 单元测试: 幂等/增量/forming-bar 隔离/ts 格式。

注入 fake fetch_page (本地被币安地域屏蔽), 不真连 fapi。
"""
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, '..', '..'))
from universe.data_refresh import refresh_alpha_os

TEST_DB = '/tmp/_test_alpha_os.db'

def _mk_kline(ts_ms, close=100.0):
    return [ts_ms, '100.0', '101.0', '99.0', str(close), '1000.0',
            0, 0, 0, 0, 0, 0]


def _mk_db():
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    conn = sqlite3.connect(TEST_DB)
    conn.execute(
        'CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, '
        'low REAL, close REAL, volume REAL, PRIMARY KEY (ts, symbol))')
    base = int(datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc).timestamp() * 1000)
    conn.executemany(
        'INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)',
        [(datetime.fromtimestamp((base + i * 3600000) / 1000, tz=timezone.utc)
          .strftime('%Y-%m-%d %H:%M:%S'), 'SAMSUNG', 100, 101, 99, 100, 10)
         for i in range(24)])
    conn.commit()
    conn.close()
    return base


def test_incremental_and_idempotent():
    base = _mk_db()
    now_ms = int(time.time() * 1000)
    # 库内已有 24 根 (0-23h), fapi 返回 23-26h 四根 (第 23 根已存在, 应跳过)
    klines = [_mk_kline(base + i * 3600000) for i in (23, 24, 25, 26)]
    n, failed = refresh_alpha_os(db_path=TEST_DB, fetch_page=lambda s, iv, st: klines)
    assert n == 3, f'expected 3 new bars, got {n}'
    assert failed == []
    conn = sqlite3.connect(TEST_DB)
    cnt = conn.execute(
        "SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='SAMSUNG'").fetchone()[0]
    assert cnt == 27, f'expected 27 total, got {cnt}'
    mx = conn.execute(
        "SELECT MAX(ts) FROM ohlcv_1h WHERE symbol='SAMSUNG'").fetchone()[0]
    assert mx.startswith('2026-09-02'), f'ts format wrong: {mx}'
    conn.close()
    # 幂等: 再跑一遍, 零新增
    n2, _ = refresh_alpha_os(db_path=TEST_DB, fetch_page=lambda s, iv, st: klines)
    assert n2 == 0, f'idempotency broken: {n2}'


def test_forming_bar_excluded():
    _mk_db()
    now_ms = int(time.time() * 1000)
    forming = _mk_kline(now_ms)  # 当前未闭合小时
    n, _ = refresh_alpha_os(db_path=TEST_DB,
                            fetch_page=lambda s, iv, st: [forming])
    assert n == 0, f'forming bar leaked: {n}'
    conn = sqlite3.connect(TEST_DB)
    cnt = conn.execute(
        "SELECT COUNT(*) FROM ohlcv_1h WHERE ts > '2026-09-02'").fetchone()[0]
    assert cnt == 0
    conn.close()


def test_per_symbol_commit_and_skip_ahead():
    base = _mk_db()
    # Bounded overlap begins 200h before MAX, allowing middle gaps to heal.
    # New-row counts remain incremental even when old bars are re-upserted.
    later = [_mk_kline(base + 27 * 3600000), _mk_kline(base + 28 * 3600000)]
    calls = []

    def fake(sym, iv, start):
        calls.append(start)
        return later
    n, failed = refresh_alpha_os(db_path=TEST_DB, fetch_page=fake)
    assert n == 2 and failed == []
    assert calls[0] == base + (23 - 200) * 3600000, f'overlap cursor wrong: {calls[0]}'
    os.remove(TEST_DB)
    print('all passed')
