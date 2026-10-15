"""
Unit Tests for Hyperliquid Feed Watcher & Signal Auditor
=========================================================
验证项:
  1. 行情数据抓取与解析 (FeedWatcher.fetch_candles)
  2. 行情保鲜度计算 (FeedWatcher.check_candles_freshness)
  3. 数据不足保护 (SignalAuditor.audit_symbol -> INSUFFICIENT_DATA)
  4. 突破信号只读审计与 2x 仓位/止损计算 (AUDIT_SIGNAL_LONG / HOLD_FLAT)
  5. 审计记录入库与只读绝对隔离验证 (绝不触发 submit_order)
  6. 周二选股轮换驱动器 (RotationDriver)
"""

import os
import sys
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone

_HERE = Path(__file__).resolve().parent
_QUANT_DIR = str(_HERE.parent)
_PROJECT_ROOT = str(_HERE.parent.parent)
for p in [_QUANT_DIR, _PROJECT_ROOT]:
    if p not in sys.path:
        sys.path.insert(0, p)

import pytest
import pandas as pd

from quant.hl.feed_watch import FeedWatcher
from quant.hl.signal_auditor import SignalAuditor
from quant.hl.rotation_driver import RotationDriver


def test_feed_watcher_fetch_candles_parsing():
    """验证 FeedWatcher 对 Hyperliquid L1 candleSnapshot 原始响应的解析"""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = [
        {
            "t": 1725700000000,
            "o": "100.0",
            "h": "105.0",
            "l": "99.0",
            "c": "103.5",
            "v": "1500.0",
        },
        {
            "t": 1725703600000,
            "o": "103.5",
            "h": "108.0",
            "l": "103.0",
            "c": "107.0",
            "v": "2200.0",
        }
    ]

    with patch("requests.post", return_value=mock_resp):
        watcher = FeedWatcher()
        candles = watcher.fetch_candles("AAPL", hours=2)

    assert len(candles) == 2
    assert candles[0]["symbol"] == "AAPL"
    assert pytest.approx(candles[0]["open"]) == 100.0
    assert pytest.approx(candles[0]["close"]) == 103.5
    assert candles[0]["ts"].startswith("2024-") or candles[0]["ts"].startswith("202")


def test_feed_watcher_sync_and_freshness():
    """验证行情同步写入 SQLite 与保鲜度检测"""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "test_alpha.db")
        watcher = FeedWatcher(db_path=test_db)

        # 模拟 5 根 Bar 写入
        mock_candles = [
            {"ts": f"2026-09-07 0{i}:00:00", "symbol": "AAPL", "open": 200.0, "high": 205.0, "low": 199.0, "close": 202.0, "volume": 1000.0}
            for i in range(5)
        ]

        with patch.object(watcher, "fetch_candles", return_value=mock_candles):
            inserted = watcher.sync_candles_to_db(["AAPL"], hours=5, target_db=test_db)
            assert inserted == 5

        # 检查数据库内容
        with sqlite3.connect(test_db) as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM ohlcv_1h WHERE symbol='AAPL'").fetchone()[0]
            assert cnt == 5

        # 检查保鲜度
        res = watcher.check_candles_freshness(["AAPL"], max_lag_hours=24.0, target_db=test_db)
        assert "AAPL" in res["details"]
        assert res["details"]["AAPL"]["last_ts"] == "2026-09-07 04:00:00"


def test_feed_watcher_freshness_xyz_wire_normalization():
    """T-OPS-32: 验证私有 SQLite 中 CRWV 与 xyz:CRWV 均能返回 FRESH，缺失标的返回 NO_DATA"""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "test_freshness.db")
        watcher = FeedWatcher(db_path=test_db)

        # 写入一条当前 UTC 时间的新鲜 CRWV 数据
        now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(test_db) as conn:
            conn.execute("""
                CREATE TABLE ohlcv_1h (
                    ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
                    PRIMARY KEY (ts, symbol)
                )
            """)
            conn.execute(
                "INSERT INTO ohlcv_1h VALUES (?, ?, 100.0, 105.0, 99.0, 102.0, 1000.0)",
                (now_str, "CRWV")
            )
            conn.commit()

        # 1. 传入规范名 "CRWV" -> 返回 FRESH
        res_canon = watcher.check_candles_freshness(["CRWV"], max_lag_hours=2.0, target_db=test_db)
        assert res_canon["is_fresh"] is True
        assert res_canon["details"]["CRWV"]["status"] == "FRESH"

        # 2. 传入 wire 名 "xyz:CRWV" (反向规范化后同样命中库内 "CRWV") -> 返回 FRESH
        res_wire = watcher.check_candles_freshness(["xyz:CRWV"], max_lag_hours=2.0, target_db=test_db)
        assert res_wire["is_fresh"] is True
        assert res_wire["details"]["CRWV"]["status"] == "FRESH"

        # 3. 真正缺失的标的保持 NO_DATA
        res_missing = watcher.check_candles_freshness(["UNKNOWN_SYM", "xyz:MISSING_SYM"], max_lag_hours=2.0, target_db=test_db)
        assert res_missing["is_fresh"] is False
        assert res_missing["details"]["UNKNOWN_SYM"]["status"] == "NO_DATA"
        assert res_missing["details"]["MISSING_SYM"]["status"] == "NO_DATA"


def test_signal_auditor_insufficient_data():
    """验证 K 线不足 25 根时正确保护返回 INSUFFICIENT_DATA"""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "test_alpha.db")
        audit_db = os.path.join(tmpdir, "test_audit.db")

        # 仅写入 5 根 Bar
        with sqlite3.connect(test_db) as conn:
            conn.execute("CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)")
            for i in range(5):
                conn.execute(
                    "INSERT INTO ohlcv_1h VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (f"2026-09-07 0{i}:00:00", "AAPL", 200.0, 205.0, 199.0, 202.0, 1000.0)
                )

        auditor = SignalAuditor(db_path=test_db, audit_db_path=audit_db)
        res = auditor.audit_symbol("AAPL", current_equity=1000.0)

        assert res["signal"] == 0
        assert res["action_taken"] == "INSUFFICIENT_DATA"

        # 验证写入 audit log
        with sqlite3.connect(audit_db) as conn:
            log_cnt = conn.execute("SELECT COUNT(*) FROM signal_audit_log WHERE symbol='AAPL'").fetchone()[0]
            assert log_cnt == 1


def test_signal_auditor_breakout_calculation_and_hard_isolation():
    """验证多头突破信号计算、2.0x 保证金/名义本金推导与物理免下单隔离"""
    with tempfile.TemporaryDirectory() as tmpdir:
        test_db = os.path.join(tmpdir, "test_alpha.db")
        audit_db = os.path.join(tmpdir, "test_audit.db")

        # 构造充足的 40 根 K 线
        with sqlite3.connect(test_db) as conn:
            conn.execute("CREATE TABLE ohlcv_1h (ts TEXT, symbol TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL)")
            for i in range(40):
                conn.execute(
                    "INSERT INTO ohlcv_1h VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (f"2026-09-06 {i:02d}:00:00" if i < 24 else f"2026-09-07 {i-24:02d}:00:00",
                     "AAPL", 200.0 + i * 0.1, 202.0 + i * 0.1, 199.0 + i * 0.1, 201.0 + i * 0.1, 5000.0)
                )

        # Mock broker 确保物理隔离
        mock_broker = MagicMock()
        mock_broker.get_balance.return_value = {"margin": 1000.0, "free": 1000.0, "total": 1000.0, "used": 0.0}

        auditor = SignalAuditor(db_path=test_db, audit_db_path=audit_db, broker=mock_broker, leverage=2.0, default_weight=0.20)

        # 模拟信号生成器触发买入信号
        def mock_signal_func(sym, df):
            df_out = df.copy()
            df_out["signal"] = 0
            df_out["sl_price"] = 0.0
            # 最后 1 根 Bar 触发买入信号
            df_out.iloc[-1, df_out.columns.get_loc("signal")] = 1
            df_out.iloc[-1, df_out.columns.get_loc("sl_price")] = 195.0
            return df_out

        with patch("quant.hl.signal_auditor.build_breakout_opening_signal", side_effect=mock_signal_func):
            res = auditor.audit_symbol("AAPL", current_equity=1000.0)

        assert res["signal"] == 1
        assert res["action_taken"] == "AUDIT_SIGNAL_LONG"
        assert pytest.approx(res["sl_price"]) == 195.0
        # 1000 * 0.20 * 2.0 = 400.0 USD notional
        assert pytest.approx(res["target_notional"], rel=1e-2) == 400.0
        # 400 / 2.0 = 200.0 USD margin
        assert pytest.approx(res["target_margin"], rel=1e-2) == 200.0

        # 🚨 核心安全隔离核验: broker.submit_order 绝对没有被调用
        mock_broker.submit_order.assert_not_called()

        # 验证审计记录入库
        with sqlite3.connect(audit_db) as conn:
            row = conn.execute("SELECT signal, target_notional, action_taken FROM signal_audit_log WHERE symbol='AAPL'").fetchone()
            assert row is not None
            assert row[0] == 1
            assert pytest.approx(row[1], rel=1e-2) == 400.0
            assert row[2] == "AUDIT_SIGNAL_LONG"


def test_rotation_driver_window_logic():
    """验证周二轮换窗口判定逻辑"""
    driver = RotationDriver()

    # 模拟周二早晨 02:00 UTC (weekday 1)
    tue_morning = datetime(2026, 9, 8, 2, 0, 0, tzinfo=timezone.utc)
    assert driver.is_rotation_due(tue_morning) is True

    # 模拟周三早晨 02:00 UTC (weekday 2)
    wed_morning = datetime(2026, 9, 9, 2, 0, 0, tzinfo=timezone.utc)
    assert driver.is_rotation_due(wed_morning) is False

    # 模拟周二晚上 20:00 UTC
    tue_night = datetime(2026, 9, 8, 20, 0, 0, tzinfo=timezone.utc)
    assert driver.is_rotation_due(tue_night) is False
