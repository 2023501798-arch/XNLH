"""T-BT-07 返工: 按真实行为修正旧库测试。

实测确认的契约 (不要凭空假设):
  - `--list` / `list_experiments()` 的 SQL 显式选了 `tags` 和 `config_json`,
    旧库没有这些列 -> OperationalError。只读模式不得偷偷补列, 所以契约是
    "明确报错且不改库"。
  - `--compare` / `compare()` 走 `SELECT *`, 不依赖 `tags`, 旧库上**能**工作,
    并且因为 `config_json` 是空对象而正确给出 comparable=False ("缺少签名")。
    这恰恰是想要的行为: 旧记录被明确标记为不可比, 而不是被静默当成可比。
  - 两种路径都不得改写库 (schema/行数/大小/mtime/md5 全不变), 且只读连接
    不得产生 -wal/-shm 旁文件。
"""
import hashlib
import os
import sqlite3
import subprocess
import sys

import pytest

WT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CLI = os.path.join(WT_ROOT, 'quant', 'scripts', 'run_modular_backtest.py')


def _make_legacy_db(path):
    with sqlite3.connect(str(path)) as conn:
        conn.execute("""CREATE TABLE experiments (
            id TEXT PRIMARY KEY, created_at TEXT, name TEXT,
            universe_op TEXT, gate_op TEXT, signal_op TEXT, exit_op TEXT,
            initial_capital REAL, final_equity REAL, total_ret_pct REAL,
            mdd_pct REAL, total_trades INTEGER, win_rate_pct REAL,
            profit_factor REAL, payoff_ratio REAL, avg_win_pct REAL,
            avg_loss_pct REAL, config_fingerprint TEXT, config_json TEXT)""")
        conn.execute("""CREATE TABLE experiment_curves (
            experiment_id TEXT, ts TEXT, equity REAL, drawdown_pct REAL,
            PRIMARY KEY (experiment_id, ts))""")
        conn.execute("""CREATE TABLE experiment_trades (
            experiment_id TEXT, trade_idx INTEGER, symbol TEXT, pos INTEGER,
            entry_price REAL, exit_price REAL, exit_type TEXT,
            bars_held INTEGER, pnl_pct REAL, capital_return REAL,
            PRIMARY KEY (experiment_id, trade_idx))""")
        conn.execute(
            "INSERT INTO experiments (id, created_at, name, universe_op, gate_op,"
            " signal_op, exit_op, initial_capital, final_equity, total_ret_pct, mdd_pct,"
            " total_trades, win_rate_pct, profit_factor, payoff_ratio, avg_win_pct,"
            " avg_loss_pct, config_fingerprint, config_json)"
            " VALUES ('EXP-LEGACY-1','2026-01-01T00:00:00+00:00','legacy record',"
            "'U','G','S','E',500,510,2.0,-1.0,1,100,2,1,1,0,'fp','{}')")
        conn.commit()


def _snapshot(path):
    with sqlite3.connect(f'file:{path}?mode=ro', uri=True) as conn:
        schema = [(r[0], r[1]) for r in conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name")]
        counts = {t: conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]
                  for t, _ in schema}
    return {
        'md5': hashlib.md5(open(path, 'rb').read()).hexdigest(),
        'mtime_ns': os.stat(path).st_mtime_ns,
        'size': os.path.getsize(path),
        'schema': schema,
        'counts': counts,
    }


def _cols(path, table):
    return {r[1] for r in sqlite3.connect(str(path)).execute(
        f'PRAGMA table_info({table})')}


def _run_cli_on(db_path, *extra):
    """对**指定**库跑 CLI (原缺陷: 固定用 q.db, 从没碰过待测库)。"""
    return subprocess.run(
        [sys.executable, CLI, '--experiment-db', str(db_path), *extra],
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300, cwd=WT_ROOT,
    )


def test_list_on_legacy_db_fails_loudly_and_never_migrates(tmp_path):
    """旧库 --list: 缺 tags/config_json 列 -> 明确报错, 绝不补列、绝不改库。"""
    legacy = tmp_path / 'legacy.db'
    _make_legacy_db(legacy)
    before = _snapshot(legacy)

    r = _run_cli_on(legacy, '--list')

    assert r.returncode != 0, '旧格式库列举必须显式失败, 不能静默返回空列表'
    assert 'no such column' in (r.stdout + r.stderr), '错误应指明缺列'
    assert _snapshot(legacy) == before, '只读列举不得改写旧库'
    assert 'tags' not in _cols(legacy, 'experiments'), '只读模式不得 ALTER 补列'


def test_compare_on_legacy_db_works_and_flags_not_comparable(tmp_path):
    """旧库 --compare: 走 SELECT * 不依赖 tags, 能工作; 因缺签名而 comparable=False。

    这是想要的行为 — 旧记录被明确标记不可比, 而不是被静默当成可比。
    """
    legacy = tmp_path / 'legacy.db'
    _make_legacy_db(legacy)
    before = _snapshot(legacy)

    r = _run_cli_on(legacy, '--compare', 'EXP-LEGACY-1', 'EXP-LEGACY-1')

    assert r.returncode == 0, f'旧库比较应能工作: {r.stdout[-300:]}'
    assert '缺少签名' in r.stdout, '必须标明旧记录缺少来源签名'
    assert '不能直接归因于策略改进' in r.stdout
    assert _snapshot(legacy) == before, '比较成功也不得改写库'


def test_readonly_store_on_legacy_db_no_sidecar_files(tmp_path):
    """只读连接不得产生 -wal/-shm; list 抛 OperationalError, compare 可用。"""
    from quant.backtest.pipeline.storage import ExperimentStore
    legacy = tmp_path / 'legacy.db'
    _make_legacy_db(legacy)
    before = _snapshot(legacy)

    store = ExperimentStore(str(legacy), read_only=True)
    assert store.available is True
    with pytest.raises(sqlite3.OperationalError):
        store.list_experiments()
    result = store.compare('EXP-LEGACY-1', 'EXP-LEGACY-1')
    assert result['comparable'] is False, '旧记录必须被判为不可比'

    assert _snapshot(legacy) == before
    assert not os.path.exists(str(legacy) + '-wal'), '只读连接不得产生 WAL'
    assert not os.path.exists(str(legacy) + '-shm'), '只读连接不得产生 SHM'


def test_readonly_store_reads_current_format_db(tmp_path):
    """对照: 当前格式库在只读路径下正常读出 (证明上面失败确是旧格式所致)。"""
    from quant.backtest.pipeline.storage import ExperimentStore
    current = tmp_path / 'current.db'
    ExperimentStore(str(current))
    before = _snapshot(current)

    store = ExperimentStore(str(current), read_only=True)
    assert store.list_experiments() == []
    assert _snapshot(current) == before


def test_documented_legacy_behavior_matches_readme():
    """README 必须写清旧格式库的真实行为 (不是含糊的"旧记录局限")。"""
    readme = os.path.join(WT_ROOT, 'quant', 'backtest', 'README.md')
    text = open(readme, encoding='utf-8').read()
    assert 'no such column: tags' in text, 'README 应写明旧库列举会报缺列错误'
    assert '只读路径不会补列' in text, 'README 应说明只读模式不会补列'
