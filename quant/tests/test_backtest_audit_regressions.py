"""T-BT-01: causal decisions, explicit inputs and ledger conservation."""
import json
import sqlite3

import numpy as np
import pandas as pd
import pytest

from quant.backtest.pipeline.base import BacktestContext, resolve_valid_db_path
from quant.backtest.pipeline.engine import PipelineBacktestEngine
from quant.backtest.pipeline.operators.exit import DualResolutionExitOperator, PlanCExitOperator
from quant.backtest.pipeline.operators.gate import BreadthGateOperator, PassThroughGateOperator
from quant.backtest.pipeline.operators.signal import CustomSignalOperator
from quant.backtest.pipeline.operators.universe import RandomUniverseOperator, StaticUniverseOperator
from quant.backtest.pipeline.storage import ExperimentStore
from quant.backtest.pipeline.types import UniverseAsset
from quant.universe.asset_score_v2 import build_vol_percentile_map


@pytest.fixture(autouse=True)
def _audit_regression_private_fixture(tmp_path, monkeypatch):
    data_dir = tmp_path / 'private_backtest_env'
    data_dir.mkdir(parents=True, exist_ok=True)
    for name in ('hyperliquid_1h.db', 'alpha_os.db', 'universe.db'):
        db_file = data_dir / name
        with sqlite3.connect(db_file) as conn:
            conn.execute('CREATE TABLE IF NOT EXISTS ohlcv_1h(symbol TEXT, ts TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)')
            conn.execute('CREATE TABLE IF NOT EXISTS asset_scores(symbol TEXT, score REAL, eval_date TEXT)')
    monkeypatch.setenv('XNLH_DATA_DIR', str(data_dir))


def make_alpha(path, numeric=False):
    with sqlite3.connect(path) as conn:
        ts_type = 'INTEGER' if numeric else 'TEXT'
        conn.execute(f'CREATE TABLE ohlcv_1h(symbol TEXT, ts {ts_type}, open REAL, high REAL, low REAL, close REAL, volume REAL)')
        rows = []
        for day in range(45):
            ts = (pd.Timestamp('2024-01-01') + pd.Timedelta(days=day, hours=23)).strftime('%Y-%m-%d %H:%M:%S')
            for symbol in range(60):
                price = 100 + day * 2
                rows.append((f'A{symbol:02}', ts, price, price, price, price, symbol + 1))
        # More than 200 bars per symbol, all strictly before the decision.
        for day in range(45):
            for hour in range(4):
                ts = (pd.Timestamp('2024-01-01') + pd.Timedelta(days=day, hours=hour)).strftime('%Y-%m-%d %H:%M:%S')
                for symbol in range(60):
                    price = 100 + day * 2
                    rows.append((f'A{symbol:02}', ts, price, price, price, price, symbol + 1))
        if numeric:
            rows = [(symbol, int(pd.to_datetime(ts, utc=True).timestamp() * 1000), *values)
                    for symbol, ts, *values in rows]
        conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', rows)


@pytest.mark.parametrize('numeric', [False, True])
def test_future_rows_cannot_change_volume_or_gate(tmp_path, numeric):
    path = tmp_path / 'alpha.db'
    make_alpha(path, numeric=numeric)
    ed = pd.Timestamp('2024-02-15', tz='UTC')
    context = BacktestContext(db_path_alpha=str(path))
    gate = BreadthGateOperator()
    assets = [UniverseAsset('A00')]
    before = gate.evaluate(ed, assets, context)
    volumes = build_vol_percentile_map('2024-02-15', asof=ed, db_path_alpha=str(path))
    future_ts = int((ed + pd.Timedelta(hours=23)).timestamp() * 1000) if numeric else '2024-02-15 23:00:00'
    incomplete_ts = int((ed - pd.Timedelta(minutes=30)).timestamp() * 1000) if numeric else '2024-02-14 23:30:00'
    with sqlite3.connect(path) as conn:
        conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', [
            (f'A{i:02}', future_ts, 80 if i < 30 else 190,
             190, 80, 80 if i < 30 else 190, 1e8 if i == 0 else i + 1)
            for i in range(60)
        ])
        conn.execute('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)',
                     ('A00', incomplete_ts, 80, 80, 80, 80, 1e9))
    after = gate.evaluate(ed, assets, BacktestContext(db_path_alpha=str(path)))
    assert before.passed and after.passed
    assert before.reason == after.reason
    assert volumes == build_vol_percentile_map('2024-02-15', asof=ed, db_path_alpha=str(path))


@pytest.mark.parametrize('kind', ['missing', 'empty', 'stale'])
def test_breadth_data_failure_blocks(tmp_path, kind):
    path = tmp_path / 'alpha.db'
    if kind == 'empty':
        with sqlite3.connect(path) as conn:
            conn.execute('CREATE TABLE ohlcv_1h(symbol TEXT, ts TEXT, close REAL)')
    elif kind == 'stale':
        make_alpha(path)
    context = BacktestContext()
    if kind == 'missing':
        with pytest.raises(RuntimeError, match='门禁输入无效.*asof='):
            BreadthGateOperator(str(path)).evaluate(pd.Timestamp('2024-03-01', tz='UTC'), [UniverseAsset('A')], context)
        assert not path.exists()
        return
    decision = BreadthGateOperator(str(path)).evaluate(pd.Timestamp('2024-03-01', tz='UTC'), [UniverseAsset('A')], context)
    assert not decision.passed
    assert decision.reason in ('GATE_DATA_ERROR', 'GATE_NO_DATA')
    assert not (kind == 'missing' and path.exists())


def test_explicit_missing_source_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match='显式回测数据源不存在'):
        resolve_valid_db_path('alpha_os.db', str(tmp_path / 'absent.db'))


def test_explicit_sqlite_does_not_load_default_parquet(tmp_path):
    path = tmp_path / 'ohlcv.db'
    make_alpha(path)
    context = BacktestContext(db_path_ohlcv=str(path))
    assert context.catalog is None
    assert len(context.get_ohlcv('A00')) == 225


def test_random_pool_uses_history_and_repeats_deterministically():
    ed = pd.Timestamp('2024-02-15', tz='UTC')
    context = BacktestContext()
    context.eval_df = pd.DataFrame({'symbol': ['A', 'B', 'FUTURE'], 'eval_date': [ed - pd.Timedelta(days=1)] * 2 + [ed + pd.Timedelta(days=1)]})
    operator = RandomUniverseOperator(7)
    first = operator.select(ed, context, 2)
    second = operator.select(ed, context, 2)
    assert [a.symbol for a in first] == [a.symbol for a in second]
    assert {a.symbol for a in first} == {'A', 'B'}


def flat_bars(prices):
    prices = np.asarray(prices, dtype=float)
    index = pd.date_range('2024-02-15', periods=len(prices), freq='h', tz='UTC')
    return pd.DataFrame({'open': prices, 'high': prices + .01, 'low': prices - .01,
                         'close': prices, 'volume': 1e5, 'symbol': 'A'}, index=index)


def dual(**kwargs):
    return DualResolutionExitOperator(fixed_sl=.5, take_profit=.5, trailing_sl=0,
                                     be_threshold=0, slippage=0, fee_taker=0, fee_maker=0,
                                     funding_rate_per_8h=0, **kwargs)


def test_dual_closed_signal_and_no_stale_reentry():
    pytest.importorskip('quant_rs')
    bars = flat_bars([100] * 8)
    signals = pd.Series([1, 1, 1, 0, 0, 0, 0, 0], index=bars.index)
    _, trades, _ = dual(max_hold=1).simulate(bars, signals)
    assert len(trades) == 1
    assert trades[0]['entry_idx'] == 1
    assert pd.Timestamp(trades[0]['entry_time']) >= bars.index[0] + pd.Timedelta(hours=1)


def test_dual_marks_open_position_and_settles_terminal_loss():
    pytest.importorskip('quant_rs')
    bars = flat_bars([100, 99, 98, 97])
    signals = pd.Series([1] * 4, index=bars.index)
    _, trades, equity = dual(max_hold=100).simulate(bars, signals)
    assert len(trades) == 1
    assert trades[0]['entry_idx'] == 1
    assert equity.iloc[2] < equity.iloc[1]
    assert equity.iloc[-1] == pytest.approx(1 + trades[0]['capital_return'])
    assert equity.iloc[-1] < 1


def test_dual_binding_rejects_unrepresentable_utc_timestamp():
    quant_rs = pytest.importorskip('quant_rs')
    with pytest.raises(ValueError, match='UTC timestamp'):
        quant_rs.run_dual_resolution_simulation_py(
            signals_json='[]', fine_opens=[100., 100.], fine_highs=[101., 101.],
            fine_lows=[99., 99.], fine_closes=[100., 100.], fine_volumes=[100., 100.],
            fine_timestamps_ms=[1, 9_223_372_036_854_775_000],
        )


def weighted_fixture():
    class Weighted(StaticUniverseOperator):
        def select(self, eval_date, context, pool_size=2):
            return [UniverseAsset('A', .9), UniverseAsset('B', .1)]

    class ControlledExit(PlanCExitOperator):
        def simulate(self, df_window, signal_series, sl_prices=None):
            final = 1.1 if df_window['symbol'].iloc[0] == 'A' else 1
            return {'Trades': 0, 'TotalRet%': (final - 1) * 100}, [], pd.Series(np.linspace(1, final, len(df_window)), index=df_window.index)

    ed = pd.Timestamp('2024-02-15', tz='UTC')
    context = BacktestContext()
    context.eval_df = pd.DataFrame({'symbol': ['A', 'B'], 'eval_date': [ed] * 2})
    for symbol in ('A', 'B'):
        bars = flat_bars([100] * 250)
        bars.index = pd.date_range(ed - pd.Timedelta(hours=200), periods=250, freq='h')
        bars['symbol'] = symbol
        bars['ts'] = bars.index.astype('int64') // 10**6
        context.ohlcv_cache[symbol] = bars.reset_index(drop=True)

    def signal(symbol, frame, _context):
        frame['ts'] = pd.to_datetime(frame['ts'], utc=True)
        frame['signal'] = 0
        return frame

    engine = PipelineBacktestEngine(Weighted(['A', 'B']), PassThroughGateOperator(),
                                    CustomSignalOperator(signal), ControlledExit(), pool_size=2, context=context)
    return engine


def test_portfolio_respects_asset_weights():
    assert weighted_fixture().run().total_ret_pct == pytest.approx(9)


def test_experiment_fingerprint_changes_with_fee_and_persists_inputs(tmp_path):
    engine = weighted_fixture()
    first = engine.run()
    engine.exit.params['fee_taker'] = .01
    second = engine.run()
    assert first.config_fingerprint != second.config_fingerprint
    assert first.run_config['operators']['exit']['parameters']['params']['fee_taker'] != .01
    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    exp_id = store.save(second, 'causal-inputs')
    with sqlite3.connect(store.db_path) as conn:
        payload = json.loads(conn.execute('SELECT config_json FROM experiments WHERE id=?', (exp_id,)).fetchone()[0])
    assert payload['run_config']['operators']['exit']['parameters']['params']['fee_taker'] == .01
    assert payload['run_config']['schedule']['pool_size'] == 2
    assert payload['data_manifest']['ohlcv']


def test_input_database_change_during_run_is_rejected(tmp_path):
    engine = weighted_fixture()
    path = tmp_path / 'alpha.db'
    make_alpha(path)
    engine.context.db_path_alpha = str(path)
    simulate = engine.exit.simulate

    def mutate(df_window, signal_series, sl_prices=None):
        with sqlite3.connect(path) as conn:
            conn.execute('UPDATE ohlcv_1h SET close=close+1 WHERE symbol=?', ('A00',))
        return simulate(df_window, signal_series, sl_prices)

    engine.exit.simulate = mutate
    with pytest.raises(RuntimeError, match='运行期间变化'):
        engine.run()


def test_rust_accel_gate_future_rows_cannot_change_past_windows(tmp_path):
    """验证 Rust 加速桥门禁因果性: 追加未来数据绝不能改变历史时刻的门禁判定"""
    from quant.core.rust_accel import load_runtime_breadth_windows
    path = tmp_path / 'alpha_accel.db'
    make_alpha(path, numeric=False)
    eval_dates = ['2024-02-15']

    before_windows = load_runtime_breadth_windows(str(path), eval_dates=eval_dates)

    # 注入决策日当晚未来数据与下周极端暴跌数据
    future_ts = '2024-02-15 23:00:00'
    with sqlite3.connect(path) as conn:
        conn.executemany('INSERT INTO ohlcv_1h VALUES (?,?,?,?,?,?,?)', [
            (f'A{i:02}', future_ts, 10, 10, 10, 10, 1e8)
            for i in range(60)
        ])

    after_windows = load_runtime_breadth_windows(str(path), eval_dates=eval_dates)
    assert before_windows == after_windows, "未来数据追加改变了历史决策时刻的门禁窗口判定"


def test_rust_accel_missing_or_corrupt_pool_raises(tmp_path):
    """验证 Rust 回测输入验证: 开启门禁时池文件缺失或损坏必须显式抛出 ValueError，严禁静默回退"""
    from quant.core.rust_accel import run_rust_rolling_backtest, is_rust_available
    if not is_rust_available():
        pytest.skip("quant_rs 不可用")

    non_existent = str(tmp_path / 'missing_pools.json')
    with pytest.raises(ValueError, match="does not exist"):
        run_rust_rolling_backtest(db_path="data/alpha_os.db", pools_json_path=non_existent, breadth_gate=True)

    corrupt_file = tmp_path / 'corrupt_pools.json'
    corrupt_file.write_text('{invalid_json', encoding='utf-8')
    with pytest.raises(ValueError, match="Failed to read/parse"):
        run_rust_rolling_backtest(db_path="data/alpha_os.db", pools_json_path=str(corrupt_file), breadth_gate=True)


def test_rust_accel_breadth_data_error_raises():
    """验证 Rust 门禁异常上报: 数据损坏或非法路径必须抛出异常，绝不包装成正常回测结果"""
    from quant.core.rust_accel import load_runtime_breadth_windows
    # 非法/损坏的数据库连接必须抛错，不能吃掉异常返回伪造的 GATE_DATA_ERROR 窗口
    with pytest.raises(Exception):
        load_runtime_breadth_windows("/path/to/non_existent_breadth.db", eval_dates=['2026-01-01'])


def test_rust_benchmark_sleeves_parity_with_python(tmp_path):
    """验证 Python 与 Rust 在 Benchmark 固定资金分仓与联合时间轴上的完整净值曲线物理对账。
    实际调用 Python (rb.backtest_window) 与 Rust (run_rust_rolling_backtest) 回测入口，
    在同一行情、参数和时点比较完整净值曲线，并证明聚合公式改错时测试必定失败。"""
    from quant.core.rust_accel import is_rust_available, run_rust_rolling_backtest
    if not is_rust_available():
        pytest.skip("quant_rs 不可用")

    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    db_candidate = None
    for p in (root / 'data' / 'alpha_os.db', root / 'quant' / 'data' / 'alpha_os.db'):
        if p.exists() and p.stat().st_size > 1024:
            db_candidate = p
            break
    if db_candidate is None:
        pytest.skip("alpha_os.db 不存在")

    db_path = str(db_candidate)
    eval_date_str = "2026-06-23"
    symbols = ["ARM", "ORCL"]
    pool_size = 2
    capital = 500.0

    # 1. 构造单期候选池快照
    pools_file = tmp_path / "test_pools.json"
    pools_file.write_text(json.dumps({eval_date_str: symbols}), encoding="utf-8")

    # 2. 实际调用 Rust 原生滚动回测入口 (执行 aggregate_benchmark_sleeves)
    res_rust = run_rust_rolling_backtest(
        db_path=db_path,
        pools_json_path=str(pools_file),
        pool_size=pool_size,
        days=14,
        capital=capital,
        mode="benchmark",
        breadth_gate=False,
    )

    # 3. 实际调用 Python 端标准回测与固定资金分仓聚合入口
    import quant.universe.rolling_backtest as rb
    conn = sqlite3.connect(db_path)
    try:
        ohlcv_map = {sym: rb.load_ohlcv(sym, conn) for sym in symbols}
    finally:
        conn.close()

    ed = pd.Timestamp(f"{eval_date_str} 00:00:00", tz="UTC")
    start_ts_ms = int(ed.timestamp() * 1000)
    end_ts_ms = int((ed + pd.Timedelta(days=14)).timestamp() * 1000)

    sym_results = {}
    for sym in symbols:
        r = rb.backtest_window(sym, ohlcv_map[sym], start_ts_ms, end_ts_ms, factor_name="dual_mode_1h")
        assert r is not None, f"标的 {sym} 回测切片失败"
        sym_results[sym] = r

    # Python 官方 benchmark 固定资金分仓与联合时间轴聚合 (与 rolling.rs::aggregate_benchmark_sleeves 对齐)
    all_eq = {sym: r["eq"] for sym, r in sym_results.items()}
    all_idx = None
    for eq in all_eq.values():
        all_idx = eq.index if all_idx is None else all_idx.union(eq.index)
    all_idx = all_idx.sort_values()

    portfolio_curve = pd.Series(1.0, index=all_idx)
    weight = 1.0 / float(pool_size)
    for eq in all_eq.values():
        aligned = eq.reindex(all_idx).ffill().fillna(1.0)
        portfolio_curve += weight * (aligned - 1.0)

    py_equity_curve = capital * portfolio_curve.values
    rust_equity_curve = np.array(res_rust["equity_curve"])

    # 4. 逐 bar 比对完整净值曲线与交易总数
    assert len(py_equity_curve) > 0
    assert len(py_equity_curve) == len(rust_equity_curve)
    np.testing.assert_allclose(
        rust_equity_curve, py_equity_curve,
        rtol=1e-5, atol=1e-5,
        err_msg="Python 与 Rust 端回测入口完整净值曲线不匹配"
    )
    py_total_trades = sum(r["n_trades"] for r in sym_results.values())
    assert res_rust["total_trades"] == py_total_trades
    assert np.isclose(res_rust["final_equity"], py_equity_curve[-1], atol=1e-4)

    # 5. Distinguish the actual fixed sleeves from a daily rebalanced alternative.
    eq_a = all_eq[symbols[0]].reindex(all_idx).ffill().fillna(1.0).values
    eq_b = all_eq[symbols[1]].reindex(all_idx).ffill().fillna(1.0).values
    wrong_rebalanced_curve = capital * np.cumprod(1 + .5 * (
        pd.Series(eq_a).pct_change().fillna(0).to_numpy() + pd.Series(eq_b).pct_change().fillna(0).to_numpy()))
    assert not np.allclose(rust_equity_curve, wrong_rebalanced_curve, rtol=1e-8, atol=1e-8), \
        "行情样本不足以区分固定分仓与动态再平衡"


def test_cold_start_reference_is_not_a_crash(monkeypatch, tmp_path):
    from quant.scripts import check_breadth
    from quant.core.rust_accel import load_runtime_breadth_windows
    index = pd.date_range('2024-02-09', periods=6, freq='D')
    breadth = pd.Series(.7, index=index)
    reference = pd.Series(np.nan, index=index)
    monkeypatch.setattr(check_breadth, 'load_breadth', lambda *args, **kwargs:
                        (breadth, reference, pd.Series(60, index=index), '2024-02-14 23:00:00'))
    decision = BreadthGateOperator().evaluate(pd.Timestamp('2024-02-15', tz='UTC'),
                                               [UniverseAsset('A')], BacktestContext())
    assert decision.passed
    assert decision.metadata['warmup_lookback'] == 'insufficient'
    path = tmp_path / 'cold-start.db'
    make_alpha(path)
    assert load_runtime_breadth_windows(str(path), ['2024-02-15']) == []


def scheduled_fixture(backend):
    from quant.backtest.pipeline.base import BaseGateOperator
    from quant.backtest.pipeline.types import GateDecision
    from quant.backtest.pipeline.operators.exit import GenericSLTPExitOperator
    engine = weighted_fixture()
    engine.universe = StaticUniverseOperator(['A'])
    engine.pool_size = 1
    engine.forward_days = 2
    engine.rotation_days = 2
    engine.gate_refresh_hours = 1
    origin = pd.Timestamp('2024-02-15', tz='UTC')

    class ScheduledGate(BaseGateOperator):
        name = 'ScheduledTest'

        def __init__(self):
            self.initial_block_hours = 0

        def evaluate(self, eval_date, universe, context):
            hour = (pd.to_datetime(eval_date, utc=True) - origin).total_seconds() / 3600
            passed = hour >= self.initial_block_hours and not 2 <= hour < 5
            return GateDecision(passed, 'TEST_OPEN' if passed else 'TEST_CLOSED')

    def signal(symbol, frame, context):
        frame['ts'] = pd.to_datetime(frame['ts'], utc=True)
        frame['signal'] = 1
        return frame

    engine.gate = ScheduledGate()
    engine.signal = CustomSignalOperator(signal)
    params = dict(fixed_sl=.5, take_profit=.5, trailing_sl=0, be_threshold=0,
                  fee_taker=0, fee_maker=0, slippage=0, funding_rate_per_8h=0, max_hold=3, reentry_block=False)
    engine.exit = dual(max_hold=3, reentry_block=False) if backend == 'dual' else GenericSLTPExitOperator(backend=backend, **params)
    return engine


@pytest.mark.parametrize('backend', ['python', 'rust', 'dual'])
def test_scheduled_gate_blocks_entries_but_preserves_timeout(backend):
    if backend != 'python':
        pytest.importorskip('quant_rs')
    result = scheduled_fixture(backend).run()
    origin = pd.Timestamp('2024-02-15', tz='UTC')
    assert result.trades[0].entry_time == origin + pd.Timedelta(hours=1)
    assert result.trades[0].exit_time == origin + pd.Timedelta(hours=4)
    assert 'timeout' in result.trades[0].exit_type
    assert result.trades[1].entry_time == origin + pd.Timedelta(hours=5)
    assert all(not origin + pd.Timedelta(hours=2) <= trade.entry_time < origin + pd.Timedelta(hours=5)
               for trade in result.trades)
    assert any(not item['passed'] for item in result.periods[0].gate_history)
    assert result.run_config['gate_schedule'] == 'scheduled-entry-only'


def test_initial_gate_closure_can_resume_inside_period():
    engine = scheduled_fixture('python')
    origin = pd.Timestamp('2024-02-15', tz='UTC')
    engine.gate.initial_block_hours = 2
    result = engine.run()
    assert not result.periods[0].gate_decision.passed
    assert result.trades[0].entry_time == origin + pd.Timedelta(hours=5)
    assert result.total_trades > 0


def test_partial_coverage_and_comparison_provenance(tmp_path):
    from quant.backtest.pipeline.reporter import BacktestReporter
    engine = weighted_fixture()
    first = engine.run()
    assert first.periods[0].data_coverage['assets']['A']['ends_before_window']
    first.avg_loss_pct = .76
    report = BacktestReporter(first).generate_console_report()
    assert '未完整覆盖' in report
    assert '平均亏损:    -0.76%' in report
    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    left = store.save(first, 'first')
    engine.exit.params['fee_taker'] = .01
    right = store.save(engine.run(), 'fee')
    assert store.compare(left, right)['comparable']
    engine.context.ohlcv_cache['A'].loc[0, 'close'] += 1
    changed = engine.run()
    mismatch = store.save(changed, 'different-data')
    assert not store.compare(left, mismatch)['comparable']
    assert not store.compare_to_baseline(left)['comparable']


@pytest.mark.parametrize('backend', ['rust', 'dual'])
def test_binding_rejects_misaligned_entry_permissions(backend):
    quant_rs = pytest.importorskip('quant_rs')
    args = dict(config_json='{}', entry_allowed=[True])
    if backend == 'rust':
        args.update(opens=[100.] * 2, highs=[101.] * 2, lows=[99.] * 2, closes=[100.] * 2,
                    timestamps_ms=[1707955200000, 1707958800000], signals=[1, 1])
        function = quant_rs.run_sltp_simulation
    else:
        args.update(signals_json='[]', fine_opens=[100.] * 2, fine_highs=[101.] * 2,
                    fine_lows=[99.] * 2, fine_closes=[100.] * 2, fine_volumes=[100.] * 2,
                    fine_timestamps_ms=[1707955200000, 1707958800000])
        function = quant_rs.run_dual_resolution_simulation_py
    with pytest.raises(ValueError, match='entry_allowed length'):
        function(**args)


def test_native_run_rejects_pool_change_during_calculation(tmp_path, monkeypatch):
    pytest.importorskip('quant_rs')
    from quant.core import rust_accel
    path = tmp_path / 'alpha.db'
    make_alpha(path)
    pool = tmp_path / 'pools.json'
    pool.write_text(json.dumps({'2024-02-15': ['A00']}))

    def mutate(*args, **kwargs):
        pool.write_text(json.dumps({'2024-02-15': ['A01']}))
        return '{}'

    monkeypatch.setattr(rust_accel.quant_rs, 'run_rolling_backtest', mutate)
    with pytest.raises(RuntimeError, match='运行期间变化'):
        rust_accel.run_rust_rolling_backtest(str(path), str(pool))


def test_no_new_trigger_does_not_release_an_existing_cycle(monkeypatch):
    from quant.scripts import check_breadth
    index = pd.date_range('2024-02-06', periods=9, freq='D')
    breadth = pd.Series([.9] * 7 + [.5, .4], index=index)
    reference = breadth.rolling(7, min_periods=7).max()
    monkeypatch.setattr(check_breadth, 'load_breadth', lambda *args, **kwargs:
                        (breadth, reference, pd.Series(60, index=index), '2024-02-14 23:00:00'))
    # .4 is below the trigger floor, but the earlier .5 crash has not recovered.
    decision = BreadthGateOperator().evaluate(pd.Timestamp('2024-02-15', tz='UTC'),
                                               [UniverseAsset('A')], BacktestContext())
    assert not decision.passed
    assert decision.reason == 'BREADTH_CRASH_INTERCEPTED'
    assert decision.metadata['trigger_date'] == '2024-02-13'


def test_missing_sleeve_stays_cash():
    engine = weighted_fixture()
    engine.context.ohlcv_cache['B'] = pd.DataFrame()
    result = engine.run()
    assert result.total_ret_pct == pytest.approx(9)
    assert sum(result.periods[0].asset_pnl.values()) == pytest.approx(result.final_equity - result.initial_capital)


def test_trade_audit_fields_survive_storage(tmp_path):
    result = scheduled_fixture('python').run()
    store = ExperimentStore(str(tmp_path / 'experiments.db'))
    identifier = store.save(result, 'execution-audit')
    stored = store.get(identifier)
    assert stored['trades'][0]['entry_time'] == '2024-02-15 01:00:00'
    assert stored['trades'][0]['exit_time'] == '2024-02-15 04:00:00'
    assert stored['trades'][0]['initial_stop'] == result.trades[0].initial_stop
    assert stored['trades'][0]['funding_paid'] == result.trades[0].funding_paid
    assert isinstance(stored['trades'][0]['pos'], int)


def test_synthetic_pipeline_python_rust_union_curve_parity():
    from quant.backtest.pipeline.operators.exit import GenericSLTPExitOperator
    pytest.importorskip('quant_rs')

    def build(backend):
        engine = weighted_fixture()
        for symbol, step in [('A', .04), ('B', -.03)]:
            frame = engine.context.ohlcv_cache[symbol]
            prices = 100 + np.arange(len(frame)) * step
            frame['open'] = prices
            frame['close'] = prices
            frame['high'] = prices + .01
            frame['low'] = prices - .01
            if symbol == 'B':
                engine.context.ohlcv_cache[symbol] = frame.drop(index=list(range(200, 205)) + list(range(245, 250))).reset_index(drop=True)

        def signal(symbol, frame, context):
            frame['ts'] = pd.to_datetime(frame['ts'], utc=True)
            frame['signal'] = 1 if symbol == 'A' else -1
            return frame

        engine.signal = CustomSignalOperator(signal)
        engine.exit = GenericSLTPExitOperator(backend=backend, fixed_sl=.5, take_profit=.5,
                                              trailing_sl=0, be_threshold=0, max_hold=3, reentry_block=False)
        return engine

    python, rust = build('python').run(), build('rust').run()
    assert python.total_trades == rust.total_trades > 0
    assert len(python.equity_curve) == 51  # Initial capital + union of fifty bars.
    assert python.equity_curve['timestamp'].tolist() == rust.equity_curve['timestamp'].tolist()
    np.testing.assert_allclose(python.equity_curve['equity'], rust.equity_curve['equity'], rtol=1e-12, atol=1e-10)
    assert sum(python.periods[0].asset_pnl.values()) == pytest.approx(python.final_equity - python.initial_capital)


def test_cli_invalid_static_pool_does_not_create_experiment_db(tmp_path, monkeypatch):
    import sys
    from quant.scripts import run_modular_backtest
    database = tmp_path / 'unused-experiments.db'
    monkeypatch.setattr(sys, 'argv', ['run_modular_backtest', '--universe', 'static', '--symbols', 'A,A',
                                     '--pool', '2', '--no-save', '--experiment-db', str(database)])
    with pytest.raises(ValueError, match='不同标的'):
        run_modular_backtest.main()
    assert not database.exists()
