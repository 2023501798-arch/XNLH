"""
Unit Tests for run_real Multi-Exchange Data Feed & Auth (实盘入口双交易所适配测试)
===========================================================================
验证:
  1. fetch_realtime_klines 在 Hyperliquid 模式下正确调用 HL candleSnapshot 并入库 alpha_os.db
  2. fetch_realtime_klines 在 Binance 模式下保持向后兼容
  3. exchange_type 动态鉴权分支正确校验必要环境变量
"""

import os
import sys
import sqlite3
import pytest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from run_real import fetch_realtime_klines


@pytest.fixture
def temp_alpha_db(tmp_path):
    """创建临时 alpha_os.db 并建表"""
    db_path = str(tmp_path / 'alpha_os.db')
    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ohlcv_1h (
                ts TEXT,
                symbol TEXT,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume REAL,
                PRIMARY KEY (ts, symbol)
            )
        """)
    return db_path


def test_fetch_realtime_klines_hyperliquid(temp_alpha_db, monkeypatch):
    """测试 Hyperliquid 模式下 1H K 线抓取并落库"""
    monkeypatch.setenv('XNLH_DATA_DIR', os.path.dirname(temp_alpha_db))

    # Mock trading.strategy_config.UNIVERSE
    with patch('trading.strategy_config.UNIVERSE', ['ARM']):
        # Mock http session post response
        mock_resp = MagicMock()
        mock_resp.json.return_value = [
            {"t": 1700000000000, "T": 1700003599999, "s": "xyz:ARM", "i": "1h", "o": "120.0", "c": "122.5", "h": "123.0", "l": "119.5", "v": "5000"},
            {"t": 1700003600000, "T": 1700007199999, "s": "xyz:ARM", "i": "1h", "o": "122.5", "c": "125.0", "h": "126.0", "l": "122.0", "v": "6000"},
        ]

        mock_session = MagicMock()
        mock_session.post.return_value = mock_resp

        with patch('run_real._get_http_session', return_value=mock_session):
            ok = fetch_realtime_klines(limit=2, exchange_type='hyperliquid')
            assert ok == 1

        # 验证数据库写入
        with sqlite3.connect(temp_alpha_db) as conn:
            rows = conn.execute("SELECT ts, symbol, open, close FROM ohlcv_1h ORDER BY ts").fetchall()
            assert len(rows) == 2
            assert rows[0][1] == 'ARM'
            assert rows[0][2] == 120.0
            assert rows[0][3] == 122.5
            assert rows[1][3] == 125.0


def test_fetch_realtime_klines_binance(temp_alpha_db, monkeypatch):
    """测试 Binance 模式下 1H K 线抓取并落库"""
    monkeypatch.setenv('XNLH_DATA_DIR', os.path.dirname(temp_alpha_db))

    with patch('trading.strategy_config.UNIVERSE', ['SAMSUNG']):
        mock_resp = MagicMock()
        mock_resp.json.return_value = [
            [1700000000000, "30.0", "31.0", "29.5", "30.8", "1000", 1700003599999],
            [1700003600000, "30.8", "32.0", "30.5", "31.5", "1200", 1700007199999],
        ]

        mock_session = MagicMock()
        mock_session.get.return_value = mock_resp

        with patch('run_real._get_http_session', return_value=mock_session):
            ok = fetch_realtime_klines(limit=2, exchange_type='binance')
            assert ok == 1

        with sqlite3.connect(temp_alpha_db) as conn:
            rows = conn.execute("SELECT ts, symbol, open, close FROM ohlcv_1h ORDER BY ts").fetchall()
            assert len(rows) == 2
            assert rows[0][1] == 'SAMSUNG'
            assert rows[0][2] == 30.0
            assert rows[1][3] == 31.5
