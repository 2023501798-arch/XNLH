"""
BTC & ETH 单标的长周期不间断复利回测
===================================
初始本金: $547
时间范围: OI数据起始(2022-01-01) ~ 2025-05-31
使用系统标准 PortfolioBacktestEngine，不中断、逐笔复利
"""
import os
import sys
import sqlite3
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.stdout.reconfigure(encoding='utf-8')

from trading.signal_builder import build_signal
from backtest.portfolio_engine import PortfolioBacktestEngine

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'data', 'alpha_os.db')

START = '2022-01-01'
END   = '2025-05-31 23:59:59'

def run_single_symbol(sym):
    conn = sqlite3.connect(DB_PATH)
    ohlcv = pd.read_sql(
        "SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC",
        conn, params=(sym,))
    oi = pd.read_sql(
        "SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC",
        conn, params=(sym,))
    conn.close()

    if ohlcv.empty or oi.empty:
        print(f"  ❌ [{sym}] 数据缺失")
        return

    # 同源信号
    d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
    if d6 is None or d6.empty:
        print(f"  ❌ [{sym}] 信号生成为空")
        return

    d6_cut = d6[(d6.index >= START) & (d6.index <= END)].copy()
    sig_cnt = len(d6_cut[d6_cut['signal'] != 0])
    print(f"  数据范围: {d6_cut.index.min()} ~ {d6_cut.index.max()}")
    print(f"  6H Bar 总数: {len(d6_cut)}, 信号总数: {sig_cnt}")

    # 标准引擎，初始本金 $547，单标的权重 100%
    eng = PortfolioBacktestEngine(
        weights={sym: 1.0},
        initial_capital=547.0,
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    )
    res = eng.run({sym: d6_cut})
    stats = res['stats']
    trades = res['trades']
    eq = res['equity']
    ks = res['kill_switch']

    print(f"\n  📊 [{sym}] 标准 PortfolioBacktestEngine 结算:")
    print(f"     初始本金:      $547.00")
    if not eq.empty:
        print(f"     期末资金:      ${eq.iloc[-1]:,.2f}")
    for k, v in stats.items():
        print(f"     {k}: {v}")
    print(f"     Kill Switch: 触发 {ks['triggers']} 次, 暂停 {ks['halted_bars']} Bar")

    # 逐年拆分看资金变化
    if not eq.empty:
        print(f"\n  📈 逐年末资金快照 (不间断复利):")
        for yr in [2022, 2023, 2024, 2025]:
            yr_end = eq[eq.index <= f'{yr}-12-31 23:59:59']
            if not yr_end.empty:
                print(f"     {yr} 年末: ${yr_end.iloc[-1]:,.2f}")

    return res


def main():
    print("==========================================================================")
    print(f"=== BTC & ETH 单标的长周期不间断复利回测 ===")
    print(f"=== 初始本金: $547 | 时间: {START} ~ {END[:10]} ===")
    print("==========================================================================")
    
    # 先确认 OI 数据实际覆盖范围
    conn = sqlite3.connect(DB_PATH)
    for sym in ['BTC', 'ETH']:
        row = conn.execute(
            "SELECT MIN(ts), MAX(ts), COUNT(*) FROM open_interest WHERE symbol=?",
            (sym,)).fetchone()
        print(f"  [{sym}] OI 数据: {row[2]:,} 条, {row[0]} ~ {row[1]}")
    conn.close()
    
    print()

    print("─" * 74)
    print(f"█ BTC 单标的 (2022-01 ~ 2025-05) 不间断复利")
    print("─" * 74)
    run_single_symbol('BTC')

    print("\n")
    print("─" * 74)
    print(f"█ ETH 单标的 (2022-01 ~ 2025-05) 不间断复利")
    print("─" * 74)
    run_single_symbol('ETH')


if __name__ == '__main__':
    main()
