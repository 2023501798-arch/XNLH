"""换池→装载 roundtrip 回归测试 (2026-08-22 验收打回 #1/#2)
=================================================
打回#1: load_pool_overrides 无调用方 → 换池静默不生效。
        本文件 test_run_real_wires_pool_loader 用源码契约锁死接线。
打回#2: 换池不清理 pool_symbols 淘汰行 → 重启后旧池并集复活。
        test_removed_symbols_do_not_revive 直接复现该场景。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from trading.pool_bridge import sync_pool
from trading.strategy_config import (
    SYMBOL_CONFIG, WEIGHTS, UNIVERSE, load_pool_overrides,
)
import trading.db as tdb


@pytest.fixture
def pool_db(tmp_path, monkeypatch):
    """trading_log.db 重定向到 tmp; 内存配置快照恢复。"""
    dbp = tmp_path / 'trading_log.db'
    monkeypatch.setattr(tdb, 'get_db_path',
                        lambda name='trading_log.db': str(dbp))
    snap = (dict(SYMBOL_CONFIG), list(UNIVERSE), dict(WEIGHTS))
    yield dbp
    SYMBOL_CONFIG.clear()
    SYMBOL_CONFIG.update(snap[0])
    UNIVERSE[:] = snap[1]
    WEIGHTS.clear()
    WEIGHTS.update(snap[2])


def test_removed_symbols_do_not_revive(pool_db):
    # 第一次换池: AAA+BBB
    sync_pool(['AAA', 'BBB'], prices={'AAA': 50.0, 'BBB': 30.0}, persist=True)
    assert load_pool_overrides() == 2
    assert sorted(UNIVERSE) == ['AAA', 'BBB']

    # 第二次换池: CCC 替换 AAA — 打回#2 场景
    sync_pool(['BBB', 'CCC'], prices={'BBB': 30.0, 'CCC': 80.0}, persist=True)

    # 装载后必须收敛到新池, AAA 不得复活
    assert load_pool_overrides() == 2
    assert sorted(UNIVERSE) == ['BBB', 'CCC']
    assert 'AAA' not in UNIVERSE
    assert WEIGHTS.get('AAA', 0) == 0
    assert 'AAA' not in SYMBOL_CONFIG or WEIGHTS.get('AAA', 0) == 0


def test_report_fields_meaningful(pool_db):
    UNIVERSE[:] = []  # 确定性基线
    rep = sync_pool(['XXX', 'YYY'], persist=True)
    assert set(rep['added']) == {'XXX', 'YYY'}, 'added 不得恒为空'
    rep2 = sync_pool(['YYY', 'ZZZ'], persist=True)
    assert set(rep2['added']) == {'ZZZ'}
    assert set(rep2['kept']) == {'YYY'}
    assert set(rep2['removed']) == {'XXX'}


def test_run_real_wires_pool_loader():
    # T-OPS-18 (2026-10-06): run_real.py 已归档至 archive/legacy/ — 读归档副本。
    # 本用例是源码契约断言 (历史实现里 load_pool_overrides 的接线), 保留以防
    # 归档副本被误改导致历史契约失真。
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    src = open(os.path.join(root, 'archive', 'legacy', 'run_real.py'), encoding='utf-8').read()
    assert 'load_pool_overrides' in src,         'run_real 未接线桥接池装载 — 换池将静默不生效 (验收打回#1)'
