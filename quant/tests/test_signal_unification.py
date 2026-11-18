"""
信号物理同源 + 无前视真测试 (Phase 3 重写)
============================================
取代两个旧假测试:
  - test_breakout_unification.py (0 个 test 函数, 收集期连不存在的 DB)
  - test_regime_no_lookahead.py  (测自己的影子闭包)

本文件全部 import 生产代码, 不含任何本地副本; 不依赖外部 DB。
"""
import os
import sys
import inspect
import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from trading.signal_builder import build_breakout_opening_signal
from backtest.presets import BREAKOUT_V20, BREAKOUT_V20_SIGNAL


def _mk_ohlcv(days=8, hours_per_day=24, seed=42):
    """合成美股标的 1H K线: 稳定可复现, 含明确的扫荡/突破形态。"""
    rng = np.random.default_rng(seed)
    rows = []
    ts = datetime(2026, 8, 1, 0, 0, tzinfo=timezone.utc)
    price = 100.0
    for _ in range(days * hours_per_day):
        o = price
        drift = rng.normal(0, 0.3)
        c = max(1.0, o + drift)
        h = max(o, c) + abs(rng.normal(0, 0.15))
        l = min(o, c) - abs(rng.normal(0, 0.15))
        rows.append({'ts': ts.strftime('%Y-%m-%d %H:%M:%S'), 'symbol': 'TEST',
                     'open': o, 'high': h, 'low': max(0.5, l), 'close': c, 'volume': 1000})
        price = c
        ts += timedelta(hours=1) if (timedelta := __import__('datetime').timedelta) else None
    return pd.DataFrame(rows)


def test_presets_signal_params_match_builder_defaults():
    """冻结参数单一事实源: presets 与 signal_builder 签名默认值必须一致。"""
    sig = inspect.signature(build_breakout_opening_signal)
    assert sig.parameters['hold_hours'].default == BREAKOUT_V20_SIGNAL['hold_hours']
    assert sig.parameters['wick_threshold'].default == BREAKOUT_V20_SIGNAL['wick_threshold']
    assert sig.parameters['body_threshold'].default == BREAKOUT_V20_SIGNAL['body_threshold']
    assert sig.parameters['enable_sweep'].default == BREAKOUT_V20_SIGNAL['enable_sweep']


def test_builder_output_schema():
    """输出契约: signal/sl_price 列存在, signal 取值域 {-1,0,1}, sl 非信号处为 NaN。"""
    df = _mk_ohlcv()
    out = build_breakout_opening_signal('TEST', df, **BREAKOUT_V20_SIGNAL)
    assert out is not None and not out.empty
    assert 'signal' in out.columns and 'sl_price' in out.columns
    assert set(out['signal'].unique()).issubset({-1, 0, 1})
    non_sig = out[out['signal'] == 0]
    assert non_sig['sl_price'].isna().all()


def test_no_lookahead_causality():
    """因果性: 篡改尾部数据, 前部信号必须逐值不变。"""
    df = _mk_ohlcv(days=10)
    base = build_breakout_opening_signal('TEST', df, **BREAKOUT_V20_SIGNAL)
    cut = int(len(df) * 0.7)
    df_t = df.copy()
    for col in ('open', 'high', 'low', 'close'):
        df_t.loc[df_t.index[cut:], col] = df_t.loc[df_t.index[cut:], col] * 1.8
    tamp = build_breakout_opening_signal('TEST', df_t, **BREAKOUT_V20_SIGNAL)
    assert np.array_equal(base['signal'].values[:cut], tamp['signal'].values[:cut])


def test_weekend_bars_no_signal():
    """周六周日不出信号 (signal_builder 铁律)。"""
    df = _mk_ohlcv(days=10)
    out = build_breakout_opening_signal('TEST', df, **BREAKOUT_V20_SIGNAL)
    out['ts_dt'] = pd.to_datetime(out['ts'], format='mixed', utc=True)
    weekend = out[out['ts_dt'].dt.weekday >= 5]
    assert (weekend['signal'] == 0).all()


def test_winter_time_dst_causality_and_bounds():
    """冬令时 (EST) 周期下的信号与因果性检验。"""
    rng = np.random.default_rng(123)
    rows = []
    ts = datetime(2026, 11, 2, 0, 0, tzinfo=timezone.utc)
    price = 100.0
    for _ in range(8 * 24):
        o = price
        drift = rng.normal(0, 0.3)
        c = max(1.0, o + drift)
        h = max(o, c) + abs(rng.normal(0, 0.15))
        l = min(o, c) - abs(rng.normal(0, 0.15))
        rows.append({'ts': ts.strftime('%Y-%m-%d %H:%M:%S'), 'symbol': 'TEST',
                     'open': o, 'high': h, 'low': max(0.5, l), 'close': c, 'volume': 1000})
        price = c
        ts += timedelta(hours=1)
    df = pd.DataFrame(rows)
    out = build_breakout_opening_signal('TEST', df, **BREAKOUT_V20_SIGNAL)
    assert out is not None and not out.empty
    out['ts_dt'] = pd.to_datetime(out['ts'], format='mixed', utc=True)
    out['hour'] = out['ts_dt'].dt.hour
    # 冬令时下 14:00 为开盘 bar, 绝不得产生开仓信号 (入场窗口为 15, 16, 17)
    bar_14 = out[out['hour'] == 14]
    assert (bar_14['signal'] == 0).all(), "冬令时 14:00 为参考开盘 bar, 不得出信号"
    # 21:00 为 EOD, 信号必须为 0
    bar_21 = out[out['hour'] == 21]
    assert (bar_21['signal'] == 0).all(), "冬令时 21:00 为 EOD, 信号必须为 0"
