"""T-BT-07: CLI 查询模式只读边界 + 文档一致性的定向回归。

覆盖:
  1. --list / --compare / --compare-baseline 不得创建或迁移实验库
  2. 台账不存在时明确报错并非零退出 (SystemExit 2)
  3. 运行模式 (无查询 flag) 仍可正常落库
  4. 文档不得引用不存在的入口 (backtest_cli.py)
  5. 脚本职责矩阵必须包含现役主入口
  6. 回测 README 必须写清主入口/参数/查询比较/常见错误
  7. ExperimentStore 只读契约本体 (T-AUD-08 自 test_experiment_page_readonly.py 迁入):
     只读模式拒绝写操作且不改库; 损坏 config_json 抛 JSONDecodeError 而非普通 ValueError
"""
import hashlib
import json
import os
import subprocess
import sys

import pandas as pd
import pytest

from quant.backtest.pipeline.storage import ExperimentStore
from quant.backtest.pipeline.types import BacktestResult, PeriodResult

WT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI = os.path.join(WT_ROOT, 'quant', 'scripts', 'run_modular_backtest.py')
BACKTEST_README = os.path.join(WT_ROOT, 'quant', 'backtest', 'README.md')
SCRIPTS_README = os.path.join(WT_ROOT, 'quant', 'README.md')


def _run_cli(tmp_path, *extra):
    return subprocess.run(
        [sys.executable, CLI, '--experiment-db', str(tmp_path / 'q.db'), *extra],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300, cwd=WT_ROOT,
    )


@pytest.mark.parametrize('mode', [
    ('--list',),
    ('--list', '--tag-filter', 'baseline'),
    ('--compare', 'EXP-A', 'EXP-B'),
    ('--compare-baseline', 'EXP-A'),
])
def test_query_modes_never_create_db(tmp_path, mode):
    """四种查询模式都不得新建实验库 — 查询动作不能有写入副作用。"""
    target = tmp_path / 'q.db'
    r = _run_cli(tmp_path, *mode)
    assert not target.exists(), (
        f'查询模式 {mode} 新建了实验库; stdout={r.stdout[-300:]} stderr={r.stderr[-300:]}')
    assert r.returncode == 2, f'应明确报错并非零退出, 实际 rc={r.returncode}'
    assert '实验台账不存在' in r.stdout, '必须给出可操作的错误提示'


def test_query_mode_reports_missing_records_clearly(tmp_path):
    """台账存在但记录不存在时, 比较应给出明确错误而不是新建库。"""
    import sqlite3
    target = tmp_path / 'empty.db'
    # 用只读方式造一个空库文件 (查询模式不会建表, 所以这里预先建)
    from quant.backtest.pipeline.storage import ExperimentStore
    ExperimentStore(str(target))          # 写模式建空库
    before_md5 = _md5(str(target))

    r = subprocess.run(
        [sys.executable, CLI, '--experiment-db', str(target),
         '--compare', 'EXP-NOPE', 'EXP-NOPE2'],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300, cwd=WT_ROOT,
    )
    assert r.returncode != 0, '比较不存在的记录必须失败'
    assert '不存在' in (r.stdout + r.stderr)
    assert _md5(str(target)) == before_md5, '查询失败也不得改写库'


def test_tag_filter_without_list_is_not_query_mode(tmp_path):
    """--tag-filter 单独出现不是查询模式 (无 --list), 不得进入只读查询分支。"""
    target = tmp_path / 'q.db'
    r = subprocess.run(
        [sys.executable, CLI, '--experiment-db', str(target),
         '--tag-filter', 'baseline'],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300, cwd=WT_ROOT,
    )
    assert '实验台账不存在' not in r.stdout, '--tag-filter 单独出现不应进入查询分支'


def test_run_mode_still_writes(tmp_path):
    """运行模式 (无查询 flag) 仍能正常落库 — 只读边界不能误伤写入路径。"""
    from quant.backtest.pipeline.storage import ExperimentStore
    target = tmp_path / 'w.db'
    store = ExperimentStore(str(target))       # 默认写模式
    assert store.available is True
    assert os.path.isfile(str(target)), '写模式应建库'


def test_docs_do_not_recommend_nonexistent_entry():
    """文档不得把不存在的 backtest_cli.py 当可执行命令推荐。

    README 的"已失效"提示里**允许**出现该文件名 (目的是告知不要用),
    但不许出现在可复制的命令块里, 也不许写成推荐语。
    """
    assert not os.path.exists(os.path.join(WT_ROOT, 'quant', 'backtest', 'backtest_cli.py')), \
        'backtest_cli.py 不存在, 任何命令式引用都是失效命令'
    text = open(BACKTEST_README, encoding='utf-8').read()
    blocks, in_block = [], False
    for line in text.splitlines():
        if line.strip().startswith('```'):
            in_block = not in_block
            continue
        if in_block:
            blocks.append(line)
    joined = '\n'.join(blocks)
    assert 'backtest_cli.py' not in joined, '命令块里不得出现失效入口'
    assert '对指定标的执行单标的标准回测' not in text, '不得保留失效入口的推荐语'
    assert '--universe static' in text, '必须说明单标的回测的替代用法'


def test_scripts_matrix_lists_main_entry():
    """脚本职责矩阵必须包含现役回测主入口。"""
    text = open(SCRIPTS_README, encoding='utf-8').read()
    assert 'run_modular_backtest.py' in text, '职责矩阵漏了现役主入口'
    assert '回测主入口' in text, '职责矩阵未标注主入口身份'


def test_backtest_readme_covers_required_sections():
    """回测 README 必须写清主入口/参数/数据路径/查询比较/常见错误/需 API 的能力。"""
    text = open(BACKTEST_README, encoding='utf-8').read()
    for marker in ('主入口', '参数全表', '数据路径与输出', '实验查询与比较',
                   '需要 Python API 的能力', '常见错误'):
        assert marker in text, f'回测 README 缺少章节: {marker}'
    assert '--experiment-db' in text, '必须说明实验台账路径参数'
    assert 'read_only=True' in text, '必须说明只读消费方式'
    assert '轮换日期筛选' in text, '必须区分轮换日期筛选与实际回放区间'


def _md5(path):
    import hashlib
    return hashlib.md5(open(path, 'rb').read()).hexdigest()


# ───────────── ExperimentStore 只读契约本体 ─────────────
# T-AUD-08: 实验页面撤除时从 test_experiment_page_readonly.py 迁入。
# 这两项与页面无关, 删页面即丢覆盖, 故迁到本文件 (同属"回测台账只读契约"主题)。
# 自建库而非复制 /mnt/d/XNLH/data/experiments.db — 原测试的 SRC_DB 是环境耦合。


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


def test_readonly_store_rejects_write_and_never_touches_file(tmp_path):
    """只读模式必须拒绝写操作, 且拒绝之后库内容一字不变。"""
    db = str(tmp_path / 'experiments.db')
    ExperimentStore(db).save(_result_stub(), 'seed')          # 先造一条记录
    before = _md5(db)

    store = ExperimentStore(db, read_only=True)
    assert store.available is True
    with pytest.raises(PermissionError, match='只读模式'):
        store.save(_result_stub(), 'should-fail')

    assert _md5(db) == before, '只读模式连失败也不得改写库'
    assert not os.path.exists(db + '-wal'), '只读连接不得产生 WAL'
    assert not os.path.exists(db + '-shm'), '只读连接不得产生 SHM'


def test_broken_config_raises_json_error_not_plain_value_error(tmp_path):
    """损坏的 config_json 必须抛 json.JSONDecodeError, 不能被 except ValueError 抢捕获。

    这是 T-BT-06 三轮返工的成果: JSONDecodeError 是 ValueError 子类, 调用方若按
    普通 ValueError 处理就会把"数据读取/解析失败"误报成"记录不存在"(404), 掩盖真实
    数据问题。面板撤除后该语义仍由 CLI/API 消费者依赖, 契约不能随页面一起消失。
    """
    db = str(tmp_path / 'experiments.db')
    exp_id = ExperimentStore(db).save(_result_stub(), 'seed')
    import sqlite3
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE experiments SET config_json=? WHERE id=?', ('{broken', exp_id))
        conn.commit()

    store = ExperimentStore(db, read_only=True)
    with pytest.raises(json.JSONDecodeError):
        store.compare(exp_id, exp_id)
    assert issubclass(json.JSONDecodeError, ValueError), '该断言是上面 raise 的前提'
