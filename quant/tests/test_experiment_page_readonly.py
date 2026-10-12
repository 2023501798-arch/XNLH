"""T-BT-06 返工: 四个问题的定向回归。

1. 只读实例必须拒绝 save() 且不产生文件
2. 列表版本/日期取真实字段 (run_config.version / schedule.eval_dates)
3. 字段完整性按实际字段分别判定 (来源签名/数据覆盖/初始止损/资金费)
4. 损坏 config_json 必须与"记录不存在"区分 (500 vs 404)
"""
import hashlib
import json
import os
import shutil
import sqlite3

import pandas as pd
import pytest

from quant.backtest.pipeline.storage import ExperimentStore
from quant.backtest.pipeline.types import BacktestResult, PeriodResult

WT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DASHBOARD_APP = os.path.join(WT_ROOT, 'quant', 'dashboard', 'app.py')
EXPERIMENTS_TEMPLATE = os.path.join(WT_ROOT, 'quant', 'dashboard', 'templates', 'experiments.html')

SRC_DB = '/mnt/d/XNLH/data/experiments.db'
OLD_ID = 'EXP-20261009-113401-1372'


def _copy_src(tmp_path):
    dst = tmp_path / 'experiments.db'
    shutil.copy(SRC_DB, dst)
    return str(dst)


def _md5(path):
    return hashlib.md5(open(path, 'rb').read()).hexdigest()


def _ids(path):
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as conn:
        return sorted(r[0] for r in conn.execute('SELECT id FROM experiments'))


def _result_stub():
    return BacktestResult(
        initial_capital=500.0, final_equity=500.0, total_ret_pct=0.0, mdd_pct=0.0,
        total_trades=0, win_rate_pct=0.0, profit_factor=0.0, payoff_ratio=0.0,
        avg_win_pct=0.0, avg_loss_pct=0.0, periods=[], trades=[],
        equity_curve=pd.DataFrame({'timestamp': ['2026-01-01 00:00:00'],
                                   'equity': [500.0], 'drawdown_pct': [0.0]}),
        operator_names={'universe': 'U', 'gate': 'G', 'signal': 'S', 'exit': 'E'},
        config_fingerprint='stub', run_config={}, data_manifest={},
    )


def _seed_new_record(db_path):
    """用**写模式** store 造一条字段完整的新记录 (fixture 需要真实写入)。"""
    gate = type('D', (), {'passed': True, 'reason': 'ACTIVE', 'metadata': {}})()
    result = BacktestResult(
        initial_capital=500.0, final_equity=520.0, total_ret_pct=4.0, mdd_pct=-1.0,
        total_trades=1, win_rate_pct=100.0, profit_factor=2.0, payoff_ratio=1.0,
        avg_win_pct=4.0, avg_loss_pct=0.0,
        periods=[PeriodResult(
            period_idx=5, eval_date=pd.Timestamp('2026-06-23', tz='UTC'),
            gate_decision=gate, selected_assets=[], period_ret=0.04,
            cumulative_equity=520.0, total_trades=1,
            gate_history=[{'asof': '2026-06-23T00:00:00+00:00', 'passed': True,
                           'reason': 'ACTIVE', 'metadata': {}}],
            data_coverage={'requested_end': '2026-07-07T00:00:00+00:00',
                           'assets': {'XYZ-ARM': {'bars': 336,
                                                  'observed_end': '2026-07-07 00:00:00',
                                                  'ends_before_window': False}}},
            asset_pnl={'XYZ-ARM': 20.0},
        )],
        trades=[],
        equity_curve=pd.DataFrame({'timestamp': ['2026-06-22 23:00:00', '2026-07-20 23:00:00'],
                                   'equity': [500.0, 520.0],
                                   'drawdown_pct': [0.0, -1.0]}),
        operator_names={'universe': 'U', 'gate': 'G', 'signal': 'S', 'exit': 'E'},
        config_fingerprint='abc123',
        run_config={'version': 'backtest-causal-v1',
                    'schedule': {'eval_dates': ['2026-06-23T00:00:00+00:00',
                                                '2026-07-07T00:00:00+00:00']}},
        data_manifest={'sources': {}, 'code': {}, 'fingerprint': 'fp'},
    )
    return ExperimentStore(db_path).save(result, 'new style record')


def _ensure_trade_columns(db):
    """旧库可能缺 ALTER 补的列, 先补上再打补丁 (模拟真实旧库形态)。"""
    with sqlite3.connect(db) as conn:
        have = {r[1] for r in conn.execute('PRAGMA table_info(experiment_trades)')}
        for col in ('initial_stop', 'funding_paid'):
            if col not in have:
                conn.execute(f'ALTER TABLE experiment_trades ADD COLUMN {col} REAL DEFAULT 0')
        conn.commit()


def _patch_old_trades(db, **cols):
    _ensure_trade_columns(db)
    with sqlite3.connect(db) as conn:
        sets = ', '.join(f'{k}=?' for k in cols)
        conn.execute(f'UPDATE experiment_trades SET {sets} WHERE experiment_id=?'
                     ' AND trade_idx IN (0,1)', (*cols.values(), OLD_ID))
        conn.commit()


def _load_gap_helper():
    """字段缺口判定是纯函数模块, 直接 import — 不加载 Flask app, 避免全局状态污染。"""
    from quant.dashboard.experiment_gaps import field_gaps
    return field_gaps


# ─────────────────────────── 问题 1: 只读拒绝 save ───────────────────────────

def test_readonly_save_is_rejected_and_writes_nothing(tmp_path):
    db = _copy_src(tmp_path)
    before_md5, before_ids = _md5(db), _ids(db)
    store = ExperimentStore(db, read_only=True)
    assert store.read_only is True
    with pytest.raises(PermissionError, match='只读模式'):
        store.save(_result_stub(), 'should-fail')
    assert _md5(db) == before_md5, '只读实例不得改写库文件'
    assert _ids(db) == before_ids, '只读实例不得新增记录'


def test_readonly_save_on_missing_target_creates_no_file(tmp_path):
    ghost = tmp_path / 'ghost' / 'experiments.db'
    store = ExperimentStore(str(ghost), read_only=True)
    assert store.available is False
    with pytest.raises(PermissionError, match='只读模式'):
        store.save(_result_stub(), 'ghost')
    assert not ghost.exists(), '不得创建库文件'
    assert not ghost.parent.exists(), '不得创建目录'


def test_readonly_init_db_is_rejected(tmp_path):
    db = _copy_src(tmp_path)
    store = ExperimentStore(db, read_only=True)
    with pytest.raises(PermissionError, match='只读模式'):
        store._init_db()


# ─────────────────────── 问题 2: 列表版本/日期字段 ───────────────────────

def test_list_exposes_real_version_and_eval_dates(tmp_path):
    db = _copy_src(tmp_path)
    new_id = _seed_new_record(db)
    rows = {r['id']: r for r in ExperimentStore(db, read_only=True).list_experiments()}
    payload = json.loads(rows[new_id]['config_json'])
    assert payload['run_config']['version'] == 'backtest-causal-v1'
    assert payload['run_config']['schedule']['eval_dates'][0].startswith('2026-06-23')
    assert payload['run_config']['schedule']['eval_dates'][-1].startswith('2026-07-07')

    old_payload = json.loads(rows[OLD_ID]['config_json'])
    assert 'run_config' not in old_payload, '旧记录本就无版本信息'


def test_template_uses_real_version_and_date_columns():
    html = open(EXPERIMENTS_TEMPLATE, encoding='utf-8').read()
    assert "${esc(e.signal_op || '')}</td>" not in html, '不得用 signal_op 充当版本列'
    assert '点曲线' not in html, '不得用曲线点数充当日期列'
    assert 'dateRange(e)' in html, '日期列应取轮换日期范围'
    assert 'e.gaps && e.gaps.backtest_version' in html, '版本列应取真实回测版本'
    assert '未记录' in html, '缺失时必须显示"未记录"'


# ───────────────── 问题 3: 字段完整性按实际字段分别判定 ─────────────────

def test_gaps_report_source_coverage_and_trade_fields_separately(tmp_path):
    db = _copy_src(tmp_path)
    new_id = _seed_new_record(db)
    gaps = _load_gap_helper()

    g_new = gaps(ExperimentStore(db, read_only=True).get(new_id))
    assert g_new['missing_config_keys'] == []
    assert g_new['has_source_signature'] is True
    assert g_new['backtest_version'] == 'backtest-causal-v1'
    assert g_new['periods_total'] == 1
    assert g_new['periods_without_coverage'] == []
    assert g_new['has_coverage'] is True
    assert g_new['eval_dates'] == ['2026-06-23', '2026-07-07']
    assert g_new['curve_points'] == 2
    assert g_new['stop_funding_look_migrated'] is False

    g_old = gaps(ExperimentStore(db, read_only=True).get(OLD_ID))
    assert set(g_old['missing_config_keys']) == {'run_config', 'data_manifest', 'periods'}
    assert g_old['has_source_signature'] is False
    assert g_old['backtest_version'] is None
    assert g_old['periods_total'] == 0
    assert g_old['has_coverage'] is False
    assert g_old['trades_without_time'] == 76
    assert g_old['stop_funding_look_migrated'] is True


def test_funding_zero_is_valid_but_null_is_reported(tmp_path):
    db = _copy_src(tmp_path)
    _patch_old_trades(db, funding_paid=0, initial_stop=1.5,
                      entry_time='2026-06-24 17:00:00',
                      exit_time='2026-06-24 19:00:00')
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE experiment_trades SET funding_paid=NULL, initial_stop=NULL'
                     f' WHERE experiment_id=? AND trade_idx=1', (OLD_ID,))
        conn.commit()
    gaps = _load_gap_helper()(ExperimentStore(db, read_only=True).get(OLD_ID))
    assert gaps['trades_without_funding'] == 1, 'funding=0 不得计入未记录'
    assert gaps['trades_without_stop'] == 1, 'initial_stop=NULL 必须计入未记录'


def test_missing_coverage_reported_even_when_signature_present(tmp_path):
    db = _copy_src(tmp_path)
    payload = {'run_config': {'version': 'backtest-causal-v1',
                              'schedule': {'eval_dates': ['2026-06-23T00:00:00+00:00']}},
               'data_manifest': {'sources': {}},
               'periods': [{'period_idx': 5, 'eval_date': '2026-06-23',
                            'data_coverage': {}, 'gate_history': []}]}
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO experiments (id, created_at, name, universe_op, gate_op,"
            " signal_op, exit_op, initial_capital, final_equity, total_ret_pct, mdd_pct,"
            " total_trades, win_rate_pct, profit_factor, payoff_ratio, avg_win_pct,"
            " avg_loss_pct, config_fingerprint, config_json, tags)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ('EXP-NOCOV', '2026-10-12T00:00:00+00:00', 'no coverage', 'U', 'G', 'S', 'E',
             500.0, 500.0, 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 'fp',
             json.dumps(payload), ''))
        conn.commit()
    gaps = _load_gap_helper()(ExperimentStore(db, read_only=True).get('EXP-NOCOV'))
    assert gaps['has_source_signature'] is True, '来源签名确实齐备'
    assert gaps['has_coverage'] is False, '但覆盖缺失必须独立报出'
    assert gaps['periods_without_coverage'] == [5]


# ───────────────── 问题 4: 损坏配置 vs 记录不存在 ─────────────────

def test_broken_config_is_not_reported_as_missing_record(tmp_path):
    db = _copy_src(tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE experiments SET config_json=? WHERE id=?', ('{broken', OLD_ID))
        conn.commit()
    store = ExperimentStore(db, read_only=True)
    with pytest.raises(json.JSONDecodeError):
        store.compare(OLD_ID, OLD_ID)
    assert issubclass(json.JSONDecodeError, ValueError), '页面必须靠 isinstance 分支区分'


def test_missing_record_still_raises_plain_value_error(tmp_path):
    db = _copy_src(tmp_path)
    store = ExperimentStore(db, read_only=True)
    with pytest.raises(ValueError) as exc:
        store.compare('EXP-NOPE', 'EXP-NOPE')
    assert not isinstance(exc.value, json.JSONDecodeError)
    assert '不存在' in str(exc.value)


def test_gap_helper_flags_unreadable_config(tmp_path):
    db = _copy_src(tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE experiments SET config_json=? WHERE id=?',
                     ('not json at all', OLD_ID))
        conn.commit()
    gaps = _load_gap_helper()(ExperimentStore(db, read_only=True).get(OLD_ID))
    assert gaps['config_unreadable'] is True
    assert gaps['config_parse_error']
