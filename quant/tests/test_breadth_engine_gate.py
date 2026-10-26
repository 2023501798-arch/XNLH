"""引擎面包度门禁接线测试 — get_breadth_gate 读取语义 (ON/OFF/损坏/缺失)
+ engine 源码静态断言 (守卫在 preflight 之后、信号生成之前, fail-open)。
"""
import sqlite3
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, '..', '..'))

from trading import state as st


def _write_bg_local(db, raw):
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE IF NOT EXISTS shadow_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT OR REPLACE INTO shadow_state VALUES (?, ?)",
                 (st.K_BREADTH_GATE_STATE, raw))
    conn.commit()
    conn.close()


def test_bg_on(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(st, 'get_db_path', lambda n: str(tmp_path / n))
    _write_bg_local(str(tmp_path / 'trading_log.db'), json.dumps(
        {'state': 'ON', 'day': '2026-09-02', 'cycle': {'trigger': '2026-08-20'}}))
    d = st.get_breadth_gate()
    assert d['state'] == 'ON'
    assert d['cycle']['trigger'] == '2026-08-20'


def test_bg_off(tmp_path, monkeypatch):
    monkeypatch.setattr(st, 'get_db_path', lambda n: str(tmp_path / n))
    _write_bg_local(str(tmp_path / 'trading_log.db'), '{"state": "OFF"}')
    assert st.get_breadth_gate()['state'] == 'OFF'


def test_bg_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(st, 'get_db_path', lambda n: str(tmp_path / n))
    assert st.get_breadth_gate() is None


def test_bg_corrupt(tmp_path, monkeypatch):
    monkeypatch.setattr(st, 'get_db_path', lambda n: str(tmp_path / n))
    _write_bg_local(str(tmp_path / 'trading_log.db'), 'not json at all')
    assert st.get_breadth_gate() is None


def test_engine_guard_wiring():
    """静态断言: 守卫块存在于 run_cycle 内、fail-open 告警齐全。"""
    import importlib.util
    spec = importlib.util.find_spec('trading.engine')
    assert spec is not None and spec.origin is not None
    with open(spec.origin, encoding='utf-8') as source:
        src = source.read()
    assert 'get_breadth_gate' in src
    assert "breadth gate ON" in src
    assert "breadth gate read failed" in src
    # 守卫必须在信号生成之前 (alpha engine 调用)
    assert src.index('breadth gate ON') < src.index("Alpha Engine...")
    # 只拦 real/paper, shadow 观察不受门禁影响
    guard = src[src.index('Breadth Gate (BREADTH_GATE'):src.index('0.1 Update capital')]
    assert "['real', 'paper']" in guard

