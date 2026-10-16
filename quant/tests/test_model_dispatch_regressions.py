"""
quant/tests/test_model_dispatch_regressions.py — 模型分发与回退守卫回归测试
=============================================================================
验证工单 T-BT-20261015-unknown-model-dispatch:
  1. 默认 dual_mode_1h 保持原有突破行为 (含注册表清空下的保底兼容)。
  2. 已注册且支持 compute_signals_df 的模型正常调用，突破函数未被调用。
  3. 非默认未知名称明确报错，且错误信息包含模型名，突破函数未被调用。
  4. 已注册但不支持批量接口 (compute_signals_df) 时明确报错，不偷偷换模型。
  5. 参数错误在短数据提前返回之前被识别并抛出异常。
  6. 测试前后严格隔离注册表状态，零污染全局单例。
"""

import copy
import sys
import os
from unittest.mock import patch
import pytest
import pandas as pd
import numpy as np

# 确保导入路径
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _p in (_ROOT, os.path.join(_ROOT, 'quant')):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from quant.universe import rolling_backtest as rb
try:
    from trading.factor_base import FactorRegistry, BaseFactor
except ImportError:
    from quant.trading.factor_base import FactorRegistry, BaseFactor
from quant.trading.models import AlphaSignal


@pytest.fixture(autouse=True)
def isolate_factor_registry():
    """测试前后严格隔离 FactorRegistry 注册表状态"""
    # 兼顾 trading 与 quant.trading 导入空间
    saved_registries = []
    for mod_name in ('trading.factor_base', 'quant.trading.factor_base'):
        mod = sys.modules.get(mod_name)
        if mod and hasattr(mod, 'FactorRegistry'):
            saved_registries.append((mod.FactorRegistry, copy.copy(mod.FactorRegistry._registry)))

    # 如果都没有被加载，至少备份当前导入的 FactorRegistry
    if not saved_registries:
        saved_registries.append((FactorRegistry, copy.copy(FactorRegistry._registry)))

    try:
        yield
    finally:
        for fr_cls, saved in saved_registries:
            fr_cls._registry.clear()
            fr_cls._registry.update(saved)


def _synth_test_ohlcv(n_bars=300, base_price=100.0):
    """纯内存合成确定性 1H OHLCV 数据 (300 bars)"""
    start = pd.Timestamp('2026-06-01', tz='UTC')
    dates = [start + pd.Timedelta(hours=i) for i in range(n_bars)]
    ts_ms = [int(d.value // 10**6) for d in dates]
    close = np.linspace(base_price, base_price * 1.5, n_bars)
    high = close + 1.0
    low = close - 1.0
    open_ = close - 0.2
    return pd.DataFrame({
        'ts': ts_ms,
        'symbol': 'BTC',
        'open': open_,
        'high': high,
        'low': low,
        'close': close,
        'volume': 1000.0,
    })


class ValidBatchFactor(BaseFactor):
    """测试桩: 实现了有效的批量接口 compute_signals_df"""
    @property
    def name(self) -> str:
        return 'test_valid_batch_factor'

    def compute_signal(self, symbol, ohlcv_df, params=None):
        return None

    def compute_signals_df(self, symbol, ohlcv_df, params=None):
        out = ohlcv_df[['ts', 'symbol', 'open', 'high', 'low', 'close']].copy()
        out['ts'] = pd.to_datetime(out['ts'], utc=True)
        # 全平信号
        out['signal'] = 0
        out['sl_price'] = np.nan
        return out


class NoBatchFactor(BaseFactor):
    """测试桩: 继承 BaseFactor 但未重写 compute_signals_df"""
    @property
    def name(self) -> str:
        return 'test_no_batch_factor'

    def compute_signal(self, symbol, ohlcv_df, params=None):
        return None


def test_unknown_model_raises_value_error_with_name_and_no_breakout_call():
    """非默认未知模型名称明确抛出 ValueError，包含模型名，且突破函数未被调用"""
    df = _synth_test_ohlcv(300)
    start_ms = df['ts'].iloc[220]
    end_ms = df['ts'].iloc[260]

    with patch.object(rb, 'build_breakout_opening_signal') as spy_breakout:
        with pytest.raises(ValueError) as excinfo:
            rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='typo_unknown_alpha')

        # 断言错误信息明确包含模型名
        assert 'typo_unknown_alpha' in str(excinfo.value)
        assert 'FactorRegistry' in str(excinfo.value)
        # 核心防腐断言: 绝对不能调用突破信号函数
        assert spy_breakout.call_count == 0


def test_registered_model_without_batch_interface_raises_value_error():
    """已注册但未重写批量接口 compute_signals_df 的模型明确报错，不偷偷换模型"""
    df = _synth_test_ohlcv(300)
    start_ms = df['ts'].iloc[220]
    end_ms = df['ts'].iloc[260]

    # 1. 测试自带的 template_momentum (未实现批量接口)
    with patch.object(rb, 'build_breakout_opening_signal') as spy_breakout:
        with pytest.raises(ValueError) as excinfo:
            rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='template_momentum')
        assert 'template_momentum' in str(excinfo.value)
        assert 'compute_signals_df' in str(excinfo.value)
        assert spy_breakout.call_count == 0

    # 2. 注册自定义桩 NoBatchFactor，再次断言
    FactorRegistry.register(NoBatchFactor())
    with patch.object(rb, 'build_breakout_opening_signal') as spy_breakout:
        with pytest.raises(ValueError) as excinfo:
            rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='test_no_batch_factor')
        assert 'test_no_batch_factor' in str(excinfo.value)
        assert 'compute_signals_df' in str(excinfo.value)
        assert spy_breakout.call_count == 0


def test_short_data_does_not_mask_invalid_model_parameter():
    """参数错误在短数据提前返回之前必须被识别并抛出异常，不能返回 None"""
    df = _synth_test_ohlcv(10)  # 仅 10 根 bar，远低于正常 24 根回测窗口和 50 根 warmup
    start_ms = df['ts'].iloc[2]
    end_ms = df['ts'].iloc[8]

    # 1. 未知模型在短数据下依然抛出 ValueError
    with patch.object(rb, 'build_breakout_opening_signal') as spy_breakout:
        with pytest.raises(ValueError) as excinfo:
            rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='unregistered_in_short_data')
        assert 'unregistered_in_short_data' in str(excinfo.value)
        assert spy_breakout.call_count == 0

    # 2. 无批量接口模型在短数据下依然抛出 ValueError
    FactorRegistry.register(NoBatchFactor())
    with patch.object(rb, 'build_breakout_opening_signal') as spy_breakout:
        with pytest.raises(ValueError) as excinfo:
            rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='test_no_batch_factor')
        assert 'test_no_batch_factor' in str(excinfo.value)
        assert spy_breakout.call_count == 0


def test_default_dual_mode_1h_retains_breakout_behavior():
    """默认 dual_mode_1h 保持原有突破行为与结果产出"""
    df = _synth_test_ohlcv(300)
    start_ms = df['ts'].iloc[220]
    end_ms = df['ts'].iloc[260]

    with patch.object(rb, 'build_breakout_opening_signal', wraps=rb.build_breakout_opening_signal) as spy_breakout:
        res = rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='dual_mode_1h')
        # 必须调用突破函数
        assert spy_breakout.call_count == 1
        # 返回格式必须与引擎兼容
        assert res is not None
        assert 'stats' in res
        assert 'trades' in res
        assert 'eq' in res

    # 清空注册表时，作为保底模型依然能够正常执行突破回测
    FactorRegistry.clear()
    with patch.object(rb, 'build_breakout_opening_signal', wraps=rb.build_breakout_opening_signal) as spy_breakout:
        res_cleared = rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='dual_mode_1h')
        assert spy_breakout.call_count == 1
        assert res_cleared is not None


def test_registered_batch_factor_is_dispatched_and_breakout_not_called():
    """已注册且支持 compute_signals_df 的自定义模型被正常调用，突破函数未被调用"""
    df = _synth_test_ohlcv(300)
    start_ms = df['ts'].iloc[220]
    end_ms = df['ts'].iloc[260]

    custom = ValidBatchFactor()
    FactorRegistry.register(custom)

    with patch.object(custom, 'compute_signals_df', wraps=custom.compute_signals_df) as spy_custom:
        with patch.object(rb, 'build_breakout_opening_signal') as spy_breakout:
            res = rb.backtest_window('BTC', df, start_ms, end_ms, factor_name='test_valid_batch_factor')
            # 自定义批量接口被调用
            assert spy_custom.call_count == 1
            # 突破函数未被调用
            assert spy_breakout.call_count == 0


def test_run_rolling_backtest_entry_fast_fails_on_invalid_factor():
    """run_rolling_backtest 入口处对非法模型名做防御性快速失败校验"""
    with pytest.raises(ValueError) as excinfo:
        rb.run_rolling_backtest(factor='invalid_factor_for_rolling')
    assert 'invalid_factor_for_rolling' in str(excinfo.value)
