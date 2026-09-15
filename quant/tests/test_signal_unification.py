"""
信号物理同源 + 无前视真测试 (Phase 3 重写)
============================================
取代两个旧假测试:
  - test_dual_mode_unification.py (0 个 test 函数, 收集期连不存在的 DB)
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

from trading.signal_builder import build_dual_mode_opening_signal
from backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL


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
    sig = inspect.signature(build_dual_mode_opening_signal)
    assert sig.parameters['hold_hours'].default == DUAL_MODE_V20_SIGNAL['hold_hours']
    assert sig.parameters['wick_threshold'].default == DUAL_MODE_V20_SIGNAL['wick_threshold']
    assert sig.parameters['body_threshold'].default == DUAL_MODE_V20_SIGNAL['body_threshold']
    assert sig.parameters['enable_sweep'].default == DUAL_MODE_V20_SIGNAL['enable_sweep']


def test_builder_output_schema():
    """输出契约: signal/sl_price 列存在, signal 取值域 {-1,0,1}, sl 非信号处为 NaN。"""
    df = _mk_ohlcv()
    out = build_dual_mode_opening_signal('TEST', df, **DUAL_MODE_V20_SIGNAL)
    assert out is not None and not out.empty
    assert 'signal' in out.columns and 'sl_price' in out.columns
    assert set(out['signal'].unique()).issubset({-1, 0, 1})
    non_sig = out[out['signal'] == 0]
    assert non_sig['sl_price'].isna().all()


def test_no_lookahead_causality():
    """因果性: 篡改尾部数据, 前部信号必须逐值不变。"""
    df = _mk_ohlcv(days=10)
    base = build_dual_mode_opening_signal('TEST', df, **DUAL_MODE_V20_SIGNAL)
    cut = int(len(df) * 0.7)
    df_t = df.copy()
    for col in ('open', 'high', 'low', 'close'):
        df_t.loc[df_t.index[cut:], col] = df_t.loc[df_t.index[cut:], col] * 1.8
    tamp = build_dual_mode_opening_signal('TEST', df_t, **DUAL_MODE_V20_SIGNAL)
    assert np.array_equal(base['signal'].values[:cut], tamp['signal'].values[:cut])


def test_weekend_bars_no_signal():
    """周六周日不出信号 (signal_builder 铁律)。"""
    df = _mk_ohlcv(days=10)
    out = build_dual_mode_opening_signal('TEST', df, **DUAL_MODE_V20_SIGNAL)
    out['ts_dt'] = pd.to_datetime(out['ts'], format='mixed', utc=True)
    weekend = out[out['ts_dt'].dt.weekday >= 5]
    assert (weekend['signal'] == 0).all()
