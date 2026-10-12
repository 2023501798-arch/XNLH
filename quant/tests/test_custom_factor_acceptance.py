"""T-BT-07 返工 项 3: 自定义因子接入现有引擎的完整验收。

用一个**简单、诚实**的因子 (N 根收盘价简单移动平均方向), 不追求赚钱,
只验证接入引擎后五项契约:

  A. 产生真实成交 (不是空跑)
  B. 前视免疫 — 追加未来数据不改变过去信号
  C. 费用与净值核算正确 (手工复核恒等式)
  D. 结果可落库 (config_json 三键齐备)
  E. 同配置复跑一致 (曲线与交易逐行相同)

因子刻意保持简单: 只用 close 与固定回看窗口, 无 ATR/无通道, 便于手工核对。
"""
import json
import os
import shutil
import sqlite3
import sys

import pandas as pd
import pytest

WT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (WT_ROOT, os.path.join(WT_ROOT, 'quant')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.backtest.pipeline import (  # noqa: E402
    PipelineBacktestEngine, ExperimentStore,
    MomentumV2UniverseOperator, BreadthGateOperator,
    GenericSLTPExitOperator, CustomSignalOperator,
)
from quant.backtest.pipeline.base import BacktestContext  # noqa: E402

SRC_ALPHA = '/mnt/d/XNLH/data/alpha_os.db'
SRC_UNIVERSE = '/mnt/d/XNLH/quant/universe/universe.db'

LOOKBACK = 12          # 因子回看根数 (刻意小, 便于手工核对)
FIXED_WINDOW = ('2026-06-23', '2026-07-07')


def _ma_factor(symbol, ohlcv_window, context):
    """简单 MA 方向因子: close 上穿其 N 根均值做多, 下穿做空, 否则 FLAT。

    只用历史 bar (含当前 bar 的收盘), 不含任何未来数据。

    关于 ts: 引擎调用本算子前已把 ts 转成字符串 (pipeline/engine.py:224 的
    `full['ts'] = pd.to_datetime(...).astype(str)`), 随后 `set_index('ts')`
    再与 pd.Timestamp 比较 — 所以算子必须把 ts 转回 datetime, 否则引擎侧
    会抛 `TypeError: '>=' not supported between instances of 'str' and 'Timestamp'`。
    返回列与 BreakoutSignal 对齐: ['ts', 'signal', 'sl_price']。
    """
    df = ohlcv_window.sort_values('ts').copy()
    if len(df) < LOOKBACK + 2:
        return None
    ts = pd.to_datetime(df['ts'], utc=True)
    ma = df['close'].rolling(LOOKBACK, min_periods=LOOKBACK).mean()
    cross_up = (df['close'] > ma) & (df['close'].shift(1) <= ma.shift(1))
    cross_dn = (df['close'] < ma) & (df['close'].shift(1) >= ma.shift(1))
    signal = pd.Series(0, index=df.index, dtype=int)
    signal[cross_up] = 1
    signal[cross_dn] = -1
    # 止损用固定 2% (不用 ATR, 保持可手工核算)
    sl = df['close'] * 0.98

    # 输出必须**保留原始 OHLC 列** — 出场算子 (PlanCExit / GenericSLTPExit)
    # 要读 open/high/low/close 撮合。只返回 signal/sl_price 会 KeyError: 'open'。
    # 这与 BreakoutSignalOperator 的行为一致: 它在原 df 上加两列再整体返回。
    out = df.copy()
    out['ts'] = ts.reset_index(drop=True)
    out['signal'] = signal.reset_index(drop=True)
    out['sl_price'] = sl.reset_index(drop=True)
    return out


def _build_engine(store_db):
    return PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=BreadthGateOperator(),
        signal=CustomSignalOperator(_ma_factor, name='SimpleMA(l=%d)' % LOOKBACK),
        exit=GenericSLTPExitOperator(backend='python'),
        initial_capital=500.0, pool_size=5,
        forward_days=14, rotation_days=14, warmup_bars=200,
        start_date=FIXED_WINDOW[0], end_date=FIXED_WINDOW[1],
        db_path_ohlcv=SRC_ALPHA, db_path_alpha=SRC_ALPHA,
        db_path_universe=SRC_UNIVERSE,
    ), store_db


def _run_once(store_db, name):
    engine, _ = _build_engine(store_db)
    result = engine.run()
    exp_id = ExperimentStore(store_db).save(result, name=name, tags=['bt07r', 'custom-factor'])
    return result, exp_id


# ─────────────────────── A. 产生真实成交 ───────────────────────

def test_custom_factor_produces_real_trades(tmp_path):
    store = str(tmp_path / 'exp.db')
    result, exp_id = _run_once(store, 'custom factor A')
    assert exp_id, '必须返回实验编号'
    assert result.total_trades > 0, '自定义因子必须产生真实成交, 不能空跑'
    assert len(result.periods) >= 1
    # 每笔交易字段齐全
    for t in result.trades[:5]:
        assert t.symbol and t.entry_price > 0 and t.exit_price > 0
        assert t.exit_type
        assert t.entry_time is not None and t.exit_time is not None


# ─────────────────────── B. 前视免疫 ───────────────────────

def test_appending_future_data_does_not_change_past_signals():
    """追加未来 bar 后, 过去各 bar 的信号必须逐行不变。"""
    ctx = BacktestContext(db_path_ohlcv=SRC_ALPHA, db_path_alpha=SRC_ALPHA,
                          db_path_universe=SRC_UNIVERSE)
    # 取一个真实标的的窗口
    df = ctx.get_ohlcv('XYZ-ARM')
    assert df is not None and len(df) > 400, '需要足够长的真实行情'
    window = df.iloc[:400].copy()

    before = _ma_factor('XYZ-ARM', window, ctx)
    assert before is not None and len(before) == len(window)

    # 追加 100 根"未来"数据 (人为构造, 价格剧烈变动以放大前视影响)
    future = df.iloc[400:500].copy()
    future['close'] = future['close'] * 3.0 + 1000.0
    future['high'] = future['high'] * 3.0 + 1000.0
    future['low'] = future['low'] * 3.0 + 1000.0
    extended = pd.concat([window, future], ignore_index=True)

    after = _ma_factor('XYZ-ARM', extended, ctx)
    assert after is not None
    # 对齐到同样长度: after 可能因 drop 末根等逻辑不同, 按 ts 内连接取前 400 行
    merged = before.merge(after, on='ts', suffixes=('_old', '_new'))
    assert len(merged) >= 380, f'可对比行数过少: {len(merged)}'
    diff = merged[merged['signal_old'] != merged['signal_new']]
    assert diff.empty, (
        f'前视泄漏: {len(diff)} 行信号因追加未来数据而改变, 例: '
        f'{diff[["ts", "signal_old", "signal_new"]].head(3).to_dict("records")}')


# ─────────────────────── C. 费用与净值核算 ───────────────────────

def test_fee_and_equity_accounting_is_consistent(tmp_path):
    """手工复核: 期末净值 = 初始 * (1 + 总收益率); 每笔资金收益与手续费方向一致。"""
    store = str(tmp_path / 'exp.db')
    result, _ = _run_once(store, 'custom factor C')

    # 恒等式 1: 汇总指标自洽
    expected_ret = (result.final_equity - result.initial_capital) / result.initial_capital * 100
    assert result.total_ret_pct == pytest.approx(expected_ret, rel=1e-9), \
        'total_ret_pct 必须与 final_equity/initial_capital 一致'

    # 恒等式 2: 净值曲线首末与汇总一致
    curve = result.equity_curve
    assert curve['equity'].iloc[0] == pytest.approx(result.initial_capital, rel=1e-9)
    assert curve['equity'].iloc[-1] == pytest.approx(result.final_equity, rel=1e-9)

    # 恒等式 3: 回撤非正, 且 max drawdown 与曲线一致
    dd = curve['drawdown_pct']
    assert (dd <= 1e-9).all(), '回撤必须 <= 0'
    assert dd.min() == pytest.approx(result.mdd_pct, rel=1e-9), \
        'mdd_pct 必须等于曲线最小回撤'

    # 恒等式 4: 每笔交易的资金收益方向与 pnl 方向一致 (费率只会让净收益更差)
    for t in result.trades:
        if t.pnl_pct > 0:
            assert t.capital_return > 0, f'盈利交易的资金收益应为正: {t}'
        elif t.pnl_pct < 0:
            assert t.capital_return < 0, f'亏损交易的资金收益应为负: {t}'
        # 手续费/资金费字段必须存在 (哪怕是 0)
        assert t.funding_paid is not None
        assert t.initial_stop is not None


def test_fee_parameters_are_applied(tmp_path):
    """GenericSLTPExitOperator 必须真的带上费率参数 (不是默认 0)。"""
    from quant.backtest.pipeline.operators.exit import GenericSLTPExitOperator
    op = GenericSLTPExitOperator(backend='python')
    params = op.params.get('params', op.params)
    assert float(params['fee_taker']) > 0, 'Taker 费率必须为正'
    assert float(params['fee_maker']) > 0, 'Maker 费率必须为正'
    assert float(params['slippage']) > 0, '滑点必须为正'


# ─────────────────────── D. 可落库 ───────────────────────

def test_result_persists_with_full_signature(tmp_path):
    store = str(tmp_path / 'exp.db')
    _, exp_id = _run_once(store, 'custom factor D')

    st = ExperimentStore(store, read_only=True)
    detail = st.get(exp_id)
    assert detail is not None
    payload = json.loads(detail['config_json'])
    for key in ('run_config', 'data_manifest', 'periods'):
        assert payload.get(key), f'落库必须包含 {key}'
    assert payload['run_config']['operators']['signal']['name'] == 'SimpleMA(l=%d)' % LOOKBACK, \
        '落库的算子名必须反映自定义因子'
    assert detail['equity_curve'], '必须落净值曲线'
    assert detail['trades'], '必须落交易明细'
    # 数据指纹 (可追溯)
    assert payload['data_manifest'].get('fingerprint')
    assert payload['data_manifest'].get('sources')


# ─────────────────────── E. 同配置复跑一致 ───────────────────────

def test_rerun_with_same_config_is_identical(tmp_path):
    store = str(tmp_path / 'exp.db')
    r1, id1 = _run_once(store, 'rerun 1')
    r2, id2 = _run_once(store, 'rerun 2')

    assert r1.total_ret_pct == r2.total_ret_pct, '同配置复跑收益必须一致'
    assert r1.final_equity == r2.final_equity
    assert r1.mdd_pct == r2.mdd_pct
    assert r1.total_trades == r2.total_trades
    assert len(r1.trades) == len(r2.trades)

    c1 = [tuple(x) for x in r1.equity_curve[['timestamp', 'equity', 'drawdown_pct']].values]
    c2 = [tuple(x) for x in r2.equity_curve[['timestamp', 'equity', 'drawdown_pct']].values]
    assert c1 == c2, '净值曲线必须逐点一致'

    t1 = [(t.symbol, str(t.entry_time), str(t.exit_time), t.entry_price,
           t.exit_price, t.exit_type, t.pnl_pct) for t in r1.trades]
    t2 = [(t.symbol, str(t.entry_time), str(t.exit_time), t.entry_price,
           t.exit_price, t.exit_type, t.pnl_pct) for t in r2.trades]
    assert t1 == t2, '交易明细必须逐行一致'

    # store.compare 必须判定可比
    comp = ExperimentStore(store, read_only=True).compare(id1, id2)
    assert comp['comparable'] is True, '同配置复跑必须被判为可比'
    assert comp['diff']['ret_diff'] == 0
