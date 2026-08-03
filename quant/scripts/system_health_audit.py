import os
import sys
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, base_dir)
sys.path.insert(0, '/opt/xnlh')

import sqlite3
import pandas as pd
from trading.alpha_engine import AlphaEngine
from trading.drawdown_monitor import drawdown_monitor

def full_health_audit():
    print("==================================================")
    print("       全系统逻辑与运行状态深度巡检报告           ")
    print("==================================================")

    # 1. 检�?AlphaEngine 信号生成与防重锁机制
    print("\n--- [1/5] Alpha Engine 信号生成机制诊断 ---")
    engine = AlphaEngine()
    sigs = engine.generate_signals(['BTC', 'HYPE', 'ZEC'])
    print(f"当前未触发防重锁的有效信号数�? {len(sigs)}")
    for s in sigs:
        print(f"  > Symbol: {s.symbol}, Direction: {s.direction.name}, Score: {s.score:.6f}, Reason: {s.reason}")

    # 2. 检�?DrawdownMonitor (风控熔断机制)
    print("\n--- [2/5] Drawdown Monitor (风控与熔断器) 诊断 ---")
    dd_status = drawdown_monitor.get_status()
    print(f"  > 熔断触发状�?(is_stopped): {dd_status['is_stopped']}")
    print(f"  > 熔断原因 (stop_reason): '{dd_status['stop_reason']}'")
    print(f"  > 连续亏损计数 (consecutive_losses): {dd_status['consecutive_losses']} (上限: {dd_status['thresholds']['max_consecutive_losses']})")
    print(f"  > 峰值权�?(peak_equity): {dd_status['peak_equity']:.2f} USDT")

    # 3. 检�?trading_log.db 表数据一致�?    print("\n--- [3/5] 数据�?trading_log.db 一致性检�?---")
    db_path = '/opt/xnlh/data/trading_log.db' if os.path.exists('/opt/xnlh/data/trading_log.db') else 'd:/XNLH/data/trading_log.db'
    conn = sqlite3.connect(db_path)

    # (a) 最�?5 笔交�?    df_trades = pd.read_sql('SELECT trade_id, symbol, direction, entry_price, exit_price, pnl, ts, signal_period FROM trades ORDER BY rowid DESC LIMIT 5', conn)
    print("最�?5 笔成�?平仓记录 (trades):")
    print(df_trades)

    # (b) 最�?5 笔信号记�?    df_signals = pd.read_sql('SELECT ts, symbol, direction, score, reason FROM signals ORDER BY rowid DESC LIMIT 5', conn)
    print("\n最�?5 笔信号记�?(signals):")
    print(df_signals)

    # (c) 最�?5 笔已处理信号�?    df_proc = pd.read_sql('SELECT id, symbol, direction, executed, execution_result FROM processed_signals ORDER BY rowid DESC LIMIT 5', conn)
    print("\n最�?5 笔信号锁 (processed_signals):")
    print(df_proc)

    conn.close()

    # 4. 检查交易所 API 与权益状�?    print("\n--- [4/5] 交易所 API 连通性与仓位核对 ---")
    try:
        from trading.exchange import Exchange
        ex = Exchange(mode='real')
        bal = ex.get_balance()
        margin = bal.get('margin', 0) if bal else 0
        positions = ex.get_positions()
        print(f"  > 币安合约总权�? {margin:.2f} USDT")
        print(f"  > 当前活跃持仓数量: {len(positions) if positions else 0}")
        if positions:
            for sym, pos in positions.items():
                print(f"    - 持仓: {sym}, Side: {pos.get('side')}, Amount: {pos.get('contracts')}, Entry: {pos.get('entryPrice')}")
    except Exception as e:
        print(f"  [ERROR] Exchange check failed: {e}")

    # 5. 检查进程运行状�?    print("\n--- [5/5] 实盘守护进程运行状�?---")
    res = os.popen("ps aux | grep run_real | grep -v grep").read()
    print("后台 run_real.py 进程:")
    print(res.strip() if res else "未找�?run_real 进程�?)

if __name__ == '__main__':
    full_health_audit()

