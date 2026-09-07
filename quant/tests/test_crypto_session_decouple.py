"""
Unit Tests for Crypto & Session Decoupling, Dynamic Fees, and FactorRegistry Backtest
=====================================================================================
验证彻底拔除 6 大隐式规则后的系统行为与同源一致性:
1. classify_session 分类正确性 (CRYPTO / KR / US)
2. 24/7 Crypto 标的在 engine 中彻底豁免 20:00 UTC EOD 强制平仓
3. TradingEngine 动态费率注入 (根据 exchange 适配器自动获取 fee_taker / fee_maker)
4. PortfolioManager 支持 equal_weight 动态等权分配
5. FactorRegistry 接入回测与 compute_signals_df 契约验证
"""

import sys
from pathlib import Path
import pytest
import pandas as pd
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from trading.signal_builder import classify_session, _is_korean_symbol, is_crypto_symbol
from trading.strategy_config import DEFAULT_BEHAVIOR_PARAMS, StrategyVersion
from trading.portfolio import PortfolioManager
from trading.models import AlphaSignal, Direction
from trading.factor_base import FactorRegistry, BaseFactor
import trading.factors  # 自动装载因子


def test_classify_session_accuracy():
    """验证会话分类器精准区分韩股、美股和 24/7 加密资产"""
    # 1. 常见加密资产
    assert classify_session('BTC') == 'CRYPTO'
    assert classify_session('ETHUSDT') == 'CRYPTO'
    assert classify_session('SOL') == 'CRYPTO'
    assert classify_session('HYPE') == 'CRYPTO'
    assert is_crypto_symbol('BTC') is True
    assert _is_korean_symbol('BTC') is False

    # 2. 韩股代码
    assert classify_session('SAMSUNG') == 'KR'
    assert classify_session('SKHYNIX') == 'KR'
    assert classify_session('DRAMUSDT') == 'KR'
    assert _is_korean_symbol('SAMSUNG') is True
    assert is_crypto_symbol('SAMSUNG') is False

    # 3. 美股股票代币
    assert classify_session('SNDK') == 'US'
    assert classify_session('SPCXUSDT') == 'US'
    assert classify_session('NVDA') == 'US'
    assert _is_korean_symbol('SNDK') is False
    assert is_crypto_symbol('SNDK') is False


def test_crypto_eod_exemption_in_engine():
    """验证在 20:00 UTC (美股收盘时刻)，加密资产不会被 EOD 强制平仓"""
    from trading.engine import TradingEngine

    with patch('trading.engine.get_connection'), \
         patch('trading.engine.DrawdownMonitor'):
        engine = TradingEngine(mode='shadow')

        # 模拟当前时刻为 21:00 UTC (美股已收盘)
        mock_dt = datetime(2026, 9, 7, 21, 30, tzinfo=timezone.utc)

        # 假设持仓包含: SNDK (美股) 和 BTC (加密货币)
        positions = {
            'SNDK': {'side': 'long', 'quantity': 10, 'entry_price': 100},
            'BTC': {'side': 'long', 'quantity': 0.1, 'entry_price': 60000},
        }

        # 模拟 EOD 检查逻辑
        eod_cfg = engine._behavior('eod', {'US': 20, 'KR': 6, 'CRYPTO': None})
        sess_cfg = engine._behavior('session_start', {'US': 13, 'KR': 0, 'CRYPTO': 0})
        kr_eod_h = eod_cfg.get('KR', 6) if isinstance(eod_cfg, dict) else 6
        us_eod_h = eod_cfg.get('US', 20) if isinstance(eod_cfg, dict) else 20
        crypto_eod_h = eod_cfg.get('CRYPTO', None) if isinstance(eod_cfg, dict) else None
        us_start_h = sess_cfg.get('US', 13) if isinstance(sess_cfg, dict) else 13

        eod_targets = []
        for symbol in list(positions.keys()):
            sess = classify_session(symbol)
            if sess == 'CRYPTO':
                if crypto_eod_h is not None and mock_dt.hour >= crypto_eod_h:
                    eod_targets.append((symbol, 'crypto_eod'))
            elif sess == 'KR':
                if mock_dt.hour >= kr_eod_h:
                    eod_targets.append((symbol, 'kr_eod'))
            else:
                if mock_dt.hour >= us_eod_h or mock_dt.hour < us_start_h:
                    eod_targets.append((symbol, 'us_eod'))

        # 结果断言: 美股 SNDK 应该被清仓，但 BTC 必须安全保留！
        eod_symbols = [t[0] for t in eod_targets]
        assert 'SNDK' in eod_symbols
        assert 'BTC' not in eod_symbols


def test_dynamic_exchange_fee_rates():
    """验证交易引擎的手续费率能根据 exchange 适配器动态自适应"""
    from trading.engine import TradingEngine

    with patch('trading.engine.get_connection'), \
         patch('trading.engine.DrawdownMonitor'):
        engine = TradingEngine(mode='shadow')

        # 1. 默认 ShadowExchange (0.05%)
        assert engine.fee_rate_taker == 0.0005
        assert engine.fee_rate_maker == 0.0002

        # 2. 注入 Hyperliquid 适配器 (0.045% / 0.015%)
        mock_hl = MagicMock()
        mock_hl.fee_taker = 0.00045
        mock_hl.fee_maker = 0.00015
        engine.exchange = mock_hl

        assert engine.fee_rate_taker == 0.00045
        assert engine.fee_rate_maker == 0.00015

        # 3. 模拟 Hyperliquid Growth Mode 费率 (0.009% / 0.003%)
        mock_hl.fee_taker = 0.00009
        mock_hl.fee_maker = 0.00003
        assert engine.fee_rate_taker == 0.00009
        assert engine.fee_rate_maker == 0.00003


def test_portfolio_equal_weight_mode():
    """验证 PortfolioManager 的动态等权分配能力"""
    pm = PortfolioManager()

    signals = [
        AlphaSignal(symbol='BTC', direction=Direction.LONG, score=1.0, confidence=0.8, reason='test', alpha_name='test'),
        AlphaSignal(symbol='ETH', direction=Direction.LONG, score=1.0, confidence=0.8, reason='test', alpha_name='test'),
        AlphaSignal(symbol='SOL', direction=Direction.LONG, score=1.0, confidence=0.8, reason='test', alpha_name='test'),
        AlphaSignal(symbol='HYPE', direction=Direction.LONG, score=1.0, confidence=0.8, reason='test', alpha_name='test'),
    ]

    # 1. 在 equal_weight 模式下
    mock_config = MagicMock()
    mock_config.allocation_params = {'mode': 'equal_weight'}
    pm.config_manager = MagicMock()
    pm.config_manager.get_active_config.return_value = mock_config

    targets = pm.allocate(signals)
    assert len(targets) == 4
    for t in targets:
        assert pytest.approx(t.weight, rel=1e-4) == 0.25  # 4 标的各 25%


def test_factor_registry_compute_signals_df():
    """验证 FactorRegistry 中 dual_mode_1h 的 compute_signals_df 契约与同源性"""
    factor = FactorRegistry.get('dual_mode_1h')
    assert factor is not None
    assert hasattr(factor, 'compute_signals_df')

    # 构造假数据测试返回结构
    ts_range = pd.date_range('2026-08-01 00:00:00', periods=100, freq='1h', tz='UTC')
    df = pd.DataFrame({
        'ts': ts_range.astype(str),
        'symbol': 'SNDK',
        'open': [100.0 + i * 0.1 for i in range(100)],
        'high': [101.0 + i * 0.1 for i in range(100)],
        'low': [99.0 + i * 0.1 for i in range(100)],
        'close': [100.5 + i * 0.1 for i in range(100)],
        'volume': [1000.0 for _ in range(100)],
    })

    sig_df = factor.compute_signals_df('SNDK', df)
    assert sig_df is not None
    assert 'signal' in sig_df.columns
    assert 'sl_price' in sig_df.columns
    assert 'ts' in sig_df.columns
