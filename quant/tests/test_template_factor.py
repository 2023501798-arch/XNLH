"""
Unit Tests: Pluggable Factor Standard Template & Workflow
==========================================================
测试范围:
  1. TemplateMomentumFactor 自动注册到 FactorRegistry。
  2. 样板因子的多头突破、空头突破与通道内 FLAT 信号判定。
  3. AlphaEngine 动态挂载新因子并正确吐出 AlphaSignal。
"""

import pytest
import sqlite3
import pandas as pd
from datetime import datetime, timezone, timedelta

import trading.factors
from trading.factor_base import FactorRegistry
from trading.factors.template_factor import TemplateMomentumFactor
from trading.models import Direction
from trading.alpha_engine import AlphaEngine


def _make_dummy_ohlcv(n_bars: int = 60, trend: str = "flat") -> pd.DataFrame:
    """生成测试用 OHLCV 数据"""
    base_time = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
    rows = []
    price = 100.0

    for i in range(n_bars):
        ts = (base_time + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M:%S")
        if trend == "bull" and i >= n_bars - 5:
            price += 5.0
        elif trend == "bear" and i >= n_bars - 5:
            price -= 5.0
        else:
            price += (1.0 if i % 2 == 0 else -1.0)

        rows.append({
            "ts": ts,
            "symbol": "TEST",
            "open": price - 0.5,
            "high": price + 1.0,
            "low": price - 1.0,
            "close": price,
            "volume": 1000.0,
        })
    return pd.DataFrame(rows)


def test_template_factor_registered():
    """测试样板因子自动注册"""
    factor = FactorRegistry.get("template_momentum")
    assert factor is not None
    assert isinstance(factor, TemplateMomentumFactor)
    assert factor.name == "template_momentum"
    assert "template_momentum" in FactorRegistry.list_factors()


def test_template_factor_signal_generation():
    """测试样板因子信号计算: 上穿做多, 下破做空, 震荡 FLAT"""
    factor = FactorRegistry.get("template_momentum")

    # 1. 震荡数据 -> FLAT
    df_flat = _make_dummy_ohlcv(60, trend="flat")
    sig_flat = factor.compute_signal("TEST", df_flat, params={"lookback": 15})
    assert sig_flat is not None
    assert sig_flat.direction == Direction.FLAT
    assert sig_flat.score == 0.0

    # 2. 突破上涨 -> LONG
    df_bull = _make_dummy_ohlcv(60, trend="bull")
    sig_bull = factor.compute_signal("TEST", df_bull, params={"lookback": 15})
    assert sig_bull is not None
    assert sig_bull.direction == Direction.LONG
    assert sig_bull.score > 0.0
    assert sig_bull.sl_price is not None
    assert sig_bull.sl_price < df_bull["close"].iloc[-1]

    # 3. 突破下跌 -> SHORT
    df_bear = _make_dummy_ohlcv(60, trend="bear")
    sig_bear = factor.compute_signal("TEST", df_bear, params={"lookback": 15})
    assert sig_bear is not None
    assert sig_bear.direction == Direction.SHORT
    assert sig_bear.score > 0.0
    assert sig_bear.sl_price is not None
    assert sig_bear.sl_price > df_bear["close"].iloc[-1]


def test_alpha_engine_swapping_factor():
    """测试 AlphaEngine 通过 factor_name 直接装配样板因子"""
    # 创建内存 SQLite 模拟 alpha_os.db
    conn = sqlite3.connect(":memory:")
    conn.execute("""
        CREATE TABLE ohlcv_1h (
            ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL
        )
    """)
    df_bull = _make_dummy_ohlcv(60, trend="bull")
    df_bull.to_sql("ohlcv_1h", conn, if_exists="append", index=False)

    # 实例化 AlphaEngine 并指定 factor_name 为 template_momentum
    engine = AlphaEngine(
        db_path=":memory:",
        factor_name="template_momentum",
        factor_params={"lookback": 15, "atr_multiplier": 1.5},
    )

    signal = engine._compute_signal(conn, "TEST")
    conn.close()

    assert signal is not None
    assert signal.direction == Direction.LONG
    assert signal.alpha_name == "template_momentum"
    assert "Breakout Above HH" in signal.reason
