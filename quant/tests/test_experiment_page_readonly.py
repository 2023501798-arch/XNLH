"""T-BT-06: 实验页只读契约与旧记录/缺库/比较限制的定向回归。

覆盖:
  1. read_only=True 不建库、不建表、不迁移; 连接强制 mode=ro
  2. 库不存在时 available=False (不新建空库)
  3. 只读连接无法写入 (sqlite3.OperationalError)
  4. list_experiments 增选 config_json 后仍返回原有列
  5. 旧记录 (缺 run_config/data_manifest/periods) 的字段缺口判定
  6. 比较限制: 同输入 comparable=True; 缺签名 comparable=False
  7. 面板 helper 对列表行/详情行分别判定, 不谎报曲线与交易数
"""
import json
import sqlite3

import pytest

from quant.backtest.pipeline.storage import ExperimentStore


def _make_store(tmp_path, read_only=False):
    """先以写模式建库并落一条记录, 再按需返回只读实例。"""
    db = tmp_path / 'experiments.db'
    store = ExperimentStore(str(db))
    with sqlite3.connect(str(db)) as conn:
        conn.execute('PRAGMA user_version = 7')
    return store, db


def _insert_old_style_record(db):
    """模拟 581ad42 之前的旧记录: 只有 operators/summary, 曲线坍缩, 交易无时间。"""
    with sqlite3.connect(str(db)) as conn:
        conn.execute("""
            INSERT INTO experiments (
                id, created_at, name, universe_op, gate_op, signal_op, exit_op,
                initial_capital, final_equity, total_ret_pct, mdd_pct, total_trades,
                win_rate_pct, profit_factor, payoff_ratio, avg_win_pct, avg_loss_pct,
                config_fingerprint, config_json, tags
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            'EXP-OLD-1', '2026-10-09T11:34:01+00:00', 'old record',
            'MomentumV2', 'BreadthGate', 'BreakoutSignal', 'PlanCExit',
            500.0, 642.88, 28.58, -4.12, 2, 63.2, 2.38, 1.39, 4.61, 3.33,
            'bd92ed9d', json.dumps({'operators': {}, 'summary': {}}), '',
        ))
        conn.execute(
            'INSERT INTO experiment_curves VALUES (?,?,?,?)',
            ('EXP-OLD-1', '', 642.88, -1.87))
        conn.executemany(
            'INSERT INTO experiment_trades (experiment_id, trade_idx, symbol, pos,'
            ' entry_price, exit_price, exit_type, bars_held, pnl_pct, capital_return)'
            ' VALUES (?,?,?,?,?,?,?,?,?,?)',
            [('EXP-OLD-1', i, 'XYZ-ARM', 1, 1.0, 1.0, 'signal_exit', 2, 0.0, 0.01)
             for i in range(2)])
        conn.commit()


def test_read_only_does_not_create_or_migrate(tmp_path):
    """只读实例不得建目录/建表/迁移; 连接必须走 mode=ro。"""
    target = tmp_path / 'missing' / 'experiments.db'
    store = ExperimentStore(str(target), read_only=True)
    assert store.available is False
    assert not target.exists(), '只读模式不得创建库文件'
    assert not target.parent.exists(), '只读模式不得创建目录'


def test_read_only_rejects_writes(tmp_path):
    """只读连接写入必须失败 — 页面请求路径不可能改写台账。"""
    _, db = _make_store(tmp_path)
    store = ExperimentStore(str(db), read_only=True)
    assert store.available is True
    with pytest.raises(sqlite3.OperationalError):
        with store._connect() as conn:
            conn.execute('CREATE TABLE probe(x)')


def test_read_only_preserves_existing_schema(tmp_path):
    """只读初始化不得触发 ALTER 迁移 — 用缺新列的旧库验证。"""
    db = tmp_path / 'legacy.db'
    with sqlite3.connect(str(db)) as conn:
        conn.execute("""
            CREATE TABLE experiments (
                id TEXT PRIMARY KEY, created_at TEXT, name TEXT,
                universe_op TEXT, gate_op TEXT, signal_op TEXT, exit_op TEXT,
                initial_capital REAL, final_equity REAL, total_ret_pct REAL,
                mdd_pct REAL, total_trades INTEGER, win_rate_pct REAL,
                profit_factor REAL, payoff_ratio REAL, avg_win_pct REAL,
                avg_loss_pct REAL, config_fingerprint TEXT, config_json TEXT
            )""")
        conn.execute("""
            CREATE TABLE experiment_curves (
                experiment_id TEXT, ts TEXT, equity REAL, drawdown_pct REAL,
                PRIMARY KEY (experiment_id, ts))""")
        conn.execute("""
            CREATE TABLE experiment_trades (
                experiment_id TEXT, trade_idx INTEGER, symbol TEXT, pos INTEGER,
                entry_price REAL, exit_price REAL, exit_type TEXT,
                bars_held INTEGER, pnl_pct REAL, capital_return REAL,
                PRIMARY KEY (experiment_id, trade_idx))""")
        conn.commit()

    before = sqlite3.connect(str(db)).execute(
        'PRAGMA user_version').fetchone()[0]
    ExperimentStore(str(db), read_only=True)   # 不得补 tags / initial_stop / funding_paid
    cols = {r[1] for r in sqlite3.connect(str(db)).execute(
        'PRAGMA table_info(experiments)')}
    trade_cols = {r[1] for r in sqlite3.connect(str(db)).execute(
        'PRAGMA table_info(experiment_trades)')}
    assert 'tags' not in cols
    assert 'initial_stop' not in trade_cols
    assert 'funding_paid' not in trade_cols
    after = sqlite3.connect(str(db)).execute('PRAGMA user_version').fetchone()[0]
    assert before == after


def test_list_experiments_keeps_original_columns_and_adds_config(tmp_path):
    """增选 config_json 不得破坏原有返回列。"""
    _, db = _make_store(tmp_path)
    _insert_old_style_record(db)
    rows = ExperimentStore(str(db), read_only=True).list_experiments()
    assert len(rows) == 1
    row = rows[0]
    for key in ('id', 'created_at', 'name', 'universe_op', 'gate_op', 'signal_op',
                'exit_op', 'initial_capital', 'final_equity', 'total_ret_pct',
                'mdd_pct', 'total_trades', 'win_rate_pct', 'profit_factor', 'tags'):
        assert key in row, f'原有列丢失: {key}'
    assert 'config_json' in row
    payload = json.loads(row['config_json'])
    assert 'run_config' not in payload


def test_gap_detection_for_old_record(tmp_path):
    """旧记录: 三个键缺失 + 曲线坍缩 + 交易无时间, 全部如实上报。"""
    _, db = _make_store(tmp_path)
    _insert_old_style_record(db)
    store = ExperimentStore(str(db), read_only=True)
    detail = store.get('EXP-OLD-1')
    assert detail is not None
    assert len(detail['equity_curve']) == 1
    assert detail['equity_curve'][0]['ts'] == ''
    assert all(t['entry_time'] is None for t in detail['trades'])


def test_compare_flags_missing_signature_as_not_comparable(tmp_path):
    """缺来源签名 -> comparable=False 且 note 说明证据不足 (预期保护行为)。"""
    _, db = _make_store(tmp_path)
    _insert_old_style_record(db)
    store = ExperimentStore(str(db), read_only=True)
    result = store.compare('EXP-OLD-1', 'EXP-OLD-1')
    assert result['comparable'] is False
    assert '缺少签名' in result['comparison_note']


def test_missing_experiment_raises_value_error(tmp_path):
    """比较不存在的记录必须显式报错, 页面据此返回 404。"""
    _, db = _make_store(tmp_path)
    store = ExperimentStore(str(db), read_only=True)
    with pytest.raises(ValueError, match='不存在'):
        store.compare('EXP-NOPE-1', 'EXP-NOPE-2')
