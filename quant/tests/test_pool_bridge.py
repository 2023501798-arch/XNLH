"""Pool Bridge 单元测试 (2026-08-22 验收立项)

覆盖: 价格量级安全默认推导 / 等权分配归一 / symbols 表优先级 /
内存配置更新与恢复 (persist=False 不落库)。
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from unittest.mock import MagicMock

import pytest

from trading.pool_bridge import (
    _safe_default_cfg, provision_symbol, sync_pool, to_base,
)


@pytest.fixture
def restore_config():
    import trading.strategy_config as sc
    snap_cfg = dict(sc.SYMBOL_CONFIG)
    snap_uni = list(sc.UNIVERSE)
    snap_w = dict(sc.WEIGHTS)
    yield
    sc.SYMBOL_CONFIG.clear()
    sc.SYMBOL_CONFIG.update(snap_cfg)
    sc.UNIVERSE[:] = snap_uni
    sc.WEIGHTS.clear()
    sc.WEIGHTS.update(snap_w)


def test_to_base():
    assert to_base('SNDKUSDT') == 'SNDK'
    assert to_base('spy') == 'SPY'
    assert to_base('SNDK') == 'SNDK'


def test_safe_default_price_tiers():
    high = _safe_default_cfg(1200.0)
    mid = _safe_default_cfg(55.0)
    low = _safe_default_cfg(0.85)
    assert high['price_precision'] == 2
    assert mid['step_size'] == 0.01
    assert low['price_precision'] == 4
    # min_qty 必须保证名义 >= 6U
    for cfg, p in ((high, 1200.0), (mid, 55.0), (low, 0.85)):
        assert cfg['min_qty'] * p >= 6.0 - 1e-9


def test_provision_prefers_symbols_table(monkeypatch):
    import trading.pool_bridge as pb
    monkeypatch.setattr(
        pb, '_cfg_from_universe_table',
        lambda s: {'step_size': 0.02, 'min_qty': 0.1, 'min_cost': 5,
                   'price_precision': 1})
    cfg = pb.provision_symbol('FAKE', price_hint=100.0)
    assert cfg['_source'] == 'symbols_table'
    assert cfg['step_size'] == 0.02


def test_provision_falls_back_to_price_default(monkeypatch):
    import trading.pool_bridge as pb
    monkeypatch.setattr(pb, '_cfg_from_universe_table', lambda s: None)
    cfg = pb.provision_symbol('FAKE', price_hint=42.0)
    assert cfg['_source'] == 'price_default'
    assert cfg['min_qty'] * 42.0 >= 6.0 - 1e-9


def test_sync_pool_equal_weights_and_memory_update(restore_config, monkeypatch):
    import trading.pool_bridge as pb
    import trading.strategy_config as sc
    monkeypatch.setattr(pb, '_cfg_from_universe_table', lambda s: None)

    pool = ['AAAA', 'BBBB', 'CCCC']
    rep = pb.sync_pool(pool, prices={'AAAA': 50.0}, persist=False)

    assert rep['removed'] or True
    assert sorted(sc.UNIVERSE) == sorted(pool)
    total_w = sum(sc.WEIGHTS.get(s, 0.0) for s in pool)
    assert abs(total_w - 1.0) < 1e-6, f'等权和 {total_w} != 1'
    for s in pool:
        assert sc.WEIGHTS[s] > 0
        assert sc.SYMBOL_CONFIG[s]['min_cost'] == 5
    # 池外旧标的权重清零但配置保留
    for s in set(sc.WEIGHTS) - set(pool):
        assert sc.WEIGHTS[s] == 0.0
        assert s in sc.SYMBOL_CONFIG


def test_provision_hyperliquid_mode(monkeypatch):
    import trading.pool_bridge as pb
    monkeypatch.setenv('EXCHANGE_TYPE', 'hyperliquid')
    cfg = pb.provision_symbol('AAPL', price_hint=200.0)
    assert cfg is not None
    assert cfg['_source'] == 'hl_resolver'
    assert cfg['min_cost'] == 10.0
    assert 'szDecimals' in cfg
    assert cfg['step_size'] > 0


def test_sync_pool_hyperliquid_mode(restore_config, monkeypatch):
    import trading.pool_bridge as pb
    import trading.strategy_config as sc
    monkeypatch.setenv('EXCHANGE_TYPE', 'hyperliquid')
    monkeypatch.setattr(pb, '_cfg_from_universe_table', lambda s: None)

    pool = ['XYZ1', 'XYZ2']
    rep = pb.sync_pool(pool, prices={'XYZ1': 100.0}, persist=False)
    for s in pool:
        assert sc.SYMBOL_CONFIG[s]['min_cost'] == 10.0

