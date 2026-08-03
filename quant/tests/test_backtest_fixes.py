# -*- coding: utf-8 -*-
"""
回测系统 v1.2 修复守护测试
============================
覆盖 B0-1/B0-2/B0-3/B1-1/B1-2/B4-1/B5-3/B6-1 等修复项,
防止未来回归到旧版乐观偏差口径。仅使用合成数据, 不触碰真实 DB。

运行: pytest tests/test_backtest_fixes.py -v
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = str(Path(__file__).resolve().parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backtest.engine import SLTPEngine, check_signal_causality
from backtest.portfolio_engine import PortfolioBacktestEngine


# ────────────────────────────────────────────────────────────
#  合成数据 fixture
# ────────────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def synth_df():
    rng = np.random.default_rng(7)
    n = 500
    idx = pd.date_range('2025-01-01', periods=n, freq='6h', tz='UTC')
    close = 100 * np.cumprod(1 + rng.normal(0.001, 0.02, n))
    o = np.roll(close, 1); o[0] = close[0]
    h = np.maximum(o, close) * (1 + np.abs(rng.normal(0, 0.008, n)))
    l = np.minimum(o, close) * (1 - np.abs(rng.normal(0, 0.008, n)))
    return pd.DataFrame({'open': o, 'high': h, 'low': l, 'close': close}, index=idx)


@pytest.fixture(scope='module')
def synth_signal(synth_df):
    sig = pd.Series(0, index=synth_df.index, dtype=int)
    sig.iloc[10::40] = 1
    sig.iloc[30::40] = -1
    return sig


def make_v12_engine(**kw):
    params = dict(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, pos_size=0.33,
                  fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
                  max_hold_hours=24, bar_hours=6, funding_rate_per_8h=0.0001,
                  stop_slippage_mult=3.0, bars_per_year=1460)
    params.update(kw)
    return SLTPEngine(**params)


# ────────────────────────────────────────────────────────────
#  B0-1: max_hold 时间单位对齐
# ────────────────────────────────────────────────────────────

def test_b01_max_hold_hours_conversion():
    eng = make_v12_engine(max_hold_hours=24, bar_hours=6)
    assert eng.max_hold == 4  # 24h / 6h = 4 根 bar (与实盘 timeout_hours=24 一致)


def test_b01_timeout_respects_hours(synth_df, synth_signal):
    eng = make_v12_engine(trailing_sl=0, fixed_sl=0, take_profit=0, max_hold_hours=24)
    _, trades, _ = eng.run(synth_df, synth_signal)
    timeouts = [t for t in trades if t['exit_type'] == 'timeout']
    assert all(t['bars_held'] <= 4 for t in timeouts)


# ────────────────────────────────────────────────────────────
#  B0-2: Taker/Maker 分腿费率
# ────────────────────────────────────────────────────────────

def test_b02_fees_split_by_exit_type(synth_df, synth_signal):
    eng = make_v12_engine()
    _, trades, _ = eng.run(synth_df, synth_signal)
    assert trades, 'no trades generated'
    for t in trades:
        if t['exit_type'].startswith('take_profit'):
            assert abs(t['fee_total'] - 0.0007) < 1e-12  # taker + maker
        else:
            assert abs(t['fee_total'] - 0.0010) < 1e-12  # taker + taker


def test_b02_backward_compat_flat_fee(synth_df, synth_signal):
    """旧版签名 (fee=) 必须保持 2*fee 行为, 不破坏 40+ 依赖脚本。"""
    eng = SLTPEngine(fixed_sl=0.04, trailing_sl=0.02, take_profit=0.08,
                     pos_size=0.40, fee=0.0005, max_hold=24)
    assert eng.max_hold == 24
    _, trades, _ = eng.run(synth_df, synth_signal)
    assert all(abs(t['fee_total'] - 0.001) < 1e-12 for t in trades)


# ────────────────────────────────────────────────────────────
#  B0-3: 资金费率
# ────────────────────────────────────────────────────────────

def test_b03_funding_charged(synth_df, synth_signal):
    eng = make_v12_engine()
    _, trades, _ = eng.run(synth_df, synth_signal)
    funded = [t for t in trades if t['funding_paid'] > 0]
    assert len(funded) > 0
    assert all('funding_paid' in t for t in trades)


def test_b03_funding_boundary_count():
    eng = make_v12_engine()
    assert eng._funding_count(pd.Timestamp('2025-01-01 06:00', tz='UTC')) == 1  # 含 08:00
    assert eng._funding_count(pd.Timestamp('2025-01-01 18:00', tz='UTC')) == 1  # 含次日 00:00
    assert eng._funding_count(pd.Timestamp('2025-01-01 00:00', tz='UTC')) == 0


# ────────────────────────────────────────────────────────────
#  B1-1: 信号源物理同源 (实盘 build_signal 因果性)
# ────────────────────────────────────────────────────────────

def test_b11_live_signal_builder_is_causal():
    """实盘唯一信号函数必须通过因果性探针 (防止未来改动引入前视)。"""
    from trading.signal_builder import build_signal

    rng = np.random.default_rng(3)
    n = 400
    idx = pd.date_range('2025-01-01', periods=n, freq='1h', tz='UTC')
    close = 100 * np.cumprod(1 + rng.normal(0, 0.01, n))
    ohlcv = pd.DataFrame({
        'ts': idx, 'symbol': 'BTC',
        'open': close, 'high': close * 1.005, 'low': close * 0.995, 'close': close,
    })
    oi = pd.DataFrame({
        'ts': idx, 'symbol': 'BTC',
        'oi_value': 1000 * np.cumprod(1 + rng.normal(0, 0.02, n)),
    })

    # 篡改尾部数据重建信号, 前部信号必须不变
    cut = int(n * 0.9)
    d6_base = build_signal('BTC', ohlcv, oi, 24, 20)

    ohlcv_t = ohlcv.copy()
    oi_t = oi.copy()
    for col in ('open', 'high', 'low', 'close'):
        ohlcv_t.iloc[cut:, ohlcv_t.columns.get_loc(col)] = ohlcv_t[col].iloc[cut:].values * 1.5
    oi_t.iloc[cut:, oi_t.columns.get_loc('oi_value')] = oi_t['oi_value'].iloc[cut:].values * 2.0
    d6_t = build_signal('BTC', ohlcv_t, oi_t, 24, 20)

    m = min(len(d6_base), len(d6_t))
    # 篡改点之前的 6H bar 信号必须完全一致 (留 1 根缓冲给 resample 边界)
    safe = d6_base.index < ohlcv_t['ts'].iloc[cut] - pd.Timedelta(hours=6)
    a = d6_base.loc[safe, 'signal']
    b = d6_t.loc[safe, 'signal']
    assert a.equals(b), 'live build_signal 出现前视行为!'


# ────────────────────────────────────────────────────────────
#  B1-2: 因果性探针自身有效性
# ────────────────────────────────────────────────────────────

def test_b12_causality_probe(synth_df):
    def causal(d):
        ma = d['close'].rolling(20).mean()
        s = pd.Series(0, index=d.index)
        s[ma > d['close']] = 1
        return s

    def leaky(d):
        thr = d['close'].mean()  # 全样本均值 = 前视
        s = pd.Series(0, index=d.index)
        s[d['close'] > thr] = 1
        return s

    assert check_signal_causality(causal, synth_df) is True
    assert check_signal_causality(leaky, synth_df) is False


# ────────────────────────────────────────────────────────────
#  B4-1: 止损腿滑点放大
# ────────────────────────────────────────────────────────────

def test_b41_stop_slippage_amplified():
    eng = make_v12_engine(slippage=0.0005, stop_slippage_mult=3.0)
    assert abs(eng.slippage * eng.stop_slippage_mult - 0.0015) < 1e-12


# ────────────────────────────────────────────────────────────
#  B5-3/B7-1: 盯市权益 + 真双轨对账
# ────────────────────────────────────────────────────────────

def test_b53_dual_ledger_converges(synth_df, synth_signal):
    eng = make_v12_engine()
    stats, trades, eq = eng.run(synth_df, synth_signal)
    assert stats['discrepancy'] < 0.5, f"双轨偏差 {stats['discrepancy']}% 超容忍度"


def test_b71_m2m_equity_captures_intratrade_drawdown():
    """构造一笔中途大幅回撤最终盈利的交易: 盯市 MDD 必须体现回撤。"""
    idx = pd.date_range('2025-01-01', periods=10, freq='6h', tz='UTC')
    close = [100, 101, 90, 92, 105, 106, 107, 108, 109, 110]
    o = [100, 100.5, 100.8, 90.5, 92.5, 105.2, 106.2, 107.2, 108.2, 109.2]
    df = pd.DataFrame({
        'open': o,
        'high': [max(a, b) + 0.3 for a, b in zip(o, close)],
        'low': [min(a, b) - 0.3 for a, b in zip(o, close)],
        'close': close,
    }, index=idx)
    sig = pd.Series(0, index=idx, dtype=int)
    sig.iloc[0:5] = 1  # 持仓跨越回撤段: bar1 开盘做多, 中途跌至 90 (约 -10%), 最终回升
    eng = SLTPEngine(fixed_sl=0.5, trailing_sl=0, take_profit=0, pos_size=1.0,
                     fee_taker=0, fee_maker=0, slippage=0, max_hold=0)
    stats, trades, eq = eng.run(df, sig)
    assert stats['MDD%'] < -5, f"盯市曲线未捕捉持仓内回撤: MDD={stats['MDD%']}%"


# ────────────────────────────────────────────────────────────
#  B6-1/B6-2: 组合引擎 + kill switch
# ────────────────────────────────────────────────────────────

def test_b61_portfolio_engine_runs():
    rng = np.random.default_rng(1)
    n = 400
    idx = pd.date_range('2025-01-01', periods=n, freq='6h', tz='UTC')
    frames = {}
    for i, sym in enumerate(['BTC', 'HYPE', 'ZEC']):
        close = 100 * np.cumprod(1 + rng.normal(0.0005, 0.02, n))
        o = np.roll(close, 1); o[0] = close[0]
        h = np.maximum(o, close) * (1 + np.abs(rng.normal(0, 0.008, n)))
        l = np.minimum(o, close) * (1 - np.abs(rng.normal(0, 0.008, n)))
        sig = pd.Series(0, index=idx, dtype=int)
        sig.iloc[(5 + i)::30] = 1
        frames[sym] = pd.DataFrame({'open': o, 'high': h, 'low': l,
                                    'close': close, 'signal': sig}, index=idx)

    eng = PortfolioBacktestEngine(weights={'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366})
    res = eng.run(frames)
    assert res['stats'].get('Trades', 0) > 0
    assert len(res['equity']) == n
    assert 'kill_switch' in res
    # 权益有限性检查 (无记账爆炸)
    assert 0.1 < res['equity'].iloc[-1] / eng.initial_capital < 10


def test_b62_kill_switch_triggers_on_deep_drawdown():
    """构造必亏场景: 持续下跌中反复做多 → 熔断必须触发。"""
    n = 200
    idx = pd.date_range('2025-01-01', periods=n, freq='6h', tz='UTC')
    close = 100 * np.cumprod(1 + np.full(n, -0.01))
    o = np.roll(close, 1) / (1 + np.full(n, -0.01)); o[0] = 100
    frames = {}
    for sym in ['BTC', 'HYPE', 'ZEC']:
        sig = pd.Series(1, index=idx, dtype=int)  # 一直做多
        frames[sym] = pd.DataFrame({
            'open': o, 'high': np.maximum(o, close) + 0.1,
            'low': np.minimum(o, close) - 0.1, 'close': close, 'signal': sig,
        }, index=idx)

    eng = PortfolioBacktestEngine(weights={'BTC': 0.30, 'HYPE': 0.334, 'ZEC': 0.366},
                                  fixed_sl=0.5, trailing_sl=0, take_profit=0,
                                  max_hold_hours=24)
    res = eng.run(frames)
    assert res['kill_switch']['triggers'] > 0, '熔断未触发'
    assert res['kill_switch']['halted_bars'] > 0
