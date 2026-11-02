"""
Unit Tests for Engine Exchange Switch (交易所一键热切换测试)
=========================================================
验证:
  1. 默认状态加载 Binance/ShadowExchange 保持完全向后兼容
  2. 显式指定 exchange='hyperliquid' / EXCHANGE_TYPE='hyperliquid' 自动切换为 HyperliquidBroker
"""

import os
import pytest
from unittest.mock import MagicMock, patch

from trading.engine import TradingEngine
from trading.shadow_exchange import ShadowExchange



@pytest.fixture(autouse=True)
def isolated_strategy_configuration(tmp_path, monkeypatch):
    """Adapter selection must not inherit another test's lazy DB initialization."""
    from trading import strategy_config
    import trading.engine as engine_module
    connect = strategy_config.get_connection
    private = str(tmp_path / 'strategy_config.db')
    monkeypatch.setattr(strategy_config, 'get_connection', lambda name: connect(private))
    manager = strategy_config.StrategyConfigManager()
    manager.get_active_config()
    monkeypatch.setattr(engine_module, 'config_manager', manager)
    monkeypatch.delenv('EXCHANGE_TYPE', raising=False)


def test_trading_engine_default_exchange_is_shadow_when_shadow_mode():
    engine = TradingEngine(mode='shadow')
    assert engine.exchange_name == 'binance'
    assert isinstance(engine.exchange, ShadowExchange)


def test_trading_engine_switch_to_hyperliquid_mode(monkeypatch):
    """测试通过参数与环境变量一键切换 Hyperliquid 适配器"""
    # 模拟 HyperliquidBroker
    mock_hl = MagicMock()
    with patch('quant.hl.broker.HyperliquidBroker', return_value=mock_hl) as mock_cls:
        engine = TradingEngine(mode='paper', exchange='hyperliquid')
        assert engine.exchange_name == 'hyperliquid'
        assert engine.exchange is mock_hl
        mock_cls.assert_called_once_with(testnet=True)

    # 模拟环境变量方式切换
    monkeypatch.setenv('EXCHANGE_TYPE', 'hyperliquid')
    with patch('quant.hl.broker.HyperliquidBroker', return_value=mock_hl) as mock_cls:
        engine = TradingEngine(mode='real')
        assert engine.exchange_name == 'hyperliquid'
        assert engine.exchange is mock_hl
        mock_cls.assert_called_once_with(testnet=False)
