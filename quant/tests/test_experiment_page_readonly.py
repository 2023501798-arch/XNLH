"""T-BT-06 二轮返工: 详情接口 config 解包 + 覆盖页"已记录"判定的回归。

覆盖上一轮漏掉的两处:
  1. 详情接口的 config 必须是 JSON 对象 (不是 [payload, null] 数组)
  2. data_coverage/assets 缺失时不得显示"完整"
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
from quant.dashboard.experiment_gaps import field_gaps

WT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP_PATH = os.path.join(WT_ROOT, 'quant', 'dashboard', 'app.py')
TEMPLATE_PATH = os.path.join(WT_ROOT, 'quant', 'dashboard', 'templates', 'experiments.html')

SRC_DB = '/mnt/d/XNLH/data/experiments.db'
OLD_ID = 'EXP-20261009-113401-1372'


def _copy_src(tmp_path):
    dst = tmp_path / 'experiments.db'
    shutil.copy(SRC_DB, dst)
    return str(dst)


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


def _seed_full_record(db_path, coverage=None):
    """造一条字段完整的新记录; coverage 可指定 data_coverage (默认带 assets)。"""
    if coverage is None:
        coverage = {'requested_end': '2026-07-07T00:00:00+00:00',
                    'assets': {'XYZ-ARM': {'bars': 336,
                                           'observed_end': '2026-07-07 00:00:00',
                                           'ends_before_window': False}}}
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
            data_coverage=coverage, asset_pnl={'XYZ-ARM': 20.0},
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
    return ExperimentStore(db_path).save(result, 'full record')


# ───────────── 问题 1: 详情接口 config 必须是对象 ─────────────

def _detail_config(db_path, exp_id):
    """复刻详情接口的 config 组装逻辑 (与 app.py 一致, 不启动 Flask)。"""
    from quant.dashboard.experiment_gaps import config_payload
    store = ExperimentStore(db_path, read_only=True)
    detail = store.get(exp_id)
    if detail is None:
        return None, None
    gaps = field_gaps(detail)
    if gaps.get('config_unreadable'):
        return None, gaps
    payload, _ = config_payload(detail)
    return payload, gaps


def test_detail_config_is_dict_not_tuple(tmp_path):
    """config 必须是 dict — 上一轮直接赋值 (payload, error) 元组导致变成数组。"""
    db = _copy_src(tmp_path)
    exp_id = _seed_full_record(db)
    payload, _ = _detail_config(db, exp_id)
    assert isinstance(payload, dict), f'config 必须是对象, 实际 {type(payload).__name__}'
    assert 'run_config' in payload
    assert 'data_manifest' in payload
    assert 'periods' in payload
    assert payload['run_config']['version'] == 'backtest-causal-v1'
    assert len(payload['periods']) == 1


def test_detail_config_not_list_even_for_old_record(tmp_path):
    """旧记录 (无三键) 的 config 也必须是 dict, 不能是 [payload, null]。"""
    db = _copy_src(tmp_path)
    payload, _ = _detail_config(db, OLD_ID)
    assert isinstance(payload, dict)
    assert 'run_config' not in payload, '旧记录本就无 run_config'


def test_app_source_unpacks_config_payload():
    """app.py 必须解包 config_payload 的返回值, 不能直接赋给 detail['config']。"""
    src = open(APP_PATH, encoding='utf-8').read()
    assert "payload, _parse_error = _experiment_config_payload(detail)" in src, \
        '详情接口必须解包 (payload, parse_error)'
    assert "detail['config'] = payload" in src
    assert "detail['config'] = _experiment_config_payload(detail)" not in src, \
        '不得把元组直接赋给 config'


# ───────────── 问题 2: 覆盖页先判"已记录" ─────────────

def test_gaps_flag_missing_assets_coverage(tmp_path):
    """data_coverage.assets 缺失 -> has_coverage=False (供页面显示"未记录")。"""
    db = _copy_src(tmp_path)
    exp_id = _seed_full_record(db, coverage={'requested_end': '2026-07-07T00:00:00+00:00',
                                             'assets': {}})
    store = ExperimentStore(db, read_only=True)
    gaps = field_gaps(store.get(exp_id))
    assert gaps['periods_total'] == 1
    assert gaps['has_coverage'] is False, 'assets 为空 = 覆盖未记录, 不能算已记录'
    assert gaps['periods_without_coverage'] == [5]


def test_gaps_flag_fully_absent_coverage(tmp_path):
    """data_coverage 整个缺失 -> 同样 has_coverage=False。"""
    db = _copy_src(tmp_path)
    exp_id = _seed_full_record(db, coverage={})
    store = ExperimentStore(db, read_only=True)
    gaps = field_gaps(store.get(exp_id))
    assert gaps['has_coverage'] is False
    assert gaps['periods_without_coverage'] == [5]


def test_gaps_true_when_coverage_present(tmp_path):
    """覆盖信息确实存在 -> has_coverage=True (页面才允许显示"完整")。"""
    db = _copy_src(tmp_path)
    exp_id = _seed_full_record(db)
    gaps = field_gaps(ExperimentStore(db, read_only=True).get(exp_id))
    assert gaps['has_coverage'] is True
    assert gaps['periods_without_coverage'] == []


def test_template_guards_coverage_recorded_before_complete():
    """模板必须先判 coverageRecorded, 再判完整 — 空 assets 不得显示绿色"完整"。"""
    html = open(TEMPLATE_PATH, encoding='utf-8').read()
    assert 'coverageRecorded' in html, '覆盖页必须先判"覆盖信息是否已记录"'
    assert 'const coverageRecorded = assets && Object.keys(assets).length > 0;' in html
    # 完整徽章必须只在 coverageRecorded 为真时出现
    assert "!coverageRecorded" in html, '未记录分支必须存在'
    assert '无法判断是否完整' in html, '未记录时必须说明无法判断'
    # 未记录徽章
    assert '<span class="badge gap">未记录</span>' in html


def test_template_coverage_cell_not_blanket_ok():
    """单元格不得再用"incomplete 为 0 即完整"的写法。"""
    html = open(TEMPLATE_PATH, encoding='utf-8').read()
    old = "${incomplete.length\n                ? `<span class=\"warn\">"
    assert old not in html, '不得保留"incomplete 为 0 就显示完整"的旧写法'
    assert '${coverageRecorded ? Object.keys(assets).length' in html, \
        '覆盖标的数在未记录时应显示未记录'


# ───────────── 防回归: 上一轮已修的四项不能破 ─────────────

def test_readonly_save_still_rejected(tmp_path):
    db = _copy_src(tmp_path)
    before = hashlib.md5(open(db, 'rb').read()).hexdigest()
    store = ExperimentStore(db, read_only=True)
    with pytest.raises(PermissionError, match='只读模式'):
        store.save(_result_stub(), 'should-fail')
    assert hashlib.md5(open(db, 'rb').read()).hexdigest() == before


def test_broken_config_still_500_not_404(tmp_path):
    db = _copy_src(tmp_path)
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE experiments SET config_json=? WHERE id=?', ('{broken', OLD_ID))
        conn.commit()
    store = ExperimentStore(db, read_only=True)
    with pytest.raises(json.JSONDecodeError):
        store.compare(OLD_ID, OLD_ID)
    assert issubclass(json.JSONDecodeError, ValueError)
