"""
BTC & ETH 2022 熊市严格回测 — 使用系统标准 PortfolioBacktestEngine
================================================================
100% 同源 build_signal + PortfolioBacktestEngine 物理一致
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

def run_year(year_label, start_date, end_date, symbols):
    conn = sqlite3.connect(DB_PATH)
    
    frames = {}
    for sym in symbols:
        ohlcv = pd.read_sql(
            "SELECT ts, symbol, open, high, low, close FROM ohlcv_1h WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,))
        oi = pd.read_sql(
            "SELECT ts, symbol, oi_value FROM open_interest WHERE symbol=? ORDER BY ts ASC",
            conn, params=(sym,))
        
        if ohlcv.empty or oi.empty:
            print(f"  ❌ [{sym}] 数据缺失，跳过")
            continue
        
        d6 = build_signal(sym, ohlcv, oi, lookback=24, threshold=20)
        if d6 is None or d6.empty:
            print(f"  ❌ [{sym}] 信号生成为空，跳过")
            continue
        
        d6_cut = d6[(d6.index >= start_date) & (d6.index <= end_date)].copy()
        if d6_cut.empty:
            print(f"  ❌ [{sym}] 在 {start_date}~{end_date} 无数据")
            continue
        
        frames[sym] = d6_cut
        sig_cnt = len(d6_cut[d6_cut['signal'] != 0])
        print(f"  ✅ [{sym}] {len(d6_cut)} 根 6H Bar, {sig_cnt} 个信号 ({start_date[:10]} ~ {end_date[:10]})")
    
    conn.close()
    
    if not frames:
        print(f"  ❌ 无可用数据，跳过 {year_label}")
        return
    
    # 标准引擎参数与实盘一致
    weights = {sym: 1.0 / len(frames) for sym in frames}
    eng = PortfolioBacktestEngine(
        weights=weights,
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        initial_capital=10000.0
    )
    res = eng.run(frames)
    stats = res['stats']
    trades = res['trades']
    ks = res['kill_switch']
    
    print(f"\n  📊 [{year_label}] PortfolioBacktestEngine 标准结算:")
    print(f"     初始资金:    $10,000.00")
    for k, v in stats.items():
        print(f"     {k}: {v}")
    print(f"     Kill Switch 触发次数: {ks['triggers']}, 暂停 Bar 数: {ks['halted_bars']}")
    
    # 逐标的分解
    if trades:
        tdf = pd.DataFrame(trades)
        for sym in frames:
            sym_trades = tdf[tdf['symbol'] == sym]
            if sym_trades.empty:
                continue
            wins = len(sym_trades[sym_trades['capital_return'] > 0])
            wr = wins / len(sym_trades) * 100 if len(sym_trades) > 0 else 0
            cum_ret = sym_trades['capital_return'].sum() * 100
            print(f"     [{sym}]: {len(sym_trades)} 笔交易, 胜率 {wr:.1f}%, 资金收益贡献 {cum_ret:+.2f}%")


def main():
    print("==========================================================================")
    print("=== BTC & ETH 历史跨年度同源 PortfolioBacktestEngine 严格回测 ===")
    print("==========================================================================\n")
    
    # 2022 (极端熊市: BTC 从 $47k 跌到 $16k, Luna/FTX 暴雷)
    print("--- 2022 年 (极端熊市: Luna/FTX 连环暴雷) ---")
    run_year("2022 熊市", "2022-01-01", "2022-12-31 23:59:59", ['BTC', 'ETH'])
    
    print("\n" + "=" * 74)
    
    # 2023 (底部盘整)
    print("--- 2023 年 (底部盘整 / 缓慢复苏) ---")
    run_year("2023 盘整", "2023-01-01", "2023-12-31 23:59:59", ['BTC', 'ETH'])
    
    print("\n" + "=" * 74)
    
    # 2024 (牛市启动: BTC ETF 获批 + 减半)
    print("--- 2024 年 (牛市启动: BTC ETF + 减半) ---")
    run_year("2024 牛市", "2024-01-01", "2024-12-31 23:59:59", ['BTC', 'ETH'])
    
    print("\n" + "=" * 74)
    
    # 2025 (牛市主升浪)
    print("--- 2025 年 (牛市主升浪) ---")
    run_year("2025 主升浪", "2025-01-01", "2025-12-31 23:59:59", ['BTC', 'ETH'])
    
    print("\n" + "=" * 74)
    
    # 2026 至今
    print("--- 2026 年至今 ---")
    run_year("2026 至今", "2026-01-01", "2026-12-31 23:59:59", ['BTC', 'ETH'])

if __name__ == '__main__':
    main()
