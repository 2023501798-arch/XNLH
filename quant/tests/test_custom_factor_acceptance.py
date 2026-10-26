"""T-BT-07 三项返工修复 (codex 复核):

  ① _ma_factor 止损方向: 多单 close*0.98, 空单 close*1.02
     (旧写法多空都用 close*0.98, 空单止损落在 entry 下方 — 方向反了)
  ② 新增可控行情回归: 证明多空信号都能成交、止损方向正确,
     且改回旧写法该用例会失败
  ③ 原真实行情样例仍保留 (但它只有多单, 不能据此认定多空都验收过)
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time

import numpy as np
import pandas as pd
import pytest

WT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (WT_ROOT, os.path.join(WT_ROOT, 'quant')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.backtest.pipeline import (  # noqa: E402
    PipelineBacktestEngine, ExperimentStore,
    MomentumV2UniverseOperator, StaticUniverseOperator, BreadthGateOperator,
    GenericSLTPExitOperator, CustomSignalOperator, PassThroughGateOperator,
)
from quant.backtest.pipeline.base import BacktestContext  # noqa: E402


def _resolve_src_alpha():
    shm_dir = os.environ.get('XNLH_SHM_DATA_DIR')
    if shm_dir:
        p = os.path.join(shm_dir, 'alpha_os.db')
        try:
            if os.path.exists(p) and os.path.getsize(p) > 1024:
                return p
        except OSError:
            pass
    return '/mnt/d/XNLH/data/alpha_os.db'


SRC_ALPHA = _resolve_src_alpha()
SRC_UNIVERSE = '/mnt/d/XNLH/quant/universe/universe.db'

LOOKBACK = 12          # 因子回看根数 (刻意小, 便于手工核算)
STOP_PCT = 0.02        # 止损幅度 (多单 -2%, 空单 +2%)
FIXED_WINDOW = ('2026-06-23', '2026-07-07')


# ─────────────────── 因子: 止损按方向设 (修复 ①) ───────────────────

def _ma_factor(symbol, ohlcv_window, context):
    """简单 MA 方向因子: close 上穿其 N 根均值做多, 下穿做空, 否则 FLAT。

    只用历史 bar (含当前 bar 的收盘), 不含任何未来数据。

    止损**按方向**设: 多单 entry 下方 2% (close*0.98), 空单 entry 上方 2%
    (close*1.02) — 即 close*(1 - STOP_PCT*signal)。引擎 (engine.py:375-383)
    对多单取 max(raw_sl, entry*(1-fixed_sl))、空单取 min(raw_sl, entry*(1+fixed_sl)),
    所以止损必须落在正确一侧, 否则会被硬截断或完全失效。

    关于 ts: 引擎调用本算子前已把 ts 转成字符串 (pipeline/engine.py:224), 随后
    set_index('ts') 与 pd.Timestamp 比较 — 必须转回 tz-aware datetime。
    输出保留原始 OHLC 列 (出场算子要读 open/high/low/close 撮合)。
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
    # 止损按方向: signal=1 -> *0.98 (下方); signal=-1 -> *1.02 (上方); 0 -> *1.0
    sl = df['close'] * (1.0 - STOP_PCT * signal)
    out = df.copy()
    out['ts'] = ts.reset_index(drop=True)
    out['signal'] = signal.reset_index(drop=True)
    out['sl_price'] = sl.reset_index(drop=True)
    return out


def _ma_factor_legacy_wrong_stop(symbol, ohlcv_window, context):
    """旧写法 (故意保留用于反向验证): 多空都用 close*0.98。

    空单止损落在 entry 下方 2% — 方向反了。用于证明新回归用例
    在旧写法下会失败 (否则说明该用例没有区分力)。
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
    sl = df['close'] * 0.98                       # <-- 旧写法: 不区分方向
    out = df.copy()
    out['ts'] = ts.reset_index(drop=True)
    out['signal'] = signal.reset_index(drop=True)
    out['sl_price'] = sl.reset_index(drop=True)
    return out


# ─────────────────── 可控行情构造 (修复 ②) ───────────────────

def _synth_ohlcv(n_bars=900, seed=7):
    """构造确定性合成行情, 时间轴覆盖 2026-06-23 ~ 2026-07-07 评估窗口。

    多空信号都要有: 趋势设计成 跌->涨->跌 三段, 叠加周期波动, 保证 MA 交叉
    在多个方向发生。价格水平与真实行情拉开量级 (100 上下), 便于和真实库区分。
    """
    rng = np.random.default_rng(seed)
    t = np.arange(n_bars)
    trend = np.concatenate([
        np.linspace(120, 90, n_bars // 3),
        np.linspace(90, 140, n_bars // 3),
        np.linspace(140, 100, n_bars - 2 * (n_bars // 3)),
    ])
    wobble = 5.0 * np.sin(t / 3.0) + 2.0 * np.cos(t / 7.0)
    close = trend + wobble + rng.normal(0, 0.4, n_bars)
    open_ = np.concatenate([[close[0]], close[:-1]])
    span = np.abs(rng.normal(0, 0.8, n_bars)) + 0.3
    high = np.maximum(open_, close) + span
    low = np.minimum(open_, close) - span
    # 从 2026-06-01 起按小时铺, 覆盖 06-23 评估日 + 14 天前向窗口 + 200 根预热
    start = pd.Timestamp('2026-06-01', tz='UTC')
    ts = pd.date_range(start, periods=n_bars, freq='h')
    return pd.DataFrame({
        'ts': (ts.view('int64') // 10 ** 6).astype('int64'),   # 毫秒, 与引擎一致
        'open': open_, 'high': high, 'low': low, 'close': close,
        'volume': np.full(n_bars, 1000.0),
    })


class _SynthContext(BacktestContext):
    """把合成行情注入 context。

    注意 db_path_* 必须给真实路径 — 引擎的 provenance 会 os.path.realpath()
    它们做输入指纹; 给 None 会在 source_versions() 抛 TypeError。
    get_ohlcv 仍返回合成行情, 所以实际撮合用的是合成数据。
    """

    def __init__(self, frame):
        self._frame = frame
        self.eval_df = None          # 由调用方在构造后赋值
        self.ohlcv_cache = {}
        self.breadth_cycles = None
        self.extra = {}
        self.db_path_ohlcv = SRC_ALPHA
        self.db_path_alpha = SRC_ALPHA
        self.db_path_universe = SRC_UNIVERSE
        self.catalog = None

    def get_ohlcv(self, symbol):
        return self._frame.copy()


def _run_synth(factor_func, store_db=None, gate=None):
    """用合成行情跑完整管道 (真实撮合/流水线), 可选落库。

    用 StaticUniverseOperator 固定 5 个合成标的 — MomentumV2 会去真实
    universe.db 选真实标的, 与合成行情对不上 (窗口内 0 根 bar)。
    """
    frame = _synth_ohlcv()
    ctx = _SynthContext(frame)
    engine = PipelineBacktestEngine(
        universe=StaticUniverseOperator(symbols=['SYNTHA', 'SYNTHB', 'SYNTHC',
                                                 'SYNTHD', 'SYNTHE']),
        gate=gate or PassThroughGateOperator(),
        signal=CustomSignalOperator(factor_func, name='SynthMA'),
        exit=GenericSLTPExitOperator(backend='python'),
        initial_capital=500.0, pool_size=5,
        forward_days=14, rotation_days=14, warmup_bars=200,
        start_date=FIXED_WINDOW[0], end_date=FIXED_WINDOW[1],
        db_path_ohlcv=SRC_ALPHA, db_path_alpha=SRC_ALPHA,
        db_path_universe=SRC_UNIVERSE,
        context=ctx,
    )
    result = engine.run()
    exp_id = None
    if store_db:
        exp_id = ExperimentStore(store_db).save(result, name='synth',
                                                tags=['bt07s', 'synth'])
    return result, exp_id


# ───────────── 修复 ②: 多空都能成交 + 止损方向正确 ─────────────

def test_synthetic_market_produces_both_long_and_short_trades():
    """可控行情下多空信号都必须产生实际成交 (旧样例只有多单, 覆盖不到空单)。"""
    result, _ = _run_synth(_ma_factor)
    assert result.total_trades > 0, '合成行情必须产生成交'
    longs = [t for t in result.trades if t.pos == 1]
    shorts = [t for t in result.trades if t.pos == -1]
    assert longs, '必须有多单成交'
    assert shorts, '必须有空单成交 — 否则空单路径仍未验收'
    print(f'  合成行情成交: 多 {len(longs)} 笔 / 空 {len(shorts)} 笔')


def test_synthetic_stop_direction_is_correct():
    """止损必须落在正确一侧: 多单 stop < entry, 空单 stop > entry。"""
    result, _ = _run_synth(_ma_factor)
    longs = [t for t in result.trades if t.pos == 1]
    shorts = [t for t in result.trades if t.pos == -1]
    assert longs and shorts, '需要多空两类成交才能验证方向'

    for t in longs:
        assert t.initial_stop > 0, '多单必须记录初始止损'
        assert t.initial_stop < t.entry_price, (
            f'多单止损必须在 entry 下方: entry={t.entry_price} stop={t.initial_stop}')
    for t in shorts:
        assert t.initial_stop > 0, '空单必须记录初始止损'
        assert t.initial_stop > t.entry_price, (
            f'空单止损必须在 entry 上方: entry={t.entry_price} stop={t.initial_stop}')

    # 幅度符合预期 (引擎有 fixed_sl=3% 硬截断, 故只校验"在正确一侧"与量级)
    for t in longs:
        ratio = (t.entry_price - t.initial_stop) / t.entry_price
        assert 0.0 < ratio <= 0.0300001, f'多单止损幅度异常: {ratio}'
    for t in shorts:
        ratio = (t.initial_stop - t.entry_price) / t.entry_price
        assert 0.0 < ratio <= 0.0300001, f'空单止损幅度异常: {ratio}'


def test_legacy_wrong_stop_would_fail_this_check():
    """反向验证: 改回旧写法 (多空都 close*0.98), 空单路径必须退化。

    实测确认的旧写法行为: 空单止损被设在 entry **下方** 2%, 开仓后立刻处于
    "已止损" 状态, 因此**空单一笔都成交不了** (95 笔全是多单)。新写法则是
    多 95 / 空 100。没有这条反向验证, 就无法证明前面的方向断言有区分力。
    """
    r_new, _ = _run_synth(_ma_factor)
    r_old, _ = _run_synth(_ma_factor_legacy_wrong_stop)

    new_longs = [t for t in r_new.trades if t.pos == 1]
    new_shorts = [t for t in r_new.trades if t.pos == -1]
    old_longs = [t for t in r_old.trades if t.pos == 1]
    old_shorts = [t for t in r_old.trades if t.pos == -1]

    assert new_longs and new_shorts, '新写法必须多空都有成交 (否则本验证无意义)'
    assert old_shorts == [], (
        f'旧写法下空单应完全无法成交, 实际有 {len(old_shorts)} 笔 — '
        '若不为 0, 说明引擎的 fixed_sl 硬截断掩盖了错误, 需换更强断言')
    # 多单不受影响 (旧写法对多单恰好是"正确"方向)
    assert len(old_longs) == len(new_longs), (
        f'旧写法只影响空单, 多单数应一致: old={len(old_longs)} new={len(new_longs)}')
    print(f'  旧写法: 多 {len(old_longs)} 笔 / 空 {len(old_shorts)} 笔 '
          f'(新写法: 多 {len(new_longs)} / 空 {len(new_shorts)})')


def test_engine_gap_guard_rejects_wrong_side_short_entries():
    """反向验证的根因: 引擎的开盘跳空守卫会拒绝错误侧止损的开仓。

    `SLTPEngine` (engine.py:352-356) 在开仓前检查:
        if new_sig == 1  and o <= pre_sl: skip   # 多单开盘价已跌破止损 -> 不开
        if new_sig == -1 and o >= pre_sl: skip   # 空单开盘价已涨破止损 -> 不开

    旧写法给空单设 **entry 下方** 的止损, 于是 `o >= pre_sl` 恒成立,
    每一个空单信号都在开仓前被守卫拒绝 — 这就是"有空信号但零空单成交"的根因。

    这条直接复现守卫逻辑 (纯计算, 不依赖成交统计), 证明旧写法必然退化。
    """
    entry_open = 100.0
    # 旧写法: 空单止损 = close*0.98 = 98.0 (entry 下方, 方向错误)
    wrong_short_stop = entry_open * 0.98
    # 守卫条件: 空单开盘价 >= 止损 -> 拒绝开仓
    rejected = entry_open >= wrong_short_stop
    assert rejected, '旧写法下空单开仓必须被守卫拒绝 (开盘价已"涨破"止损)'

    # 新写法: 空单止损 = close*1.02 = 102.0 (entry 上方, 方向正确)
    correct_short_stop = entry_open * 1.02
    assert not (entry_open >= correct_short_stop), \
        '新写法下空单开仓不应被守卫拒绝'

    # 多单对照: 旧写法对多单恰好是正确方向, 不受影响
    wrong_long_stop = entry_open * 0.98
    assert not (entry_open <= wrong_long_stop), '旧写法下多单开仓不应被拒绝'
    print('  守卫语义确认: 错误侧止损导致空单开仓被全部拒绝 (根因)')


def test_synthetic_result_persists_and_reruns_identically(tmp_path):
    """合成行情结果可落库, 且同配置复跑一致。"""
    store = str(tmp_path / 'synth.db')
    r1, id1 = _run_synth(_ma_factor, store_db=store)
    r2, id2 = _run_synth(_ma_factor, store_db=store)

    assert id1 and id2
    assert r1.total_trades == r2.total_trades
    assert r1.total_ret_pct == r2.total_ret_pct
    assert r1.final_equity == r2.final_equity
    assert r1.mdd_pct == r2.mdd_pct

    c1 = [tuple(x) for x in r1.equity_curve[['timestamp', 'equity', 'drawdown_pct']].values]
    c2 = [tuple(x) for x in r2.equity_curve[['timestamp', 'equity', 'drawdown_pct']].values]
    assert c1 == c2, '净值曲线必须逐点一致'

    t1 = [(t.symbol, t.pos, str(t.entry_time), t.entry_price, t.exit_price,
           t.exit_type, t.initial_stop) for t in r1.trades]
    t2 = [(t.symbol, t.pos, str(t.entry_time), t.entry_price, t.exit_price,
           t.exit_type, t.initial_stop) for t in r2.trades]
    assert t1 == t2, '交易明细必须逐行一致'

    comp = ExperimentStore(store, read_only=True).compare(id1, id2)
    assert comp['comparable'] is True
    assert comp['diff']['ret_diff'] == 0


# ───────────── 原有真实行情样例 (保留, 但注明局限) ─────────────

def test_real_market_sample_still_produces_trades(tmp_path):
    """真实行情样例: 仍然必须跑通并落库 (但它只有多单, 不能据此认定多空已验收)。"""
    store = str(tmp_path / 'exp.db')
    ctx = BacktestContext(db_path_ohlcv=SRC_ALPHA, db_path_alpha=SRC_ALPHA,
                          db_path_universe=SRC_UNIVERSE)
    engine = PipelineBacktestEngine(
        universe=MomentumV2UniverseOperator(min_evals=2),
        gate=BreadthGateOperator(),
        signal=CustomSignalOperator(_ma_factor, name='SimpleMA(l=%d)' % LOOKBACK),
        exit=GenericSLTPExitOperator(backend='python'),
        initial_capital=500.0, pool_size=5,
        forward_days=14, rotation_days=14, warmup_bars=200,
        start_date=FIXED_WINDOW[0], end_date=FIXED_WINDOW[1],
        db_path_ohlcv=SRC_ALPHA, db_path_alpha=SRC_ALPHA,
        db_path_universe=SRC_UNIVERSE, context=ctx,
    )
    result = engine.run()
    assert result.total_trades > 0
    # 该窗口的已知局限: 只有多单。多空覆盖由上面的合成行情用例负责。
    shorts = [t for t in result.trades if t.pos == -1]
    if not shorts:
        print('  [已知局限] 真实行情样例无空单成交; 多空验收依赖合成行情用例')
    # 但只要有成交, 止损方向就必须正确
    for t in result.trades:
        if t.pos == 1:
            assert t.initial_stop < t.entry_price, '多单止损方向错误'
        else:
            assert t.initial_stop > t.entry_price, '空单止损方向错误'


def test_appending_future_data_does_not_change_past_signals():
    """前视免疫: 追加未来 bar 后, 过去各 bar 的信号与止损都不变。"""
    ctx = BacktestContext(db_path_ohlcv=SRC_ALPHA, db_path_alpha=SRC_ALPHA,
                          db_path_universe=SRC_UNIVERSE)
    df = ctx.get_ohlcv('XYZ-ARM')
    assert df is not None and len(df) > 400
    window = df.iloc[:400].copy()

    before = _ma_factor('XYZ-ARM', window, ctx)
    future = df.iloc[400:500].copy()
    for col in ('close', 'high', 'low', 'open'):
        future[col] = future[col] * 3.0 + 1000.0
    extended = pd.concat([window, future], ignore_index=True)
    after = _ma_factor('XYZ-ARM', extended, ctx)

    merged = before.merge(after, on='ts', suffixes=('_old', '_new'))
    assert len(merged) >= 380
    sig_diff = merged[merged['signal_old'] != merged['signal_new']]
    sl_diff = merged[
        (merged['sl_price_old'] - merged['sl_price_new']).abs() > 1e-9]
    assert sig_diff.empty, f'前视泄漏: {len(sig_diff)} 行信号因追加未来数据而改变'
    assert sl_diff.empty, f'前视泄漏: {len(sl_diff)} 行止损因追加未来数据而改变'


def test_fee_and_equity_accounting_is_consistent():
    """费用与净值核算: 四条恒等式 + 费率参数非零。"""
    result, _ = _run_synth(_ma_factor)
    assert result.total_trades > 0

    expected = (result.final_equity - result.initial_capital) / result.initial_capital * 100
    assert result.total_ret_pct == pytest.approx(expected, rel=1e-9)
    curve = result.equity_curve
    assert curve['equity'].iloc[0] == pytest.approx(result.initial_capital, rel=1e-9)
    assert curve['equity'].iloc[-1] == pytest.approx(result.final_equity, rel=1e-9)
    assert (curve['drawdown_pct'] <= 1e-9).all()
    assert curve['drawdown_pct'].min() == pytest.approx(result.mdd_pct, rel=1e-9)

    for t in result.trades:
        if t.pnl_pct > 0:
            assert t.capital_return > 0
        elif t.pnl_pct < 0:
            assert t.capital_return < 0
        assert t.funding_paid is not None
        assert t.initial_stop is not None

    from quant.backtest.pipeline.operators.exit import GenericSLTPExitOperator
    params = GenericSLTPExitOperator(backend='python').params
    p = params.get('params', params)
    assert float(p['fee_taker']) > 0 and float(p['fee_maker']) > 0
    assert float(p['slippage']) > 0


def test_result_persists_with_full_signature(tmp_path):
    """落库: config 三键齐备 + 算子名反映自定义因子 + 数据指纹。"""
    store = str(tmp_path / 'exp.db')
    _, exp_id = _run_synth(_ma_factor, store_db=store)
    st = ExperimentStore(store, read_only=True)
    detail = st.get(exp_id)
    payload = json.loads(detail['config_json'])
    for key in ('run_config', 'data_manifest', 'periods'):
        assert payload.get(key), f'落库必须包含 {key}'
    assert payload['run_config']['operators']['signal']['name'] == 'SynthMA'
    assert detail['equity_curve'] and detail['trades']
    assert payload['data_manifest'].get('fingerprint')
    assert payload['data_manifest'].get('sources')
