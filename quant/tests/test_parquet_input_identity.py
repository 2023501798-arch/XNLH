"""
Parquet 列存行情实际内容摘要与实验比较 (ExperimentStore.compare) 输入身份验证
========================================================================
验证:
1. 不同目录、不同 Parquet 内容: 不可比较 (comparable=False);
2. 同一路径修改行情后重新回测: 不可比较 (使用新上下文, comparable=False);
3. 相同 Parquet 内容仅换路径: 其余条件一致时可比较 (comparable=True);
4. SQLite 不变、实际命中的 Parquet 变化: 不可比较 (comparable=False);
5. 数据、代码、时间口径一致，仅策略参数变化: 保留合理的策略比较能力 (comparable=True);
6. 旧记录缺少判断所需证据: 明确不可比较并说明缺口，不把缺失摘要判为一致。
"""
import copy
import json
import sqlite3
import numpy as np
import pandas as pd
import pytest

from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog
from quant.backtest.pipeline.base import BacktestContext
from quant.backtest.pipeline.engine import PipelineBacktestEngine
from quant.backtest.pipeline.operators import (
    StaticUniverseOperator,
    PassThroughGateOperator,
    BreakoutSignalOperator,
    PlanCExitOperator,
)
from quant.backtest.pipeline.storage import ExperimentStore


def _create_synthetic_parquet(base_dir: str, symbol: str, price: float, n: int = 512) -> str:
    """在指定目录生成包含特定收盘价的合成 Parquet K 线"""
    cat = DuckDBCatalog(base_dir=base_dir)
    base_ts = 1767225600000
    frame = pd.DataFrame({
        'ts': np.arange(base_ts, base_ts + n * 3600000, 3600000, dtype=np.int64),
        'open': np.full(n, price),
        'high': np.full(n, price + 1.0),
        'low': np.full(n, price - 1.0),
        'close': np.full(n, price),
        'volume': np.full(n, 100.0),
    })
    path = cat.export_df_to_parquet(frame, symbol, freq="1h")
    cat.close()
    return path


def _create_synthetic_universe_db(path: str, symbols: list) -> str:
    """生成微型合成 universe.db"""
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS asset_scores (symbol TEXT, score REAL, eval_date TEXT)")
        conn.execute("CREATE TABLE IF NOT EXISTS universe (symbol TEXT PRIMARY KEY, is_active INTEGER)")
        for s in symbols:
            conn.execute("INSERT OR REPLACE INTO universe VALUES (?, 1)", (s,))
            conn.execute("INSERT INTO asset_scores VALUES (?, 1.0, '2026-01-05')", (s,))
        conn.commit()
    return path


def _run_single_symbol_backtest(catalog_dir: str, symbol: str, db_universe: str = None, exit_fee: float = None):
    """辅助构建并执行单标的回测，返回 BacktestResult"""
    cat = DuckDBCatalog(base_dir=catalog_dir)
    ctx = BacktestContext(catalog=cat, db_path_universe=db_universe)
    ctx.eval_df = pd.DataFrame({'symbol': [symbol], 'eval_date': [pd.Timestamp('2026-01-05', tz='UTC')]})

    exit_op = PlanCExitOperator()
    if exit_fee is not None:
        exit_op.params['fee_taker'] = exit_fee

    engine = PipelineBacktestEngine(
        universe=StaticUniverseOperator([symbol]),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=exit_op,
        pool_size=1,
        forward_days=7,
        rotation_days=7,
        warmup_bars=50,
        context=ctx,
    )
    result = engine.run()
    cat.close()
    return result


def test_scenario_1_different_dirs_different_parquet_content(tmp_path):
    """场景 1: 不同目录、不同 Parquet 内容 -> 不可比较 (comparable=False)"""
    dir_a = str(tmp_path / 'dir_a')
    dir_b = str(tmp_path / 'dir_b')
    _create_synthetic_parquet(dir_a, 'CRWV', price=100.0)
    _create_synthetic_parquet(dir_b, 'CRWV', price=900.0)

    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    r_a = _run_single_symbol_backtest(dir_a, 'CRWV')
    r_b = _run_single_symbol_backtest(dir_b, 'CRWV')

    # 断言帧 sha256 物理不同
    assert r_a.data_manifest['ohlcv']['CRWV']['sha256'] != r_b.data_manifest['ohlcv']['CRWV']['sha256']

    id_a = store.save(r_a, name='Exp-A')
    id_b = store.save(r_b, name='Exp-B')

    comp = store.compare(id_a, id_b)
    assert comp['comparable'] is False
    assert '标的行情数据(OHLCV)不一致' in comp['comparison_note']
    assert '不能直接归因于策略改进' in comp['comparison_note']


def test_scenario_2_same_path_modified_content_not_comparable(tmp_path):
    """场景 2: 同一路径修改行情后重新回测 -> 不可比较 (新上下文避免缓存掩盖)"""
    shared_dir = str(tmp_path / 'shared_cat')
    store = ExperimentStore(str(tmp_path / 'experiments.db'))

    _create_synthetic_parquet(shared_dir, 'CRWV', price=100.0)
    r1 = _run_single_symbol_backtest(shared_dir, 'CRWV')
    id1 = store.save(r1, name='Run-1')

    # 原地修改该路径文件内容
    _create_synthetic_parquet(shared_dir, 'CRWV', price=200.0)
    # 使用新上下文运行
    r2 = _run_single_symbol_backtest(shared_dir, 'CRWV')
    id2 = store.save(r2, name='Run-2')

    assert r1.data_manifest['ohlcv']['CRWV']['sha256'] != r2.data_manifest['ohlcv']['CRWV']['sha256']
    comp = store.compare(id1, id2)
    assert comp['comparable'] is False
    assert '标的行情数据(OHLCV)不一致' in comp['comparison_note']


def test_scenario_3_same_content_different_paths_is_comparable(tmp_path):
    """场景 3: 相同 Parquet 内容仅换路径 -> 其余条件一致时可比较 (comparable=True)"""
    dir_1 = str(tmp_path / 'loc_1')
    dir_2 = str(tmp_path / 'loc_2')
    # 构造逐字节相同的 K 线内容
    _create_synthetic_parquet(dir_1, 'CRWV', price=100.0)
    _create_synthetic_parquet(dir_2, 'CRWV', price=100.0)

    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    r1 = _run_single_symbol_backtest(dir_1, 'CRWV')
    r2 = _run_single_symbol_backtest(dir_2, 'CRWV')

    # 路径不同，但实际内容摘要完全一致
    assert r1.data_manifest['ohlcv']['CRWV']['source'] != r2.data_manifest['ohlcv']['CRWV']['source']
    assert r1.data_manifest['ohlcv']['CRWV']['sha256'] == r2.data_manifest['ohlcv']['CRWV']['sha256']

    id1 = store.save(r1, name='Path-1')
    id2 = store.save(r2, name='Path-2')

    comp = store.compare(id1, id2)
    assert comp['comparable'] is True
    assert '输入快照、代码与回放时间口径一致；策略参数差异见配置。' in comp['comparison_note']


def test_scenario_4_sqlite_unchanged_parquet_changed_not_comparable(tmp_path):
    """场景 4: SQLite 不变、实际命中的 Parquet 变化 -> 不可比较 (comparable=False)"""
    u_db = _create_synthetic_universe_db(str(tmp_path / 'universe.db'), ['CRWV'])
    dir_a = str(tmp_path / 'cat_a')
    dir_b = str(tmp_path / 'cat_b')
    _create_synthetic_parquet(dir_a, 'CRWV', price=100.0)
    _create_synthetic_parquet(dir_b, 'CRWV', price=500.0)

    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    r1 = _run_single_symbol_backtest(dir_a, 'CRWV', db_universe=u_db)
    r2 = _run_single_symbol_backtest(dir_b, 'CRWV', db_universe=u_db)

    # 基础 SQLite 源哈希相同
    assert r1.data_manifest['sources']['universe']['sha256'] == r2.data_manifest['sources']['universe']['sha256']
    # 但实际消费的 Parquet 帧哈希不同
    assert r1.data_manifest['ohlcv']['CRWV']['sha256'] != r2.data_manifest['ohlcv']['CRWV']['sha256']

    id1 = store.save(r1, name='SQLite-Parquet-1')
    id2 = store.save(r2, name='SQLite-Parquet-2')

    comp = store.compare(id1, id2)
    assert comp['comparable'] is False
    assert '标的行情数据(OHLCV)不一致' in comp['comparison_note']


def test_scenario_5_strategy_params_change_retains_comparability(tmp_path):
    """场景 5: 数据、代码、时间口径一致，仅策略参数变化 -> 保留合理策略比较能力 (comparable=True)"""
    cat_dir = str(tmp_path / 'stable_cat')
    _create_synthetic_parquet(cat_dir, 'CRWV', price=100.0)

    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    # 参数 1: 费率 0.0005
    r1 = _run_single_symbol_backtest(cat_dir, 'CRWV', exit_fee=0.0005)
    # 参数 2: 费率 0.01
    r2 = _run_single_symbol_backtest(cat_dir, 'CRWV', exit_fee=0.01)

    id1 = store.save(r1, name='Fee-Low')
    id2 = store.save(r2, name='Fee-High')

    # 断言保存后的配置中策略费率确实不同，避免自比较
    exp1 = store.get(id1)
    exp2 = store.get(id2)
    p1 = json.loads(exp1['config_json'])
    p2 = json.loads(exp2['config_json'])
    assert p1['run_config']['operators']['exit']['parameters']['params']['fee_taker'] == 0.0005
    assert p2['run_config']['operators']['exit']['parameters']['params']['fee_taker'] == 0.01
    assert (
        p1['run_config']['operators']['exit']['parameters']['params']['fee_taker']
        != p2['run_config']['operators']['exit']['parameters']['params']['fee_taker']
    )

    comp = store.compare(id1, id2)
    assert comp['comparable'] is True
    assert '输入快照、代码与回放时间口径一致；策略参数差异见配置。' in comp['comparison_note']
    assert 'diff' in comp


def _insert_raw_experiment(db_path: str, exp_id: str, config_json: str):
    """辅助插入包含指定 config_json 的实验记录，满足表结构非空约束"""
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            INSERT INTO experiments (
                id, created_at, name, universe_op, gate_op, signal_op, exit_op,
                initial_capital, final_equity, total_ret_pct, mdd_pct, total_trades,
                win_rate_pct, profit_factor, payoff_ratio, avg_win_pct, avg_loss_pct,
                config_fingerprint, config_json
            ) VALUES (?, '2026-01-01 00:00:00', 'Test', 'U', 'G', 'S', 'E', 500.0, 500.0, 0.0, 0.0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 'fp', ?)
        """, (exp_id, config_json))
        conn.commit()


def test_scenario_6_missing_evidence_explicitly_not_comparable_with_gaps(tmp_path):
    """场景 6: 旧记录缺少判断所需证据 -> 明确不可比较并说明具体缺口，禁止判为一致"""
    cat_dir = str(tmp_path / 'cat_evidence')
    _create_synthetic_parquet(cat_dir, 'CRWV', price=100.0)

    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    r_base = _run_single_symbol_backtest(cat_dir, 'CRWV')
    base_id = store.save(r_base, name='Base')

    # 6a. 缺失完整审计记录 (config_json = '{}')
    _insert_raw_experiment(store.db_path, 'EXP-EMPTY-1', '{}')
    _insert_raw_experiment(store.db_path, 'EXP-EMPTY-2', '{}')

    comp_empty = store.compare('EXP-EMPTY-1', 'EXP-EMPTY-2')
    assert comp_empty['comparable'] is False
    assert '缺少 run_config 或 data_manifest 审计记录' in comp_empty['comparison_note']
    assert '缺少签名' in comp_empty['comparison_note']

    # 6b. 缺失代码版本签名 (两份记录均缺失 code 签名，旧逻辑会误判 None == None)
    payload_no_code_1 = json.loads(store.get(base_id)['config_json'])
    payload_no_code_2 = copy.deepcopy(payload_no_code_1)
    payload_no_code_1['data_manifest']['code'] = None
    payload_no_code_2['data_manifest']['code'] = None

    _insert_raw_experiment(store.db_path, 'EXP-NO-CODE-1', json.dumps(payload_no_code_1))
    _insert_raw_experiment(store.db_path, 'EXP-NO-CODE-2', json.dumps(payload_no_code_2))

    comp_code = store.compare('EXP-NO-CODE-1', 'EXP-NO-CODE-2')
    assert comp_code['comparable'] is False
    assert '缺少代码签名摘要' in comp_code['comparison_note']

    # 6c. 缺失评估日历摘要
    payload_no_eval_1 = copy.deepcopy(payload_no_code_1)
    payload_no_eval_2 = copy.deepcopy(payload_no_code_1)
    payload_no_eval_1['data_manifest']['code'] = r_base.data_manifest['code']
    payload_no_eval_2['data_manifest']['code'] = r_base.data_manifest['code']
    payload_no_eval_1['data_manifest']['evaluation'] = None
    payload_no_eval_2['data_manifest']['evaluation'] = None

    _insert_raw_experiment(store.db_path, 'EXP-NO-EVAL-1', json.dumps(payload_no_eval_1))
    _insert_raw_experiment(store.db_path, 'EXP-NO-EVAL-2', json.dumps(payload_no_eval_2))

    comp_eval = store.compare('EXP-NO-EVAL-1', 'EXP-NO-EVAL-2')
    assert comp_eval['comparable'] is False
    assert '缺少评估日历摘要' in comp_eval['comparison_note']

    # 6d. 物理数据源缺失 sha256
    payload_no_src_sha = copy.deepcopy(payload_no_code_1)
    payload_no_src_sha['data_manifest']['code'] = r_base.data_manifest['code']
    payload_no_src_sha['data_manifest']['sources']['alpha'] = {'path': '/some/alpha.db'}  # 无 sha256

    _insert_raw_experiment(store.db_path, 'EXP-NO-SRC-SHA-1', json.dumps(payload_no_src_sha))
    _insert_raw_experiment(store.db_path, 'EXP-NO-SRC-SHA-2', json.dumps(payload_no_src_sha))

    comp_src = store.compare('EXP-NO-SRC-SHA-1', 'EXP-NO-SRC-SHA-2')
    assert comp_src['comparable'] is False
    assert '物理数据源 alpha 缺少文件 sha256 摘要' in comp_src['comparison_note']

    # 6e. 标的行情记录缺失 sha256
    payload_no_sym_sha = copy.deepcopy(payload_no_code_1)
    payload_no_sym_sha['data_manifest']['code'] = r_base.data_manifest['code']
    payload_no_sym_sha['data_manifest']['ohlcv']['CRWV'] = {'source': 'parquet'}  # 缺 sha256

    _insert_raw_experiment(store.db_path, 'EXP-NO-SYM-SHA-1', json.dumps(payload_no_sym_sha))
    _insert_raw_experiment(store.db_path, 'EXP-NO-SYM-SHA-2', json.dumps(payload_no_sym_sha))

    comp_sym = store.compare('EXP-NO-SYM-SHA-1', 'EXP-NO-SYM-SHA-2')
    assert comp_sym['comparable'] is False
    assert '标的 CRWV 缺少 K 线帧摘要' in comp_sym['comparison_note']

    # 6f. 缺少物理 ohlcv 源且 ohlcv 帧字典为空 (完全无任何行情源)
    payload_no_ohlcv = copy.deepcopy(payload_no_code_1)
    payload_no_ohlcv['data_manifest']['code'] = r_base.data_manifest['code']
    payload_no_ohlcv['data_manifest']['sources'] = {}  # 移除包括 catalog 在内的所有源
    payload_no_ohlcv['data_manifest']['ohlcv'] = {}

    _insert_raw_experiment(store.db_path, 'EXP-NO-OHLCV-1', json.dumps(payload_no_ohlcv))
    _insert_raw_experiment(store.db_path, 'EXP-NO-OHLCV-2', json.dumps(payload_no_ohlcv))

    comp_ohlcv = store.compare('EXP-NO-OHLCV-1', 'EXP-NO-OHLCV-2')
    assert comp_ohlcv['comparable'] is False
    assert '缺少行情数据摘要' in comp_ohlcv['comparison_note']

    # 6g. (R1 反例) 同时存在 SQLite 与 catalog 时，ohlcv 帧字典为空不能被 SQLite 兜底
    payload_mixed = copy.deepcopy(payload_no_code_1)
    payload_mixed['data_manifest']['code'] = r_base.data_manifest['code']
    payload_mixed['data_manifest']['sources']['ohlcv'] = {'path': '/some/hyperliquid_1h.db', 'sha256': 'a' * 64}
    payload_mixed['data_manifest']['sources']['catalog'] = {'type': 'duckdb_catalog', 'base_dir': '/some/catalog'}
    payload_mixed['data_manifest']['ohlcv'] = {}

    _insert_raw_experiment(store.db_path, 'EXP-MIXED-EMPTY-1', json.dumps(payload_mixed))
    _insert_raw_experiment(store.db_path, 'EXP-MIXED-EMPTY-2', json.dumps(payload_mixed))

    comp_mixed = store.compare('EXP-MIXED-EMPTY-1', 'EXP-MIXED-EMPTY-2')
    assert comp_mixed['comparable'] is False
    assert '列存行情缺少标的帧摘要' in comp_mixed['comparison_note']

    # 6h. (R2 反例) 记录了 WAL 却缺少 sha256 摘要时，不能被当成无 WAL
    payload_wal_no_sha = copy.deepcopy(payload_no_code_1)
    payload_wal_no_sha['data_manifest']['code'] = r_base.data_manifest['code']
    payload_wal_no_sha['data_manifest']['sources']['ohlcv'] = {
        'path': '/some/hyperliquid_1h.db',
        'sha256': 'b' * 64,
        'wal': {'path': '/some/hyperliquid_1h.db-wal'},  # 无 sha256
    }

    _insert_raw_experiment(store.db_path, 'EXP-WAL-NO-SHA-1', json.dumps(payload_wal_no_sha))
    _insert_raw_experiment(store.db_path, 'EXP-WAL-NO-SHA-2', json.dumps(payload_wal_no_sha))

    comp_wal = store.compare('EXP-WAL-NO-SHA-1', 'EXP-WAL-NO-SHA-2')
    assert comp_wal['comparable'] is False
    assert 'WAL 记录缺少 sha256 摘要' in comp_wal['comparison_note']

    # 6i. (R3 反例) code 只剩 {'installed_quant_rs': None} 时缺少源码文件摘要，不能判为可比
    payload_code_no_src = copy.deepcopy(payload_no_code_1)
    payload_code_no_src['data_manifest']['code'] = {'installed_quant_rs': None}

    _insert_raw_experiment(store.db_path, 'EXP-CODE-NO-SRC-1', json.dumps(payload_code_no_src))
    _insert_raw_experiment(store.db_path, 'EXP-CODE-NO-SRC-2', json.dumps(payload_code_no_src))

    comp_code_no_src = store.compare('EXP-CODE-NO-SRC-1', 'EXP-CODE-NO-SRC-2')
    assert comp_code_no_src['comparable'] is False
    assert '代码签名缺少 Python 源码文件摘要' in comp_code_no_src['comparison_note']
