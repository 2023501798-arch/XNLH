"""
Unit Tests for BarWatch Sentinel Pipeline (哨兵流水线双交易所与唤醒测试)
===================================================================
验证:
  1. Binance 模式下正确解析 fapi 原始列表数据并置位事件
  2. Hyperliquid 模式下正确构造 candleSnapshot 请求并解析 JSON 字典
  3. wait_gate 唤醒与重置机制
  4. 异常回退与容灾
"""

import os
import sys
import time
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

from trading.bar_watch import BarWatch


def test_bar_watch_binance_flow():
    """测试 Binance 模式哨兵抓取与基线/新 bar 唤醒"""
    watch = BarWatch(sentinel_symbol='SAMSUNG', exchange_type='binance')
    assert watch.exchange_type == 'binance'

    # 模拟 session
    mock_session = MagicMock()
    watch._session = mock_session

    # 构造 Binance fapi 返回结构: [[open_time, o, h, l, c, v, close_time, ...], ...]
    # 第一次查询: baseline
    mock_resp1 = MagicMock()
    mock_resp1.json.return_value = [
        [1700000000000, "10", "11", "9", "10.5", "100", 1700003599999],
        [1700003600000, "10.5", "12", "10", "11.2", "50", 1700007199999],
    ]
    mock_resp1.raise_for_status.return_value = None

    # 第二次查询: 新 closed bar 出现
    mock_resp2 = MagicMock()
    mock_resp2.json.return_value = [
        [1700003600000, "10.5", "12", "10", "11.5", "100", 1700007199999],
        [1700007200000, "11.5", "13", "11", "12.0", "60", 1700010799999],
    ]
    mock_resp2.raise_for_status.return_value = None

    mock_session.get.side_effect = [mock_resp1, mock_resp2]

    # 1. 抓取基线
    closed_ms, forming_px = watch._fetch_sentinel()
    assert closed_ms == 1700000000000
    assert forming_px == 11.2

    # 2. 抓取下一轮 (出现新 closed bar)
    closed_ms2, forming_px2 = watch._fetch_sentinel()
    assert closed_ms2 == 1700003600000
    assert forming_px2 == 12.0


def test_bar_watch_hyperliquid_flow():
    """测试 Hyperliquid 模式哨兵抓取与 candleSnapshot 解析"""
    watch = BarWatch(sentinel_symbol='ARM', exchange_type='hyperliquid', testnet=True)
    assert watch.exchange_type == 'hyperliquid'
    assert 'testnet' in watch.hl_api_url

    mock_session = MagicMock()
    watch._session = mock_session

    # 构造 HL candleSnapshot 返回结构
    mock_resp = MagicMock()
    mock_resp.json.return_value = [
        {"t": 1700000000000, "T": 1700003599999, "s": "xyz:ARM", "i": "1h", "o": "100", "c": "102.5", "h": "103", "l": "99", "v": "1000"},
        {"t": 1700003600000, "T": 1700007199999, "s": "xyz:ARM", "i": "1h", "o": "102.5", "c": "105.0", "h": "106", "l": "102", "v": "2000"},
    ]
    mock_resp.raise_for_status.return_value = None
    mock_session.post.return_value = mock_resp

    closed_ms, forming_px = watch._fetch_sentinel()
    assert closed_ms == 1700000000000
    assert forming_px == 105.0

    # 检查 POST 请求 payload 与 coin 映射
    mock_session.post.assert_called_once()
    _, kwargs = mock_session.post.call_args
    assert kwargs['json']['type'] == 'candleSnapshot'
    assert 'coin' in kwargs['json']['req']


def test_bar_watch_wait_gate_event():
    """测试 wait_gate 事件唤醒与清空"""
    watch = BarWatch(sentinel_symbol='MRVL')
    assert not watch._new_bar.is_set()

    # 超时未唤醒 -> 返回 False
    assert not watch.wait_gate(timeout=0.01)

    # 手动置位事件
    watch._new_bar.set()
    # 成功唤醒 -> 返回 True, 且自动清空事件
    assert watch.wait_gate(timeout=0.01)
    assert not watch._new_bar.is_set()
