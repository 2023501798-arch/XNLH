"""
Unit Tests for 14D Pool Rotation Freeze & Guard Logic
===================================================
验证:
  1. evaluate_transitions(allow_rotation=False) 严防 PRODUCTION 状态被动增减 (SHADOW 不得晋升, PRODUCTION 不得降级)
  2. evaluate_transitions(allow_rotation=True) 允许正常轮换与状态变更
  3. _server_rotation_guard 在 14D 冻结期内 (elapsed < 14) 静默维持运行 (返回 0, 不重启, 不发告警)
"""

import os
import sys
import sqlite3
import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from universe.registry import evaluate_transitions, update_symbol_state, get_all_symbols
from universe.db import init_db
import universe.config as ucfg
from scripts._server_rotation_guard import main as guard_main


@pytest.fixture
def temp_universe_db(tmp_path, monkeypatch):
    dbp = str(tmp_path / "universe.db")
    monkeypatch.setattr(ucfg, "_DB_PATH", dbp)
    monkeypatch.setattr('universe.db._DB_PATH', dbp)
    monkeypatch.setenv("XNLH_UNIVERSE_DB", dbp)
    monkeypatch.setattr('scripts._server_rotation_guard.UNIVERSE_DB', dbp)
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


def test_server_rotation_guard_within_14d_freeze(temp_universe_db, monkeypatch):
    """14D 轮换冻结期内 (elapsed < 14) 守卫无需重启引擎，亦不发送推迟告警"""
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    seven_days_ago = (datetime.now(timezone.utc) - timedelta(days=7)).strftime('%Y-%m-%d')

    conn = sqlite3.connect(temp_universe_db)
    conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('last_rotation_date', ?)", (seven_days_ago,))
    conn.commit()
    conn.close()

    mock_telegram = MagicMock()
    monkeypatch.setattr('scripts._server_rotation_guard._telegram', mock_telegram)

    with patch('os.system') as mock_sys:
        rc = guard_main()
        # 返回 0 (正常跳过)
        assert rc == 0
        # 绝不执行重启命令
        mock_sys.assert_not_called()
        # 绝不发送假告警 Telegram
        mock_telegram.assert_not_called()


def test_server_rotation_guard_restarts_on_bridge_ok(temp_universe_db, monkeypatch):
    """当存在当日 last_bridge_ok 时，守卫安全执行重启"""
    today = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    conn = sqlite3.connect(temp_universe_db)
    conn.execute("CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT)")
    conn.execute("INSERT OR REPLACE INTO kv (k, v) VALUES ('last_bridge_ok', ?)", (f"{today}T12:05:00",))
    conn.commit()
    conn.close()

    mock_telegram = MagicMock()
    monkeypatch.setattr('scripts._server_rotation_guard._telegram', mock_telegram)

    with patch('os.system', return_value=0) as mock_sys:
        rc = guard_main()
        assert rc == 0
        mock_sys.assert_called_once_with('sudo systemctl restart xnlh-real')
