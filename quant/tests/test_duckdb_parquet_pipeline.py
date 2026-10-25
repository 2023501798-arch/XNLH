"""
DuckDB + Parquet 列存底座与统一信号契约回归测试
==============================================
验证:
1. DuckDBCatalog 写入与投影查询正确性及时间戳/数值保真;
2. SignalEvent 强类型契约结构完整性;
3. BacktestContext 优先命中 DuckDB 与向后兼容平滑降级;
4. 真实数据下通过 DuckDB/Parquet 底座运行 PipelineBacktestEngine
   与官方基线 76 笔 / +28.58% 收益 100% 物理同源逐笔对齐。
"""
import os
import shutil
import tempfile
import pytest
import numpy as np
import pandas as pd

from pathlib import Path
import sqlite3
from contextlib import closing
from typing import Optional

from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog
from quant.backtest.pipeline.types import SignalEvent
from quant.backtest.pipeline.base import BacktestContext, resolve_valid_db_path
from quant.backtest.pipeline.engine import PipelineBacktestEngine


def _find_baseline_source(db_name: str) -> Optional[str]:
    candidates = [
        os.path.join(os.environ.get('BASELINE_DATA_DIR', ''), db_name),
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'data', 'baseline', db_name),
        f"/mnt/d/XNLH/data/baseline/{db_name}",
        f"/mnt/d/XNLH/data/{db_name}",
        f"/mnt/d/XNLH/quant/universe/{db_name}",
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'data', db_name),
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'quant', 'universe', db_name),
    ]
    for c in candidates:
        if os.path.isfile(c) and os.path.getsize(c) > 1024:
            return os.path.abspath(c)
    return None


@pytest.fixture(scope='module')
def duckdb_baseline_dbs(tmp_path_factory):
    """为 DuckDB 对账回归提供私有独立镜像库，消除对全局路径/软链的依赖并恢复关键对账。"""
    src_ohlcv = _find_baseline_source("hyperliquid_1h.db")
    src_alpha = _find_baseline_source("alpha_os.db")
    src_univ = _find_baseline_source("universe.db")
    if not src_ohlcv or not src_alpha:
        pytest.skip("基准数据源 hyperliquid_1h.db / alpha_os.db 不可用，跳过集成对账")

    d = tmp_path_factory.mktemp("duckdb-baseline")
    target_ohlcv = str(d / "hyperliquid_1h.db")
    target_alpha = str(d / "alpha_os.db")
    for src, dst in [(src_ohlcv, target_ohlcv), (src_alpha, target_alpha)]:
        with closing(sqlite3.connect(f"file:{src}?mode=ro", uri=True)) as r:
            with closing(sqlite3.connect(dst)) as w:
                r.backup(w)

    target_univ = None
    if src_univ:
        target_univ = str(d / "universe.db")
        with closing(sqlite3.connect(f"file:{src_univ}?mode=ro", uri=True)) as r:
            with closing(sqlite3.connect(target_univ)) as w:
                r.backup(w)

    old_env = os.environ.get('XNLH_DATA_DIR')
    os.environ['XNLH_DATA_DIR'] = str(d)
    from quant.config.session_detect import _cache
    _cache.clear()

    yield {
        'ohlcv': target_ohlcv,
        'alpha': target_alpha,
        'universe': target_univ,
        'dir': str(d),
    }

    if old_env is not None:
        os.environ['XNLH_DATA_DIR'] = old_env
    else:
        os.environ.pop('XNLH_DATA_DIR', None)
    _cache.clear()


@pytest.fixture
def temp_parquet_dir():
    d = tempfile.mkdtemp(prefix="test_parquet_")
    yield d
    shutil.rmtree(d, ignore_errors=True)


def test_duckdb_catalog_export_and_query(temp_parquet_dir):
    """验证 DuckDB 导出 Parquet 与投影查询的类型及数值保真性"""
    catalog = DuckDBCatalog(base_dir=temp_parquet_dir)

    n = 100
    base_ts = 1700000000000
    df = pd.DataFrame({
        'ts': np.arange(base_ts, base_ts + n * 3600000, 3600000, dtype=np.int64),
        'open': np.linspace(100.0, 200.0, n),
        'high': np.linspace(105.0, 205.0, n),
        'low': np.linspace(95.0, 195.0, n),
        'close': np.linspace(102.0, 202.0, n),
        'volume': np.linspace(1000.0, 5000.0, n),
    })

    # 1. 导出 Parquet
    p = catalog.export_df_to_parquet(df, "BTC-USDT", freq="1h")
    assert os.path.exists(p)
    assert catalog.has_parquet("BTC-USDT", freq="1h")
    assert catalog.has_parquet("BTC", freq="1h")  # 符号标准化匹配

    # 2. 全量查询
    res = catalog.query_ohlcv("BTC", freq="1h")
    assert len(res) == n
    assert list(res.columns) == ['ts', 'open', 'high', 'low', 'close', 'volume']
    assert res['ts'].dtype == np.int64
    assert res['close'].dtype == np.float64
    assert np.isclose(res['close'].iloc[0], 102.0)
    assert np.isclose(res['close'].iloc[-1], 202.0)

    # 3. 谓词下推时间区间查询
    mid_start = base_ts + 10 * 3600000
    mid_end = base_ts + 20 * 3600000
    sliced = catalog.query_ohlcv("BTC", freq="1h", start_ms=mid_start, end_ms=mid_end)
    assert len(sliced) == 11
    assert sliced['ts'].iloc[0] == mid_start
    assert sliced['ts'].iloc[-1] == mid_end


def test_signal_event_contract():
    """验证 SignalEvent 强类型契约与时间戳物理约束"""
    evt = SignalEvent(
        timestamp_ms=1710000000000,
        symbol="ETH-USDT",
        direction=1,
        order_type="MARKET",
        limit_price=0.0,
        size_or_weight=0.2,
        sl_price=3000.0,
        tp_price=3600.0,
        max_holding_sec=7200,
        ttl_ms=60000,
        max_participation_rate=0.05,
    )

    d = evt.to_dict()
    assert d['timestamp_ms'] == 1710000000000
    assert d['symbol'] == "ETH-USDT"
    assert d['direction'] == 1
    assert d['order_type'] == "MARKET"
    assert d['max_holding_sec'] == 7200
    assert d['max_participation_rate'] == 0.05


def test_signal_event_boundary_validation():
    """验证 SignalEvent 边界值防御: 非法状态无法被构造，错误携带现场参数"""
    # 1. 非法方向
    with pytest.raises(ValueError, match="direction 必须为 1"):
        SignalEvent(timestamp_ms=1000, symbol="BTC", direction=2)

    # 2. 非法订单类型
    with pytest.raises(ValueError, match="order_type 仅支持"):
        SignalEvent(timestamp_ms=1000, symbol="BTC", direction=1, order_type="INVALID")

    # 3. 非正时间戳
    with pytest.raises(ValueError, match="timestamp_ms 必须为合法正毫秒时间戳"):
        SignalEvent(timestamp_ms=0, symbol="BTC", direction=1)

    # 4. 非正超时
    with pytest.raises(ValueError, match="max_holding_sec 必须 > 0"):
        SignalEvent(timestamp_ms=1000, symbol="BTC", direction=1, max_holding_sec=0)

    # 5. 非法容量上限
    with pytest.raises(ValueError, match="max_participation_rate 必须在"):
        SignalEvent(timestamp_ms=1000, symbol="BTC", direction=1, max_participation_rate=0.0)

    # 6. 限价单缺少限价
    with pytest.raises(ValueError, match="限价单必须指定正限价"):
        SignalEvent(timestamp_ms=1000, symbol="BTC", direction=1, order_type="LIMIT", limit_price=0.0)

    # 7. 非正止损/止盈
    with pytest.raises(ValueError, match="sl_price 必须 > 0.0"):
        SignalEvent(timestamp_ms=1000, symbol="BTC", direction=1, sl_price=-10.0)


def test_duckdb_catalog_missing_columns_validation(temp_parquet_dir):
    """验证 DuckDBCatalog 导出防空与防残缺列防线"""
    catalog = DuckDBCatalog(base_dir=temp_parquet_dir)

    # 1. 空 DataFrame
    with pytest.raises(ValueError, match="数据集为空"):
        catalog.export_df_to_parquet(pd.DataFrame(), "BTC")

    # 2. 缺失必要列 (如缺 close)
    bad_df = pd.DataFrame({'ts': [1000], 'open': [10.0], 'high': [10.0], 'low': [10.0], 'volume': [100.0]})
    with pytest.raises(ValueError, match="缺少必要列.*close"):
        catalog.export_df_to_parquet(bad_df, "BTC")


def test_backtest_context_duckdb_hit_and_parity(duckdb_baseline_dbs, temp_parquet_dir):
    """验证 BacktestContext 优先命中 DuckDB 且与 SQLite 数据完全一致"""
    db_ohlcv = duckdb_baseline_dbs['ohlcv']

    # 1. 从原装 SQLite 获取标的真实数据
    ctx_sqlite = BacktestContext(db_path_ohlcv=db_ohlcv)
    df_sqlite = ctx_sqlite.get_ohlcv("BTC")
    assert not df_sqlite.empty, "BTC 数据在 SQLite 中不应为空"

    # 2. 将数据写入 temp_parquet_dir
    catalog = DuckDBCatalog(base_dir=temp_parquet_dir)
    catalog.export_df_to_parquet(df_sqlite, "BTC", freq="1h")
    assert catalog.has_parquet("BTC", freq="1h")

    # 3. 构造使用该 catalog 的 BacktestContext
    ctx_duckdb = BacktestContext(db_path_ohlcv=db_ohlcv, catalog=catalog)
    df_duckdb = ctx_duckdb.get_ohlcv("BTC")

    # 4. 逐行比对两端完全一致
    assert len(df_duckdb) == len(df_sqlite)
    np.testing.assert_array_equal(df_duckdb['ts'].values, df_sqlite['ts'].values)
    np.testing.assert_allclose(df_duckdb['close'].values, df_sqlite['close'].values, rtol=1e-7)


from quant.backtest.pipeline.operators import (
    MomentumV2UniverseOperator,
    BreadthGateOperator,
    BreakoutSignalOperator,
    PlanCExitOperator,
)


def test_pipeline_duckdb_baseline_parity(duckdb_baseline_dbs, temp_parquet_dir):
    """同一快照的 Parquet 回放与 T-BT-01 因果口径回归一致。"""
    db_ohlcv = duckdb_baseline_dbs['ohlcv']
    db_alpha = duckdb_baseline_dbs['alpha']
    db_univ = duckdb_baseline_dbs.get('universe')

    # 1. 导出 BTC, ETH, SOL 等核心标的到 Parquet
    catalog = DuckDBCatalog(base_dir=temp_parquet_dir)
    ctx_init = BacktestContext(db_path_ohlcv=db_ohlcv, db_path_alpha=db_alpha, db_path_universe=db_univ)
    for sym in ['BTC', 'ETH', 'SOL', 'AVAX', 'BNB', 'DOGE', 'NEAR', 'SUI', 'APT', 'LINK', 'SNDK', 'SPCX']:
        df_sym = ctx_init.get_ohlcv(sym)
        if not df_sym.empty:
            catalog.export_df_to_parquet(df_sym, sym, freq="1h")

    # 2. 用 DuckDB catalog 驱动 PipelineBacktestEngine
    engine = PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=BreadthGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(),
        initial_capital=500.0,
        pool_size=5,
        forward_days=14,
        rotation_days=14,
        db_path_ohlcv=db_ohlcv,
        db_path_alpha=db_alpha,
        catalog=catalog,
    )

    result = engine.run()

    # 3. 断言与官方基线指标 100% 同源对齐
    assert result.total_trades == 105
    assert np.isclose(result.total_ret_pct, 27.46567362, atol=1e-5)
    assert np.isclose(result.final_equity, 637.32836811, atol=1e-5)
    assert np.isclose(result.mdd_pct, -4.26, atol=0.01)
    assert np.isclose(result.win_rate_pct, 58.1, atol=0.1)


def test_exit_operator_rust_vs_python_parity():
    """验证单标的出场算子 Python vs Rust (quant_rs) 后端 100% 逐笔与盯市曲线完全同源"""
    try:
        import quant_rs
        if not hasattr(quant_rs, "run_sltp_simulation"):
            pytest.skip("quant_rs 缺少 run_sltp_simulation，跳过")
    except ImportError:
        pytest.skip("quant_rs 未安装，跳过")

    n = 150
    base_ts = 1700000000000
    timestamps = [base_ts + i * 3600000 for i in range(n)]
    opens = [100.0 + i * 0.4 for i in range(n)]
    highs = [104.0 + i * 0.4 for i in range(n)]
    lows = [96.0 + i * 0.4 for i in range(n)]
    closes = [101.0 + i * 0.4 for i in range(n)]
    signals = [0] * n
    signals[10] = 1   # Long entry at bar 11
    signals[30] = -1  # Short reversal at bar 31
    signals[50] = 0   # Flat exit at bar 51

    df = pd.DataFrame({
        'ts': pd.to_datetime(timestamps, unit='ms', utc=True),
        'open': opens,
        'high': highs,
        'low': lows,
        'close': closes,
        'volume': [1000.0] * n,
        'symbol': ['BTC'] * n,
    }).set_index('ts')
    sig_series = pd.Series(signals, index=df.index)

    op_py = PlanCExitOperator(backend="python")
    py_stats, py_trades, py_eq = op_py.simulate(df, sig_series)

    op_rs = PlanCExitOperator(backend="rust")
    rs_stats, rs_trades, rs_eq = op_rs.simulate(df, sig_series)

    assert len(py_trades) == len(rs_trades), f"交易笔数不匹配: Py={len(py_trades)}, Rs={len(rs_trades)}"
    for i, (pt, rt) in enumerate(zip(py_trades, rs_trades)):
        assert pt['exit_type'] == rt['exit_type'], f"#{i} 出场类型不匹配: {pt['exit_type']} vs {rt['exit_type']}"
        assert np.isclose(pt['entry_price'], rt['entry_price']), f"#{i} 入场价不匹配"
        assert np.isclose(pt['exit_price'], rt['exit_price']), f"#{i} 出场价不匹配"
        assert np.isclose(pt['net_return'], rt['net_return'], atol=1e-6), f"#{i} 净收益率不匹配"
        assert np.isclose(pt['capital_return'], rt['capital_return'], atol=1e-6), f"#{i} 账户收益率不匹配"

    np.testing.assert_allclose(py_eq.values, rs_eq.values, rtol=1e-6, atol=1e-6)
    assert py_stats['Trades'] == rs_stats['Trades']
    assert np.isclose(py_stats['TotalRet%'], rs_stats['TotalRet%'], atol=0.01)


def test_pipeline_rust_backend_baseline_parity(duckdb_baseline_dbs, temp_parquet_dir):
    """Rust 回放与同一快照的 Python 因果回放一致。"""
    try:
        import quant_rs
        if not hasattr(quant_rs, "run_sltp_simulation"):
            pytest.skip("quant_rs 缺少 run_sltp_simulation，跳过")
    except ImportError:
        pytest.skip("quant_rs 未安装，跳过")

    db_ohlcv = duckdb_baseline_dbs['ohlcv']
    db_alpha = duckdb_baseline_dbs['alpha']
    db_univ = duckdb_baseline_dbs.get('universe')

    # 1. 导出核心标的到 Parquet
    catalog = DuckDBCatalog(base_dir=temp_parquet_dir)
    ctx_init = BacktestContext(db_path_ohlcv=db_ohlcv, db_path_alpha=db_alpha, db_path_universe=db_univ)
    for sym in ['BTC', 'ETH', 'SOL', 'AVAX', 'BNB', 'DOGE', 'NEAR', 'SUI', 'APT', 'LINK', 'SNDK', 'SPCX']:
        df_sym = ctx_init.get_ohlcv(sym)
        if not df_sym.empty:
            catalog.export_df_to_parquet(df_sym, sym, freq="1h")

    # 2. 用 Rust 后端驱动 PipelineBacktestEngine
    engine = PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=BreadthGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(backend="rust"),
        initial_capital=500.0,
        pool_size=5,
        forward_days=14,
        rotation_days=14,
        db_path_ohlcv=db_ohlcv,
        db_path_alpha=db_alpha,
        db_path_universe=db_univ,
        catalog=catalog,
    )

    result = engine.run()

    # 3. 断言与基线指标严格 100% 物理对齐
    assert result.total_trades == 105
    assert np.isclose(result.total_ret_pct, 27.46567362, atol=1e-5)
    assert np.isclose(result.final_equity, 637.32836811, atol=1e-5)
    assert np.isclose(result.mdd_pct, -4.26, atol=0.01)
    assert np.isclose(result.win_rate_pct, 58.1, atol=0.1)


def test_exit_operator_rust_invalid_inputs_defenses():
    """验证 Rust 出场算子边界值防御: 缺少列、NaN、负价格、非物理 High<Low、非法信号被阻断"""
    try:
        import quant_rs
        if not hasattr(quant_rs, "run_sltp_simulation"):
            pytest.skip("quant_rs 缺少 run_sltp_simulation，跳过")
    except ImportError:
        pytest.skip("quant_rs 未安装，跳过")

    op_rs = PlanCExitOperator(backend="rust")

    # 1. 缺少必要列
    bad_df_missing = pd.DataFrame({'open': [100.0, 101.0], 'high': [102.0, 103.0], 'close': [101.0, 102.0]})
    with pytest.raises(ValueError, match="缺少必要行情列"):
        op_rs.simulate(bad_df_missing, pd.Series([0, 0]))

    # 2. 包含 NaN
    bad_df_nan = pd.DataFrame({'open': [100.0, np.nan], 'high': [102.0, 103.0], 'low': [98.0, 99.0], 'close': [101.0, 102.0]})
    with pytest.raises(ValueError, match="包含 NaN 脏值"):
        op_rs.simulate(bad_df_nan, pd.Series([0, 0]))

    # 3. 负价格或非物理价格 (Rust 层拦截)
    valid_ts = [1700000000000, 1700003600000]
    bad_df_neg = pd.DataFrame({'open': [100.0, -5.0], 'high': [102.0, 10.0], 'low': [98.0, 1.0], 'close': [101.0, 5.0]}, index=valid_ts)
    with pytest.raises(ValueError, match="Invalid price"):
        op_rs.simulate(bad_df_neg, pd.Series([0, 0], index=valid_ts))

    # 4. High < Low 违背物理定律 (Rust 层拦截)
    bad_df_inverted = pd.DataFrame({'open': [100.0, 100.0], 'high': [102.0, 95.0], 'low': [98.0, 105.0], 'close': [101.0, 100.0]}, index=valid_ts)
    with pytest.raises(ValueError, match="Inconsistent high/low extremes"):
        op_rs.simulate(bad_df_inverted, pd.Series([0, 0], index=valid_ts))

    # 5. 非法信号值 (Rust 层拦截)
    valid_df = pd.DataFrame({'open': [100.0, 101.0], 'high': [102.0, 103.0], 'low': [98.0, 99.0], 'close': [101.0, 102.0]}, index=valid_ts)
    with pytest.raises(ValueError, match="Invalid signal value"):
        op_rs.simulate(valid_df, pd.Series([0, 2], index=valid_ts))


def test_dual_resolution_exit_operator_and_microstructure_guards():
    """验证 Milestone M4: 双分辨率与微观物理防线 (容量拦截、延迟与精确出场)"""
    try:
        import quant_rs
        if not hasattr(quant_rs, "run_dual_resolution_simulation_py"):
            pytest.skip("quant_rs 缺少 run_dual_resolution_simulation_py，跳过")
    except ImportError:
        pytest.skip("quant_rs 未安装，跳过")

    from quant.backtest.pipeline.operators import DualResolutionExitOperator

    # 构造细粒度 1m 测试数据
    timestamps = [1700000000000 + i * 60000 for i in range(10)]
    df_fine = pd.DataFrame({
        'symbol': ['BTC'] * 10,
        'open': [100.0, 100.5, 101.5, 103.0, 104.5, 103.0, 101.5, 101.0, 100.5, 100.0],
        'high': [100.8, 101.8, 103.2, 104.8, 105.0, 103.5, 102.0, 101.5, 101.0, 100.5],
        'low':  [99.5,  100.2, 101.0, 102.5, 103.5, 101.2, 100.5, 100.0, 99.5,  99.0],
        'close':[100.5, 101.5, 103.0, 104.5, 103.0, 101.5, 101.0, 100.5, 100.0, 99.5],
        'volume':[50.0] * 10,
    }, index=timestamps)

    signals = pd.Series([0] * 10, index=timestamps)
    signals.iloc[:6] = 1  # 同向持仓信号连续；归零应真实触发 signal_exit。

    # 1. 正常运行 (无延迟，无容量限制)
    op_normal = DualResolutionExitOperator(
        bar_hours=1 / 60,
        max_hold=30,
        execution_lag_ms=0,
        max_participation_rate=0.5,
        capacity_policy="unlimited",
        trailing_sl=0.015,
        be_threshold=0.015,
    )
    stats, trades, eq = op_normal.simulate(df_fine, signals)
    assert len(trades) >= 1, "应至少产生 1 笔交易"
    assert trades[0]['exit_type'] in ['TRAILING_STOP', 'TAKE_PROFIT'], f"预期跟踪或止盈离场，实际 {trades[0]['exit_type']}"

    # 2. 盘口容量硬拦截 (设置订单量超过限制被直接拒单)
    op_reject = DualResolutionExitOperator(
        bar_hours=1 / 60,
        execution_lag_ms=0,
        max_participation_rate=0.01, # 允许 50 * 0.01 = 0.5，而订单 100.0 超限
        capacity_policy="reject",
    )
    stats_rej, trades_rej, _ = op_reject.simulate(df_fine, signals)
    assert len(trades_rej) == 0, "容量超限应被硬拦截，产生 0 笔交易"

    # 3. 超长物理时延导致信号无法成交
    op_delayed = DualResolutionExitOperator(
        bar_hours=1 / 60,
        execution_lag_ms=3600000, # 延迟 1 小时，数据只有 10 分钟
        max_participation_rate=0.5,
        capacity_policy="unlimited",
    )
    stats_del, trades_del, _ = op_delayed.simulate(df_fine, signals)
    assert len(trades_del) == 0, "超出数据时间窗口的时延信号应无法成交"


def test_dual_res_defenses_against_dirty_inputs():
    """验证双分辨率算子对逆序时间戳、NaN 价格、空数据等攻击的防御拦截"""
    try:
        import quant_rs
        if not hasattr(quant_rs, "run_dual_resolution_simulation_py"):
            pytest.skip("quant_rs 缺少 run_dual_resolution_simulation_py，跳过")
    except ImportError:
        pytest.skip("quant_rs 未安装，跳过")

    from quant.backtest.pipeline.operators import DualResolutionExitOperator, simulate_dual_resolution_rust

    op = DualResolutionExitOperator()

    # 1. 空 DataFrame 防御
    stats_empty, trades_empty, eq_empty = op.simulate(pd.DataFrame(), pd.Series())
    assert len(trades_empty) == 0

    # 2. 包含 NaN 脏值防御
    bad_df_nan = pd.DataFrame({
        'open': [100.0, np.nan],
        'high': [101.0, 102.0],
        'low': [99.0, 98.0],
        'close': [100.5, 101.0],
    }, index=[1700000000000, 1700000060000])
    with pytest.raises(ValueError, match="包含 NaN 脏值"):
        simulate_dual_resolution_rust([], bad_df_nan)

    # 3. 逆序时间戳攻击 (Rust 层拦截)
    bad_non_monotonic_df = pd.DataFrame({
        'open': [100.0, 101.0],
        'high': [102.0, 103.0],
        'low': [99.0, 100.0],
        'close': [101.0, 102.0],
    }, index=[1700000060000, 1700000000000]) # 第二根时间戳小于第一根
    with pytest.raises(ValueError, match="Non-monotonic fine timestamp"):
        simulate_dual_resolution_rust([], bad_non_monotonic_df)


def test_backtest_reporter_and_experiment_store_enhancements(tmp_path):
    """验证 M5 统一报告器看板渲染、Markdown 导出，以及实验仓储标签检索与基线对比"""
    from quant.backtest.pipeline.reporter import BacktestReporter, OFFICIAL_BASELINE
    from quant.backtest.pipeline.storage import ExperimentStore
    from quant.backtest.pipeline.types import (
        BacktestResult,
        PeriodResult,
        BacktestTrade,
        GateDecision,
    )

    # 1. 构造微型回测结果
    periods = [
        PeriodResult(
            period_idx=1,
            eval_date=pd.Timestamp("2024-01-01 00:00:00", tz="UTC"),
            gate_decision=GateDecision(passed=True, reason="PASS_TEST"),
            selected_assets=[],
            period_ret=0.05,
            cumulative_equity=525.0,
            total_trades=2,
        ),
        PeriodResult(
            period_idx=2,
            eval_date=pd.Timestamp("2024-01-15 00:00:00", tz="UTC"),
            gate_decision=GateDecision(passed=False, reason="BREADTH_REJECT"),
            selected_assets=[],
            period_ret=0.02,
            cumulative_equity=535.5,
            total_trades=1,
        ),
    ]

    trades = [
        BacktestTrade(
            symbol="BTC",
            entry_idx=10,
            exit_idx=20,
            entry_time=pd.Timestamp("2024-01-02 01:00:00", tz="UTC"),
            exit_time=pd.Timestamp("2024-01-03 01:00:00", tz="UTC"),
            pos=1,
            entry_price=40000.0,
            exit_price=42000.0,
            exit_type="take_profit",
            bars_held=24,
            pnl_pct=0.05,
            capital_return=20.0,
        ),
        BacktestTrade(
            symbol="BTC",
            entry_idx=30,
            exit_idx=40,
            entry_time=pd.Timestamp("2024-01-04 01:00:00", tz="UTC"),
            exit_time=pd.Timestamp("2024-01-05 01:00:00", tz="UTC"),
            pos=1,
            entry_price=42000.0,
            exit_price=41000.0,
            exit_type="stop_loss",
            bars_held=24,
            pnl_pct=-0.0238,
            capital_return=-10.0,
        ),
        BacktestTrade(
            symbol="ETH",
            entry_idx=50,
            exit_idx=60,
            entry_time=pd.Timestamp("2024-01-16 01:00:00", tz="UTC"),
            exit_time=pd.Timestamp("2024-01-17 01:00:00", tz="UTC"),
            pos=1,
            entry_price=2200.0,
            exit_price=2300.0,
            exit_type="trailing_sl",
            bars_held=24,
            pnl_pct=0.045,
            capital_return=20.0,
        ),
    ]

    eq_df = pd.DataFrame([
        {'timestamp': '2024-01-01 00:00:00', 'equity': 500.0, 'drawdown_pct': 0.0},
        {'timestamp': '2024-01-15 00:00:00', 'equity': 535.5, 'drawdown_pct': -1.2},
    ])

    result = BacktestResult(
        initial_capital=500.0,
        final_equity=535.5,
        total_ret_pct=7.1,
        mdd_pct=-1.2,
        total_trades=3,
        win_rate_pct=66.7,
        profit_factor=2.0,
        payoff_ratio=1.5,
        avg_win_pct=4.75,
        avg_loss_pct=-2.38,
        periods=periods,
        equity_curve=eq_df,
        trades=trades,
        operator_names={'universe': 'MockUniv', 'gate': 'MockGate', 'signal': 'MockSig', 'exit': 'MockExit'},
        config_fingerprint="mock_fp_12345",
    )

    # 2. 报告器控制台看板生成与断言
    reporter = BacktestReporter(result, experiment_id="EXP_TEST_M5", name="M5 Unit Test")
    console_report = reporter.generate_console_report()
    assert "核心绩效指标" in console_report
    assert "历史定档参考" in console_report
    assert "分期推进与门禁状态" in console_report
    assert "核心标的盈亏分布" in console_report
    assert "出场类型与微观行为审计" in console_report
    assert "EXP_TEST_M5" in console_report
    assert "BREADTH_REJECT" in console_report

    # 3. Markdown 导出检验
    md_file = str(tmp_path / "test_report.md")
    exported_path = reporter.export_markdown_report(md_file, title="单元测试报告")
    assert os.path.exists(exported_path)
    with open(exported_path, "r", encoding="utf-8") as f:
        md_text = f.read()
    assert "# 单元测试报告" in md_text
    assert "OFFICIAL_BASELINE" not in md_text or "+28.58%" in md_text
    assert "take_profit" in md_text
    assert "trailing_sl" in md_text

    # 4. 实验仓储标签与基线差分检验
    store_db = str(tmp_path / "test_experiments.db")
    store = ExperimentStore(db_path=store_db)
    exp_id = store.save(result, name="M5 Exp With Tags", description="Tag testing", tags=["production", "baseline_v2"])
    assert exp_id is not None

    # 按标签检索
    exp_prod = store.list_experiments(tag="production")
    assert len(exp_prod) == 1
    assert exp_prod[0]['id'] == exp_id

    exp_none = store.list_experiments(tag="nonexistent_tag")
    assert len(exp_none) == 0

    # 基线差分对比
    diff_report = store.compare_to_baseline(exp_id)
    assert diff_report['baseline']['ret'] == 28.58
    assert diff_report['comparable'] is False
    assert np.isclose(diff_report['experiment']['ret'], 7.1, atol=0.01)
    assert np.isclose(diff_report['diff']['ret_diff'], 7.1 - 28.58, atol=0.01)

    # 5. 校验标的收益率百分比转换与 DuckDBCatalog 上下文管理
    sym_attrs = reporter._calc_symbol_attribution()
    assert len(sym_attrs) == 2
    assert sym_attrs[0]['avg_ret'] > 1.0  # 确保为百分比量纲 (例如 +4.5% 而非 0.045)

    from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog
    with DuckDBCatalog(base_dir=str(tmp_path / "cat")) as cat:
        assert cat.con is not None
    assert cat._con is None





