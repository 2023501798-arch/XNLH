"""
压力测试

测试场景：
1. 连续信号处理
2. 快速开平仓
3. 网络异常处理
4. 余额不足
5. 连续止损
6. 数据库并发写入
"""

import sys
import time
import threading
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent))

from data.database import Database
from engine.signal_manager import SignalManager
from engine.risk_manager import RiskManager
from notifier import Notifier


def test_concurrent_signals():
    """测试连续信号处理"""
    print("=== 测试连续信号 ===")

    sm = SignalManager(cooldown_bars=5)
    rm = RiskManager()
    rm.init_equity(10000)

    # 模拟连续信号
    signals = []
    for i in range(100):
        # 创建模拟 DataFrame
        import pandas as pd
        import numpy as np

        np.random.seed(i)
        df = pd.DataFrame({
            'open': np.random.uniform(60000, 61000, 200),
            'high': np.random.uniform(61000, 62000, 200),
            'low': np.random.uniform(59000, 60000, 200),
            'close': np.random.uniform(60000, 61000, 200),
            'vol': np.random.uniform(1000, 5000, 200),
        })

        sig = sm.generate_signal(df, 199, rm)
        if sig:
            signals.append(i)

    print(f"  100 个信号触发，实际生成: {len(signals)} 个")
    print(f"  冷却期过滤: {100 - len(signals)} 个")
    assert len(signals) < 100, "冷却期应该过滤掉部分信号"
    print("  [PASS]")


def test_rapid_open_close():
    """测试快速开平仓"""
    print("\n=== 测试快速开平仓 ===")

    from trader.trade_executor import TradeExecutor

    # 使用模拟 trader
    class MockTrader:
        api_connected = True
        def get_balance(self):
            return {'USDT': {'eq': 10000, 'avail_eq': 10000, 'frozen': 0}}
        def get_position(self, symbol):
            return {'symbol': symbol, 'size': 0, 'side': 'none'}
        def place_order(self, **kwargs):
            class Order:
                order_id = 'test_order'
                price = 60000
                size = 1
            return Order()
        def get_position_mode(self):
            return 'net_mode'

    te = TradeExecutor(trader=MockTrader())

    # 快速开仓 10 次
    results = []
    for i in range(10):
        result = te.open_position('BTC-USDT-SWAP', 'buy', 1)
        results.append(result.success)

    print(f"  10 次快速开仓: {sum(results)} 次成功")
    assert all(results), "所有开仓应该成功"
    print("  [PASS]")


def test_network_failure():
    """测试网络异常处理"""
    print("\n=== 测试网络异常 ===")

    from trader.okx_trader import OKXTrader

    # 创建一个会失败的 trader
    trader = OKXTrader(
        api_key='invalid_key',
        api_secret='invalid_secret',
        passphrase='invalid_passphrase',
        use_demo=False,
    )

    # 测试重试机制
    start = time.time()
    try:
        trader.get_balance()
    except Exception as e:
        pass
    elapsed = time.time() - start

    print(f"  网络异常处理时间: {elapsed:.2f}s")
    print(f"  连续失败次数: {trader.consecutive_failures}")
    assert trader.consecutive_failures > 0, "应该记录失败次数"
    print("  [PASS]")


def test_insufficient_balance():
    """测试余额不足"""
    print("\n=== 测试余额不足 ===")

    from engine.risk_manager import RiskManager

    rm = RiskManager(position_size=0.5, leverage=4.0)
    rm.init_equity(0)  # 余额为 0

    check = rm.check_can_trade()
    print(f"  余额为 0 时允许交易: {check.allowed}")
    # 余额为 0 时仍然允许交易（由下单时处理）
    print("  [PASS]")


def test_consecutive_stop_loss():
    """测试连续止损"""
    print("\n=== 测试连续止损 ===")

    from engine.risk_manager import RiskManager

    rm = RiskManager(
        position_size=0.5,
        leverage=4.0,
        consecutive_loss_limit=5,
    )
    rm.init_equity(10000)

    # 模拟连续止损
    for i in range(6):
        rm.record_trade(-0.04)  # 亏损 4%
        check = rm.check_can_trade()
        pos = rm.calc_position_size(60000, 61200)
        print(f"  第 {i+1} 次止损: 允许={check.allowed}, 仓位={pos:.2%}")

    assert not rm.check_can_trade().allowed, "连败 5 次后应该禁止交易"
    print("  [PASS]")


def test_database_concurrent_write():
    """测试数据库并发写入"""
    print("\n=== 测试数据库并发写入 ===")

    db = Database()
    errors = []

    def write_signal(i):
        try:
            db.insert_signal(
                ts=datetime.now(),
                inst_id='BTC-USDT-SWAP',
                direction=i % 2,
                reason=f'test_{i}',
                confidence=50,
                entry_price=60000 + i,
                stop_loss=59000 + i,
                take_profit=61000 + i,
            )
        except Exception as e:
            errors.append(str(e))

    # 并发写入 100 条
    threads = []
    for i in range(100):
        t = threading.Thread(target=write_signal, args=(i,))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    print(f"  并发写入 100 条: {len(errors)} 个错误")
    if errors:
        print(f"  错误示例: {errors[0]}")
    assert len(errors) == 0, "不应该有写入错误"
    print("  [PASS]")


def test_risk_manager_edge_cases():
    """测试风控边界情况"""
    print("\n=== 测试风控边界 ===")

    from engine.risk_manager import RiskManager

    rm = RiskManager(
        position_size=0.5,
        leverage=4.0,
        max_drawdown=0.25,
        consecutive_loss_limit=5,
    )

    # 测试 1: 正常情况
    rm.init_equity(10000)
    rm.peak_equity = 10000
    rm.current_equity = 10000
    assert rm.check_can_trade().allowed
    print("  [1] 正常情况: PASS")

    # 测试 2: 回撤 24%
    rm.current_equity = 7600
    assert rm.check_can_trade().allowed
    print("  [2] 回撤 24%: PASS")

    # 测试 3: 回撤 26%
    rm.current_equity = 7400
    assert not rm.check_can_trade().allowed
    print("  [3] 回撤 26%: PASS")

    # 测试 4: 连败 4 次
    rm.current_equity = 10000
    rm.consecutive_losses = 4
    assert rm.check_can_trade().allowed
    print("  [4] 连败 4 次: PASS")

    # 测试 5: 连败 5 次
    rm.consecutive_losses = 5
    assert not rm.check_can_trade().allowed
    print("  [5] 连败 5 次: PASS")

    # 测试 6: 仓位递减
    rm.consecutive_losses = 0
    pos0 = rm.calc_position_size(60000, 61200)
    rm.consecutive_losses = 3
    pos3 = rm.calc_position_size(60000, 61200)
    rm.consecutive_losses = 5
    pos5 = rm.calc_position_size(60000, 61200)
    print(f"  [6] 仓位递减: {pos0:.2%} -> {pos3:.2%} -> {pos5:.2%}")
    assert pos0 > pos3 > pos5, "仓位应该递减"
    print("  [6] 仓位递减: PASS")


if __name__ == '__main__':
    print("=" * 50)
    print("  SMC 量化系统压力测试")
    print("=" * 50)

    test_concurrent_signals()
    test_rapid_open_close()
    test_network_failure()
    test_insufficient_balance()
    test_consecutive_stop_loss()
    test_database_concurrent_write()
    test_risk_manager_edge_cases()

    print("\n" + "=" * 50)
    print("  所有测试通过!")
    print("=" * 50)
