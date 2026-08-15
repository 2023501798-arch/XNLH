"""
Custom Parameter Backtest
=========================
Params specified by user:
- Taker Fee: 0.05% (0.0005)
- Maker Fee: 0.05% (0.0005)
- Normal Slippage: 0.02% (0.0002)
- Stop Slippage: 0.05% (0.0005, mult = 2.5x)
- Funding Rate: 0.01%/8h (0.0001)
- Max Hold: 24h
- Fixed SL: 5.0% (0.05)
- Trailing SL: 4.0% (0.04)
- Take Profit: 5.0% (0.05)
- Capital: $547.0
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np

from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_PATH = 'd:/XNLH/data/alpha_os.db'

ENGINE_PARAMS = dict(
    fee_taker=0.0005,           # 0.05%
    fee_maker=0.0005,           # 0.05%
    slippage=0.0002,            # 0.02%
    stop_slippage_mult=2.5,     # 0.02% * 2.5 = 0.05% 止损滑点
    funding_rate_per_8h=0.0001, # 0.01%/8h
    max_hold_hours=24,          # 24h超时
    bar_hours=6,
    bars_per_year=1460,
    pos_size=0.33,
    leverage=1.0,
    fixed_sl=0.05,              # 5% SL
    trailing_sl=0.04,           # 4% Trail
    take_profit=0.05            # 5% TP
)

conn = sqlite3.connect(DB_PATH)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest ORDER BY ts ASC", conn)
conn.close()

def run_test_period(title, symbols, start, end, initial_capital=547.0):
    engine = SLTPEngine(**ENGINE_PARAMS)
    
    all_trades = []
    for sym in symbols:
        d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
        if d6 is None: continue
        d6 = d6[(d6.index >= start) & (d6.index <= end)]
        if d6.empty: continue
        _, trades, _ = engine.run(d6[['open', 'high', 'low', 'close']], d6['signal'])
        for t in trades:
            t['symbol'] = sym
            t['entry_time'] = str(d6.index[t['entry_idx']])
            t['exit_time'] = str(d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1])
        all_trades.extend(trades)
        
    all_trades.sort(key=lambda x: x['exit_time'])
    in_range = [t for t in all_trades if start <= t['entry_time'][:10] <= end]
    
    # Calculate monthly compounding
    # Group by month
    monthly = {}
    cap = initial_capital
    for t in in_range:
        m = t['entry_time'][:7]
        if m not in monthly:
            monthly[m] = {'start': cap, 'trades': 0, 'wins': 0, 'pnl': 0.0}
        r = t.get('capital_return', t.get('return', 0))
        pnl = cap * r
        cap += pnl
        monthly[m]['trades'] += 1
        if r > 0: monthly[m]['wins'] += 1
        monthly[m]['pnl'] += pnl
        monthly[m]['end'] = cap
        
    n = len(in_range)
    wins = len([t for t in in_range if t.get('capital_return', t.get('return', 0)) > 0])
    wr = wins / n * 100 if n else 0
    gp = sum(t.get('capital_return', t.get('return', 0)) for t in in_range if t.get('capital_return', t.get('return', 0)) > 0)
    gl = abs(sum(t.get('capital_return', t.get('return', 0)) for t in in_range if t.get('capital_return', t.get('return', 0)) <= 0))
    pf = gp / gl if gl else float('inf')
    
    print(f"\n{'='*75}")
    print(f"  {title} [{start} ~ {end}]")
    print(f"  标的: {symbols} | 初始本金: ${initial_capital:.2f}")
    print(f"{'='*75}")
    print(f"  {'Month':<10} {'Start':>10} {'End':>10} {'PnL':>10} {'Ret':>8} {'Trades':>7} {'WR':>6}")
    print("  " + "-" * 72)
    for m, d in sorted(monthly.items()):
        ret = (d['end'] / d['start'] - 1) * 100
        m_wr = d['wins'] / d['trades'] * 100 if d['trades'] else 0
        print(f"  {m:<10} ${d['start']:>9.2f} ${d['end']:>9.2f} ${d['pnl']:>+9.2f}  {ret:>+7.2f}%  {d['trades']:>6}  {m_wr:>5.1f}%")
    print("  " + "-" * 72)
    print(f"  总笔数: {n} | 胜率: {wr:.1f}% ({wins}W / {n-wins}L) | PF: {pf:.2f}")
    print(f"  期末资金: ${cap:,.2f} | 累计复利总收益: {(cap/initial_capital - 1)*100:+,.2f}%")

print("=" * 80)
print("  【用户指定定制参数回测】")
print("  Taker=0.05% | Maker=0.05% | 滑点=0.02% | 止损滑点=0.05% | 资金费=0.01%/8h")
print("  24h超时 | 5% SL | 4% Trail | 5% TP")
print("=" * 80)

# Run for 2026 Jan-Jul
run_test_period("2026 年 (1.1 ~ 7.31) 实盘 Universe", ['HYPE', 'ZEC', 'ETH'], '2026-01-01', '2026-07-31')

# Run for 2025 H2 (6.1 ~ 12.31)
run_test_period("2025 年下半年 (6.1 ~ 12.31) 实盘 Universe", ['HYPE', 'ZEC', 'ETH'], '2025-06-01', '2025-12-31')

# Run for 2025.6 ~ 2026.8 Full Compound
run_test_period("2025-06 ~ 2026-08 (14个月全量复利)", ['HYPE', 'ZEC', 'ETH'], '2025-06-01', '2026-08-13')

# Run for 2022 Bear Market
run_test_period("2022 年大熊市 (1.1 ~ 12.31) 裸跑单因子", ['BTC', 'ETH'], '2022-01-01', '2022-12-31')
