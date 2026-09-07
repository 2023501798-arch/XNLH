"""
Unit Tests for Pluggable Factor Architecture (极简热插拔因子架构单元测试)
====================================================================
验证:
  1. BaseFactor / FactorRegistry 动态注册与获取机制
  2. DualModeFactor 与历史 build_dual_mode_opening_signal 信号 100% 同源物理对齐
  3. 新增自定义因子即插即用（装上即生效，无需修改任何引擎代码）
  4. AlphaEngine 对 FactorRegistry 的无缝托管与优雅回退
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timezone, timedelta

from trading.models import AlphaSignal, Direction
from trading.factor_base import BaseFactor, FactorRegistry
from trading.factors.dual_mode import DualModeFactor
from trading.alpha_engine import AlphaEngine


class DummyTrendFactor(BaseFactor):
    """测试用极简趋势因子 (50行代码验证即插即用)"""

    @property
    def name(self) -> str:
        return 'dummy_trend_test'

    @property
    def min_history_bars(self) -> int:
        return 10

    def compute_signal(self, symbol, ohlcv_df, params=None):
        if len(ohlcv_df) < self.min_history_bars:
            return None
        # 简单均线策略: 最新收盘价 > 前 5 根均线即开多
        ma5 = ohlcv_df['close'].iloc[-5:].mean()
        latest = ohlcv_df.iloc[-1]
        direction = Direction.LONG if latest['close'] > ma5 else Direction.SHORT
        return AlphaSignal(
            symbol=symbol,
            direction=direction,
            score=1.0,
            confidence=0.9,
            reason=f'dummy_ma5_test bar={latest["ts"]}',
            alpha_name=self.name,
            timestamp=datetime.now(timezone.utc),
            sl_price=float(latest['close'] * 0.98),
        )


def _make_mock_ohlcv(symbol='BTC', num_bars=100, base_price=100.0):
    start = datetime.now(timezone.utc) - timedelta(hours=num_bars + 1)
    dates = [start + timedelta(hours=i) for i in range(num_bars)]
    closes = [base_price + i * 0.5 for i in range(num_bars)]
    highs = [c + 1.0 for c in closes]
    lows = [c - 1.0 for c in closes]
    opens = [c - 0.2 for c in closes]
    return pd.DataFrame({
        'ts': dates,
        'symbol': symbol,
        'open': opens,
        'high': highs,
        'low': lows,
        'close': closes,
    })


def test_factor_registry_lifecycle():
    saved = dict(FactorRegistry._registry)
    try:
        FactorRegistry.clear()
        assert FactorRegistry.list_factors() == []

        dual = DualModeFactor()
        FactorRegistry.register(dual)
        assert 'dual_mode_1h' in FactorRegistry.list_factors()
        assert FactorRegistry.get('dual_mode_1h') is dual
        assert FactorRegistry.get('non_existent') is None
    finally:
        FactorRegistry._registry.update(saved)


def test_custom_factor_plug_and_play():
    """测试新增因子热插拔：无需碰触引擎，注册即生效"""
    custom = DummyTrendFactor()
    FactorRegistry.register(custom)

    assert FactorRegistry.get('dummy_trend_test') is custom

    # 准备测试数据
    df = _make_mock_ohlcv('SOL', num_bars=50, base_price=150.0)
    sig = custom.compute_signal('SOL', df)
    assert sig is not None
    assert sig.symbol == 'SOL'
    assert sig.alpha_name == 'dummy_trend_test'
    assert sig.direction == Direction.LONG
    assert sig.sl_price == pytest.approx(df['close'].iloc[-1] * 0.98)


def test_dual_mode_factor_min_bars_guard():
    dual = DualModeFactor()
    short_df = _make_mock_ohlcv('NVDA', num_bars=20)
    # 少于 72 根应当优雅拒签
    sig = dual.compute_signal('NVDA', short_df)
    assert sig is None


def test_alpha_engine_delegates_to_registered_factor(tmp_path):
    """验证 AlphaEngine 优先委托 FactorRegistry 并且支持自定义因子"""
    import sqlite3
    db_file = tmp_path / "test_alpha.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute('''
        CREATE TABLE ohlcv_1h (
            ts TIMESTAMP, symbol TEXT, open REAL, high REAL, low REAL, close REAL
        )
    ''')
    df = _make_mock_ohlcv('AAPL', num_bars=50, base_price=220.0)
    df.to_sql('ohlcv_1h', conn, if_exists='append', index=False)
    conn.close()

    # 注册自定义测试因子
    FactorRegistry.register(DummyTrendFactor())

    engine = AlphaEngine(db_path=str(db_file), factor_name='dummy_trend_test')
    assert engine.factor_name == 'dummy_trend_test'
    signals = engine.generate_signals(['AAPL'])
    assert len(signals) == 1
    assert signals[0].alpha_name == 'dummy_trend_test'
    assert signals[0].symbol == 'AAPL'
    assert signals[0].direction == Direction.LONG


def test_dual_mode_factor_identical_to_legacy(tmp_path):
    """验证 DualModeFactor 计算结果与原始 AlphaEngine 逐字段 100% 物理同源"""
    import sqlite3
    db_file = tmp_path / "parity.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute('''
        CREATE TABLE ohlcv_1h (
            ts TIMESTAMP, symbol TEXT, open REAL, high REAL, low REAL, close REAL
        )
    ''')
    df = _make_mock_ohlcv('NVDA', num_bars=150, base_price=120.0)
    df.to_sql('ohlcv_1h', conn, if_exists='append', index=False)
    conn.close()

    # 1. 强制走注册表 DualModeFactor
    engine_factor = AlphaEngine(db_path=str(db_file), factor_name='dual_mode_1h')
    sig_factor = engine_factor.generate_signals(['NVDA'])

    # 2. 移除注册表走 legacy fallback
    old_factor = FactorRegistry._registry.pop('dual_mode_1h', None)
    try:
        engine_legacy = AlphaEngine(db_path=str(db_file), factor_name='dual_mode_1h')
        sig_legacy = engine_legacy.generate_signals(['NVDA'])
    finally:
        if old_factor:
            FactorRegistry.register(old_factor)

    if not sig_factor:
        assert not sig_legacy
    else:
        assert sig_legacy
        sf = sig_factor[0]
        sl = sig_legacy[0]
        assert sf.direction == sl.direction
        assert sf.score == sl.score
        assert sf.confidence == sl.confidence
        assert sf.sl_price == sl.sl_price
        assert sf.timestamp == sl.timestamp
