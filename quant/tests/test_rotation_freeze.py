"""
Unit Tests for 14D Pool Rotation Freeze Logic
=============================================
验证:
  1. evaluate_transitions(allow_rotation=False) 严防 PRODUCTION 状态被动增减
     (SHADOW 不得晋升, PRODUCTION 不得降级)
  2. evaluate_transitions(allow_rotation=True) 允许正常轮换与状态变更

注: 原 _server_rotation_guard 的两个测试已随该脚本退役删除
    (13602a2 撤出 cron; 引擎整点热更新池子, 不再需要重启式守卫)。
"""

import os
import sys
import sqlite3
import pytest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from universe.registry import evaluate_transitions, get_all_symbols
from universe.db import init_db
import universe.config as ucfg


@pytest.fixture
def temp_universe_db(tmp_path, monkeypatch):
    dbp = str(tmp_path / "universe.db")
    monkeypatch.setattr(ucfg, "_DB_PATH", dbp)
    monkeypatch.setattr('universe.db._DB_PATH', dbp)
    # asset_score_v2 在模块顶部拷贝了 _DB_PATH 绑定 (from .config import _DB_PATH),
    # monkeypatch config 对象影响不到它 — 不补这行, compute_asset_scores 在测试里
    # 会读真实 dev 库 (2026-09-29 门禁修复后暴露: v2 轮换 demote 掉 mock 晋升的 AAA)。
    monkeypatch.setattr('universe.asset_score_v2._DB_PATH', dbp)
    monkeypatch.setenv("XNLH_UNIVERSE_DB", dbp)
    init_db(dbp)
    yield dbp


def test_production_frozen_when_rotation_disallowed(temp_universe_db):
    """当 allow_rotation=False 时，PRODUCTION 成员数必须物理冻结，不得增删"""
    conn = sqlite3.connect(temp_universe_db)
    # 模拟一个优秀的 SHADOW 标的和一个衰退的 PRODUCTION 标的
    conn.execute("INSERT OR REPLACE INTO symbols (symbol, state) VALUES ('AAA', 'SHADOW')")
    conn.execute("INSERT OR REPLACE INTO symbols (symbol, state) VALUES ('BBB', 'PRODUCTION')")
    conn.commit()
    conn.close()

    # Mock 使得 AAA 满足晋升条件，BBB 满足降级条件
    mock_evals = [{'window': '90D', 'pf': 1.5, 'score': 100, 'signal_count': 10, 'trades': 5}]
    with patch('universe.registry._check_shadow_to_production', return_value=('PRODUCTION', 'score high')), \
         patch('universe.registry._check_production_to_decay', return_value=('DECAY', 'score low')), \
         patch('universe.registry._count_1h_bars', return_value=1000), \
         patch('universe.registry.get_latest_eval', return_value=mock_evals):

        # 1. 禁用轮换 (非 14D 轮换周): 状态必须维持原样
        transitions = evaluate_transitions(allow_rotation=False)
        symbols = {s['symbol']: s['state'] for s in get_all_symbols()}
        assert symbols['AAA'] == 'SHADOW'
        assert symbols['BBB'] == 'PRODUCTION'
        assert len(transitions) == 0

        # 2. 启用轮换 (轮换周): 状态正常变更
        transitions = evaluate_transitions(allow_rotation=True)
        symbols = {s['symbol']: s['state'] for s in get_all_symbols()}
        assert symbols['AAA'] == 'PRODUCTION'
        assert symbols['BBB'] == 'DECAY'
        assert len(transitions) == 2
