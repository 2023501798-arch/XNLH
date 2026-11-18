"""
离线回测数据源边界与环境隔离回归测试 (T-OPS-32 返工校准)
======================================================
严格落实用户批准的四项实施范围与 codex 审阅意见：
  1. data_dir > XNLH_DATA_DIR > 未配置时自动发现；
     前两种指定目录缺所需库时明确抛出 FileNotFoundError，严禁跨目录读取旧库；
  2. universe.db 遵守同样边界，缺库时不回退外部全局 _DB_PATH，消费时明确报错，
     保留显式 db_path_universe 文件覆盖；
  3. 纯 catalog 模式与真实 PipelineBacktestEngine.run() 完整指纹链整合，零报错跑通；
     缺少必需输入时抛出带具体角色和路径的明确错误，严禁抛 NoneType TypeError；
  4. 显式 SQLite 保护、显式 catalog 注入及未配置时的兼容逻辑全覆盖。
"""
import os
import sqlite3
from unittest.mock import patch
import pandas as pd
import numpy as np
import pytest

from quant.backtest.pipeline.base import BacktestContext, resolve_valid_db_path
from quant.backtest.adapter.duckdb_catalog import DuckDBCatalog
from quant.backtest.pipeline.operators import (
    MomentumV2UniverseOperator,
    StaticUniverseOperator,
    BreadthGateOperator,
    PassThroughGateOperator,
    BreakoutSignalOperator,
    PlanCExitOperator,
)
from quant.backtest.pipeline.types import UniverseAsset
from quant.backtest.pipeline.engine import PipelineBacktestEngine


def _make_sample_sqlite(db_path: str, symbol: str, close_price: float, n_bars: int = 50):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "CREATE TABLE ohlcv_1h (symbol TEXT, ts TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)"
        )
        base_time = pd.Timestamp("2026-01-01 00:00:00", tz="UTC")
        rows = []
        for i in range(n_bars):
            ts_str = (base_time + pd.Timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S")
            rows.append((symbol, ts_str, close_price, close_price + 1.0, close_price - 1.0, close_price, 100.0))
        conn.executemany("INSERT INTO ohlcv_1h VALUES (?, ?, ?, ?, ?, ?, ?)", rows)


def _make_sample_parquet(catalog: DuckDBCatalog, symbol: str, close_price: float, n_bars: int = 50):
    base_ts = 1767225600000
    df = pd.DataFrame({
        'ts': np.arange(base_ts, base_ts + n_bars * 3600000, 3600000, dtype=np.int64),
        'open': np.full(n_bars, close_price),
        'high': np.full(n_bars, close_price + 1.0),
        'low': np.full(n_bars, close_price - 1.0),
        'close': np.full(n_bars, close_price),
        'volume': np.full(n_bars, 100.0),
    })
    return catalog.export_df_to_parquet(df, symbol, freq="1h")


@pytest.fixture
def isolated_discovery_env(tmp_path, monkeypatch):
    """隔离自动发现环境，保证测试在无可用外部 SQLite 数据源的环境中运行。"""
    empty_root = tmp_path / "empty_env"
    empty_data = empty_root / "data"
    empty_data.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv("XNLH_DATA_DIR", raising=False)
    monkeypatch.setattr("quant.backtest.pipeline.base.PROJECT_ROOT", empty_root)
    monkeypatch.setattr("quant.backtest.pipeline.base.QUANT_DIR", empty_root / "quant")
    monkeypatch.setattr("quant.backtest.pipeline.base.get_db_path", lambda name: str(empty_data / name))
    try:
        import config.paths as cfg_paths
        monkeypatch.setattr(cfg_paths, "PROJECT_ROOT", empty_root)
        monkeypatch.setattr(cfg_paths, "DATA_DIR", empty_data)
    except Exception:
        pass
    try:
        import quant.config.paths as q_cfg_paths
        monkeypatch.setattr(q_cfg_paths, "PROJECT_ROOT", empty_root)
        monkeypatch.setattr(q_cfg_paths, "DATA_DIR", empty_data)
    except Exception:
        pass
    return empty_root


def test_r1_explicit_data_dir_missing_never_falls_back(tmp_path):
    """R1: 显式 data_dir 缺库，即使外部存在旧库，也必须明确抛出 FileNotFoundError，绝不跨目录取旧库。"""
    from quant.backtest.pipeline import base

    selected_empty = tmp_path / "selected_empty"
    selected_empty.mkdir()

    foreign_root = tmp_path / "foreign_root"
    old_db = foreign_root / "data" / "hyperliquid_1h.db"
    _make_sample_sqlite(str(old_db), "CRWV", 999.0)

    with patch.object(base, 'PROJECT_ROOT', str(foreign_root)), \
         patch.object(base, 'QUANT_DIR', str(foreign_root / 'quant')), \
         patch.object(base, 'get_db_path', side_effect=lambda name: str(selected_empty / name)):
        with pytest.raises(FileNotFoundError, match="指定数据目录缺少所需数据库"):
            resolve_valid_db_path("hyperliquid_1h.db", data_dir=str(selected_empty))


def test_r1_env_xnlh_data_dir_missing_never_falls_back(tmp_path, monkeypatch):
    """R1: 环境变量 XNLH_DATA_DIR 指定目录缺库，外部存在旧库，绝不跨目录取旧库。"""
    from quant.backtest.pipeline import base

    selected_empty = tmp_path / "selected_empty"
    selected_empty.mkdir()
    monkeypatch.setenv("XNLH_DATA_DIR", str(selected_empty))

    foreign_root = tmp_path / "foreign_root"
    old_db = foreign_root / "data" / "hyperliquid_1h.db"
    _make_sample_sqlite(str(old_db), "CRWV", 999.0)

    with patch.object(base, 'PROJECT_ROOT', str(foreign_root)), \
         patch.object(base, 'QUANT_DIR', str(foreign_root / 'quant')), \
         patch.object(base, 'get_db_path', side_effect=lambda name: str(selected_empty / name)):
        with pytest.raises(FileNotFoundError, match="指定数据目录缺少所需数据库"):
            resolve_valid_db_path("hyperliquid_1h.db")


def test_r1_data_dir_overrides_xnlh_data_dir(tmp_path, monkeypatch):
    """R1: 同时指定 data_dir 入参与 XNLH_DATA_DIR 环境变量时，入参 data_dir 具有更高优先级。"""
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    _make_sample_sqlite(str(dir_a / "hyperliquid_1h.db"), "CRWV", 111.0)
    _make_sample_sqlite(str(dir_b / "hyperliquid_1h.db"), "CRWV", 222.0)

    monkeypatch.setenv("XNLH_DATA_DIR", str(dir_b))
    resolved = resolve_valid_db_path("hyperliquid_1h.db", data_dir=str(dir_a))
    assert resolved == str(dir_a / "hyperliquid_1h.db")


def test_r2_explicit_data_dir_missing_universe_never_falls_back_to_global(tmp_path):
    """R2: 显式 data_dir 缺少 universe.db 时，严格锚定在指定目录，绝不静默回退到外部全局 _DB_PATH。"""
    explicit = tmp_path / "explicit"
    explicit.mkdir()
    _make_sample_sqlite(str(explicit / "hyperliquid_1h.db"), "CRWV", 100.0)
    _make_sample_sqlite(str(explicit / "alpha_os.db"), "CRWV", 100.0)

    foreign_univ = tmp_path / "external" / "universe.db"
    _make_sample_sqlite(str(foreign_univ), "CRWV", 888.0)

    from quant.universe import config
    with patch.object(config, '_DB_PATH', str(foreign_univ)):
        ctx = BacktestContext(data_dir=str(explicit))
        # 必须严格锚定在 explicit/universe.db，绝不回退至 foreign_univ
        assert ctx.db_path_universe == str(explicit / "universe.db")
        assert ctx.db_path_universe != str(foreign_univ)

        # 在消费评估数据时明确抛出 FileNotFoundError，包含目标路径
        engine = PipelineBacktestEngine(
            universe=StaticUniverseOperator(["CRWV"]),
            gate=PassThroughGateOperator(),
            signal=BreakoutSignalOperator(),
            exit=PlanCExitOperator(),
            pool_size=1,
            context=ctx,
        )
        with pytest.raises(FileNotFoundError, match="回测评估数据源不存在"):
            engine.run()


def test_r2_explicit_db_path_universe_override_preserved(tmp_path):
    """R2: 显式传入 db_path_universe 文件时，保持最高优先级覆盖。"""
    explicit = tmp_path / "explicit"
    explicit.mkdir()
    _make_sample_sqlite(str(explicit / "hyperliquid_1h.db"), "CRWV", 100.0)
    _make_sample_sqlite(str(explicit / "alpha_os.db"), "CRWV", 100.0)

    custom_univ = tmp_path / "custom" / "universe.db"
    _make_sample_sqlite(str(custom_univ), "CRWV", 555.0)

    ctx = BacktestContext(data_dir=str(explicit), db_path_universe=str(custom_univ))
    assert ctx.db_path_universe == str(custom_univ)


def test_r3_catalog_only_engine_run_completes_with_manifest(tmp_path, isolated_discovery_env):
    """R3: 纯 catalog 注入模式下，真实 PipelineBacktestEngine.run() 零报错跑通并生成完整 manifest，绝无 TypeError。"""
    cat_dir = str(tmp_path / "parquet")
    cat = DuckDBCatalog(base_dir=cat_dir)

    n = 200
    base_ts = 1767225600000
    df = pd.DataFrame({
        'ts': np.arange(base_ts, base_ts + n * 3600000, 3600000, dtype=np.int64),
        'open': np.linspace(100.0, 150.0, n),
        'high': np.linspace(102.0, 152.0, n),
        'low': np.linspace(98.0, 148.0, n),
        'close': np.linspace(101.0, 151.0, n),
        'volume': np.full(n, 100.0),
    })
    cat.export_df_to_parquet(df, "CRWV", freq="1h")

    # 纯 catalog 上下文，SQLite 为 None，提供内存 eval_df
    ctx = BacktestContext(catalog=cat)
    assert ctx.db_path_ohlcv is None
    ctx.eval_df = pd.DataFrame({
        'symbol': ['CRWV'],
        'eval_date': [pd.Timestamp('2026-01-05', tz='UTC')],
    })

    engine = PipelineBacktestEngine(
        universe=StaticUniverseOperator(["CRWV"]),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(backend="python"),
        initial_capital=500.0,
        pool_size=1,
        forward_days=7,
        rotation_days=7,
        warmup_bars=50,
        context=ctx,
    )

    # 真实运行 engine.run()，验证指纹与 manifest 链不抛 TypeError
    res = engine.run()
    assert res is not None
    assert 'catalog' in res.data_manifest['sources']
    assert res.data_manifest['sources']['catalog']['type'] == 'duckdb_catalog'
    assert 'fingerprint' in res.data_manifest
    cat.close()


def test_r3_missing_required_inputs_raises_with_context(isolated_discovery_env):
    """R3: 缺失必需输入时以携带具体角色与路径的明确错误失败，绝非空泛的 TypeError。"""
    with pytest.raises(FileNotFoundError, match="hyperliquid_1h.db"):
        BacktestContext()

    # 当 context 中无可用行情源时，engine.run 亦明确抛出 FileNotFoundError
    ctx = BacktestContext.__new__(BacktestContext)
    ctx.data_dir = None
    ctx.db_path_ohlcv = None
    ctx.db_path_alpha = None
    ctx.db_path_universe = None
    ctx.catalog = None
    ctx.eval_df = pd.DataFrame({'symbol': ['BTC'], 'eval_date': [pd.Timestamp('2026-01-01', tz='UTC')]})
    ctx.extra = {}
    engine = PipelineBacktestEngine(
        universe=StaticUniverseOperator(["BTC"]),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(),
        context=ctx,
    )
    with pytest.raises(FileNotFoundError, match="未配置行情数据源"):
        engine.run()


def test_scenario_2_specified_dir_sqlite_isolated_from_root_parquet(tmp_path):
    """场景 2: 指定目录 SQL 与外部根 Parquet 冲突时，严格隔离使用指定目录输入。"""
    priv_dir = str(tmp_path / "priv_data")
    priv_db = os.path.join(priv_dir, "hyperliquid_1h.db")
    _make_sample_sqlite(priv_db, "CRWV", 111.0)
    _make_sample_sqlite(os.path.join(priv_dir, "alpha_os.db"), "CRWV", 111.0)

    # 构造外部冲突 Parquet (close=999.0)
    foreign_cat = DuckDBCatalog(base_dir=str(tmp_path / "foreign_parquet" / "parquet" / "ohlcv"))
    _make_sample_parquet(foreign_cat, "CRWV", 999.0)
    foreign_cat.close()

    ctx = BacktestContext(data_dir=priv_dir)
    df = ctx.get_ohlcv("CRWV")
    assert not df.empty
    assert np.isclose(float(df["close"].iloc[0]), 111.0)
    source = ctx.extra.get("ohlcv_sources", {}).get("CRWV_1h")
    assert source == priv_db


def test_scenario_3_specified_dir_own_parquet_used_by_default(tmp_path):
    """场景 3: 指定目录内的 Parquet/ohlcv 列存底座能够被默认创建的 catalog 正确发现并使用。"""
    priv_dir = str(tmp_path / "priv_data")
    priv_db = os.path.join(priv_dir, "hyperliquid_1h.db")
    _make_sample_sqlite(priv_db, "CRWV", 111.0)
    _make_sample_sqlite(os.path.join(priv_dir, "alpha_os.db"), "CRWV", 111.0)

    priv_cat = DuckDBCatalog(base_dir=os.path.join(priv_dir, "parquet", "ohlcv"))
    _make_sample_parquet(priv_cat, "CRWV", 888.0)
    priv_cat.close()

    ctx = BacktestContext(data_dir=priv_dir)
    df = ctx.get_ohlcv("CRWV")
    assert not df.empty
    assert np.isclose(float(df["close"].iloc[0]), 888.0)
    source = ctx.extra.get("ohlcv_sources", {}).get("CRWV_1h")
    assert priv_dir in str(source)


def test_scenario_4_explicit_sqlite_disables_default_parquet_override(tmp_path):
    """场景 4: 显式提供 SQLite 且未提供 catalog 时，严禁被默认 Parquet 覆盖 (catalog 设为 None)。"""
    custom_db = str(tmp_path / "custom_ohlcv.db")
    _make_sample_sqlite(custom_db, "CRWV", 333.0)

    ctx = BacktestContext(db_path_ohlcv=custom_db)
    assert ctx.catalog is None
    df = ctx.get_ohlcv("CRWV")
    assert not df.empty
    assert np.isclose(float(df["close"].iloc[0]), 333.0)
    source = ctx.extra.get("ohlcv_sources", {}).get("CRWV_1h")
    assert source == custom_db


def test_scenario_5_explicit_catalog_injection_preserved(tmp_path):
    """场景 5: 调用方显式注入的 DuckDBCatalog 具有最高优先级，不得被内部默认逻辑覆盖。"""
    cat_dir = str(tmp_path / "injected_parquet")
    cat = DuckDBCatalog(base_dir=cat_dir)
    _make_sample_parquet(cat, "CRWV", 777.0)

    ctx = BacktestContext(catalog=cat)
    assert ctx.catalog is cat
    df = ctx.get_ohlcv("CRWV")
    assert not df.empty
    assert np.isclose(float(df["close"].iloc[0]), 777.0)
    source = ctx.extra.get("ohlcv_sources", {}).get("CRWV_1h")
    assert "injected_parquet" in str(source)
    cat.close()


def test_scenario_6_unconfigured_backward_compatibility(monkeypatch):
    """场景 6: 未指定数据目录且未设置环境变量时，保持向后兼容的自动发现行为。"""
    monkeypatch.delenv("XNLH_DATA_DIR", raising=False)
    cat = DuckDBCatalog()
    assert os.path.join("parquet", "ohlcv") in os.path.normpath(cat.base_dir)
    cat.close()


def test_scenario_7_invalid_db_handling_at_read_stage(tmp_path):
    """场景 7: 缺失、空库、损坏库、缺表在相应读取阶段明确失败，不创建新库、不静默换源。"""
    # A. 显式文件缺失
    absent = str(tmp_path / "absent.db")
    with pytest.raises(FileNotFoundError, match="显式回测数据源不存在"):
        resolve_valid_db_path("hyperliquid_1h.db", given_path=absent)

    # B. 空库 (0 字节)
    empty_db = str(tmp_path / "empty.db")
    open(empty_db, "wb").close()
    ctx_empty = BacktestContext(db_path_ohlcv=empty_db)
    with pytest.raises((ValueError, sqlite3.Error)):
        ctx_empty.get_ohlcv("CRWV")
    assert os.path.getsize(empty_db) == 0, "空库被意外修改"

    # C. 损坏库
    corrupt_db = str(tmp_path / "corrupt.db")
    with open(corrupt_db, "wb") as f:
        f.write(b"INVALID_SQLITE_GARBAGE_HEADER")
    ctx_corrupt = BacktestContext(db_path_ohlcv=corrupt_db)
    with pytest.raises((ValueError, sqlite3.Error)):
        ctx_corrupt.get_ohlcv("CRWV")

    # D. 缺表 (有效库但缺少 ohlcv_1h 表)
    no_table_db = str(tmp_path / "no_table.db")
    with sqlite3.connect(no_table_db) as conn:
        conn.execute("CREATE TABLE non_ohlcv (id INT)")
    ctx_no_table = BacktestContext(db_path_ohlcv=no_table_db)
    with pytest.raises((ValueError, sqlite3.Error)):
        ctx_no_table.get_ohlcv("CRWV")


def test_scenario_8_engine_manifest_records_actual_hit_path(tmp_path):
    """场景 8: 回测引擎 manifest 记录真正命中的物理数据源路径，验证执行级证据链闭环。"""
    priv_dir = str(tmp_path / "priv_engine_data")
    priv_ohlcv = os.path.join(priv_dir, "hyperliquid_1h.db")
    priv_alpha = os.path.join(priv_dir, "alpha_os.db")
    priv_univ = os.path.join(priv_dir, "universe.db")

    _make_sample_sqlite(priv_ohlcv, "CRWV", 100.0, n_bars=400)
    _make_sample_sqlite(priv_alpha, "CRWV", 100.0, n_bars=400)
    with sqlite3.connect(priv_univ) as conn:
        conn.execute(
            "CREATE TABLE asset_scores (symbol TEXT, eval_date TEXT, expectancy_30d REAL, lifecycle TEXT, quality_score REAL)"
        )
        conn.execute("INSERT INTO asset_scores VALUES ('CRWV', '2026-01-05 00:00:00', 0.5, 'active', 80.0)")

    engine = PipelineBacktestEngine(
        universe=StaticUniverseOperator(["CRWV"]),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(backend="python"),
        initial_capital=500.0,
        pool_size=1,
        forward_days=7,
        rotation_days=7,
        warmup_bars=50,
        db_path_ohlcv=priv_ohlcv,
        db_path_alpha=priv_alpha,
        db_path_universe=priv_univ,
    )
    res = engine.run()
    manifest_sources = res.data_manifest.get('ohlcv', {})
    assert 'CRWV' in manifest_sources
    hit_source = manifest_sources['CRWV'].get('source')
    assert hit_source == priv_ohlcv


def test_r1_momentum_missing_alpha_never_reads_external_alpha(tmp_path, monkeypatch):
    """R1: 显式 data_dir 缺 alpha 时，Momentum 等实际消费入口必须明确报告该目录缺库，绝不连接外部目录或回退。"""
    selected = tmp_path / "selected_A"
    global_dir = tmp_path / "global_B"
    selected.mkdir()
    global_dir.mkdir()

    # A 目录有行情与评估库，但缺少 alpha_os.db
    _make_sample_sqlite(str(selected / "hyperliquid_1h.db"), "AAA", 100.0, n_bars=100)
    with sqlite3.connect(str(selected / "universe.db")) as conn:
        conn.execute("CREATE TABLE asset_scores (symbol TEXT, eval_date TEXT, expectancy_30d REAL, lifecycle TEXT, quality_score REAL)")
        conn.execute("INSERT INTO asset_scores VALUES ('AAA', '2026-01-05 00:00:00', 0.5, 'active', 80.0)")

    # 外部 B 目录有 alpha 库
    foreign_alpha = global_dir / "alpha_os.db"
    _make_sample_sqlite(str(foreign_alpha), "AAA", 100.0, n_bars=100)

    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("XNLH_DATA_DIR", str(global_dir))

    ctx = BacktestContext(data_dir=str(selected))
    ctx.eval_df = pd.DataFrame({"symbol": ["AAA"], "eval_date": [pd.Timestamp("2026-01-05", tz="UTC")]})

    # 验证上下文内部 alpha 路径严格锚定在 selected_A，绝不是 None 亦不是 global_B
    assert ctx.db_path_alpha == str(selected / "alpha_os.db")
    assert not os.path.isfile(ctx.db_path_alpha)

    # 跟踪真实 SQLite 连接，证明没有向外部 B 目录建立连接，亦未尝试 stock_perp 回退
    connections = []
    original_connect = sqlite3.connect

    def spy_connect(*args, **kwargs):
        conn_target = args[0] if args else kwargs.get("database")
        connections.append(str(conn_target))
        return original_connect(*args, **kwargs)

    engine = PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(backend="python"),
        pool_size=1,
        forward_days=7,
        rotation_days=7,
        warmup_bars=50,
        context=ctx,
    )

    with patch("sqlite3.connect", side_effect=spy_connect):
        with pytest.raises(FileNotFoundError) as exc_info:
            engine.run()

    err_msg = str(exc_info.value)
    assert str(selected / "alpha_os.db") in err_msg or "alpha_os.db" in err_msg
    # 严格断言没有任何针对 global_B 或 stock_perp 的连接
    for conn in connections:
        assert str(foreign_alpha) not in conn, f"意外读取外部 alpha 库: {conn}"
        assert str(global_dir) not in conn, f"意外连接外部目录: {conn}"
        assert "stock_perp" not in conn, f"意外进入 stock_perp 兜底: {conn}"


def test_r1_momentum_direct_select_missing_alpha_fails_fast(tmp_path):
    """R1: 直接调用 MomentumV2UniverseOperator.select 时若缺少 alpha 库必须快速抛出 FileNotFoundError。"""
    selected = tmp_path / "selected_A"
    selected.mkdir()
    _make_sample_sqlite(str(selected / "hyperliquid_1h.db"), "AAA", 100.0, n_bars=10)
    ctx = BacktestContext(data_dir=str(selected))
    ctx.eval_df = pd.DataFrame({"symbol": ["AAA"], "eval_date": [pd.Timestamp("2026-01-05", tz="UTC")]})

    with pytest.raises(FileNotFoundError) as exc_info:
        MomentumV2UniverseOperator().select(pd.Timestamp("2026-01-05", tz="UTC"), ctx)
    assert str(selected / "alpha_os.db") in str(exc_info.value)


def test_r1_breadth_gate_missing_alpha_fails_fast(tmp_path):
    """R1: 直接调用 BreadthGateOperator.evaluate 时若缺少 alpha 库必须快速抛出 RuntimeError 并携带具体路径。"""
    selected = tmp_path / "selected_A"
    selected.mkdir()
    _make_sample_sqlite(str(selected / "hyperliquid_1h.db"), "AAA", 100.0, n_bars=10)
    ctx = BacktestContext(data_dir=str(selected))
    assets = [UniverseAsset("AAA")]

    with pytest.raises(RuntimeError) as exc_info:
        BreadthGateOperator().evaluate(pd.Timestamp("2026-01-05", tz="UTC"), assets, ctx)
    assert str(selected / "alpha_os.db") in str(exc_info.value)


def test_r1_non_alpha_consumers_functional_without_alpha(tmp_path):
    """R1: 不消费 alpha 的纯 catalog、Static + PassThrough 模式在指定目录缺 alpha 时保持完全可用。"""
    selected = tmp_path / "selected_A"
    selected.mkdir()
    ohlcv_path = str(selected / "hyperliquid_1h.db")
    univ_path = str(selected / "universe.db")

    _make_sample_sqlite(ohlcv_path, "CRWV", 100.0, n_bars=400)
    with sqlite3.connect(univ_path) as conn:
        conn.execute("CREATE TABLE asset_scores (symbol TEXT, eval_date TEXT, expectancy_30d REAL, lifecycle TEXT, quality_score REAL)")
        conn.execute("INSERT INTO asset_scores VALUES ('CRWV', '2026-01-05 00:00:00', 0.5, 'active', 80.0)")

    # 1. SQLite 基础上的 Static + PassThrough
    ctx_sqlite = BacktestContext(data_dir=str(selected))
    engine_sqlite = PipelineBacktestEngine(
        universe=StaticUniverseOperator(["CRWV"]),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(backend="python"),
        pool_size=1,
        forward_days=7,
        rotation_days=7,
        warmup_bars=50,
        context=ctx_sqlite,
    )
    res_sqlite = engine_sqlite.run()
    assert res_sqlite.total_trades >= 0
    assert "alpha" not in res_sqlite.data_manifest.get("sources", {})

    # 2. 纯 catalog 模式下的 Static + PassThrough
    cat = DuckDBCatalog(base_dir=str(tmp_path / "cat_data"))
    _make_sample_parquet(cat, "CRWV", 100.0, n_bars=400)
    ctx_cat = BacktestContext(catalog=cat, data_dir=str(selected))
    engine_cat = PipelineBacktestEngine(
        universe=StaticUniverseOperator(["CRWV"]),
        gate=PassThroughGateOperator(),
        signal=BreakoutSignalOperator(),
        exit=PlanCExitOperator(backend="python"),
        pool_size=1,
        forward_days=7,
        rotation_days=7,
        warmup_bars=50,
        context=ctx_cat,
    )
    res_cat = engine_cat.run()
    assert res_cat.total_trades >= 0
    assert "alpha" not in res_cat.data_manifest.get("sources", {})
    cat.close()


def test_r1_explicit_alpha_override_still_works(tmp_path):
    """R1: 显式 db_path_alpha 覆盖在指定目录下仍然拥有最高优先级并生效。"""
    selected = tmp_path / "selected_A"
    selected.mkdir()
    _make_sample_sqlite(str(selected / "hyperliquid_1h.db"), "CRWV", 100.0, n_bars=10)
    custom_alpha = tmp_path / "custom_alpha.db"
    _make_sample_sqlite(str(custom_alpha), "CRWV", 100.0, n_bars=400)

    ctx = BacktestContext(data_dir=str(selected), db_path_alpha=str(custom_alpha))
    assert ctx.db_path_alpha == str(custom_alpha)
    assert os.path.isfile(ctx.db_path_alpha)
