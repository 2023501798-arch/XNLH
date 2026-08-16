"""
三标的组合回测 — PortfolioBacktestEngine (模拟实盘)
HYPE + ZEC + ETH, 等权, RegimeGate 门控, 1.1~7.31
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
os.environ['XNLH_DATA_DIR'] = 'd:/XNLH/data'

import sqlite3, pandas as pd, numpy as np, math
from scipy.stats import spearmanr
from backtest.portfolio_engine import PortfolioBacktestEngine
from trading.signal_builder import build_signal
from trading.strategy_config import get_step_size, get_min_qty, get_min_cost

DB_ALPHA = 'd:/XNLH/data/alpha_os.db'
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

SYMBOLS = ['HYPE', 'ZEC', 'ETH']
WEIGHTS = {'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3}

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print("预计算信号 + IC + 活跃度...")
data_dict = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    
    signal_gated = d6['signal'].astype(int).copy()
    for i in range(len(d6)):
        if signal_gated.iloc[i] != 0:
            ic = ic_7d.iloc[i]
            act = d6['activity'].iloc[i]
            if np.isnan(ic) or np.isnan(act) or not (ic > IC_THRESHOLD and act >= ACTIVITY_THRESHOLD):
                signal_gated.iloc[i] = 0
    
    d6['signal'] = signal_gated
    # 只保留 HYPE 有数据的时段（三标的同时存在）
    mask = d6.index >= pd.Timestamp('2025-06-01', tz='UTC')
    d6 = d6[mask].copy()
    data_dict[sym] = d6
    print(f"  {sym}: {len(d6)} bars, 门控后 LONG={int((signal_gated[mask]==1).sum())} SHORT={int((signal_gated[mask]==-1).sum())}")

engine = PortfolioBacktestEngine(
    weights=WEIGHTS,
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
    stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    max_positions=3, sweep_last_position=True, sweep_reserve=0.98,
    kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
    kill_switch_cooldown_bars=2, initial_capital=547.4,
)

result = engine.run(data_dict)
trades_all = result['trades']
equity_all = result['equity']
ks = result['kill_switch']

# 筛选 1.1~7.31
start = pd.Timestamp('2026-01-01', tz='UTC')
end = pd.Timestamp('2026-07-31 23:59:59', tz='UTC')

trades = []
for t in trades_all:
    sym = t['symbol']
    entry_ts = data_dict[sym].index[t['entry_idx']] if t['entry_idx'] < len(data_dict[sym]) else None
    if entry_ts and start <= entry_ts <= end:
        t['entry_ts'] = entry_ts
        t['exit_ts'] = data_dict[sym].index[t['exit_idx']] if t['exit_idx'] < len(data_dict[sym]) else None
        trades.append(t)

start_idx = next((i for i, ts in enumerate(equity_all.index) if ts >= start), 0)
end_idx = next((i for i, ts in enumerate(equity_all.index) if ts > end), len(equity_all)-1)
start_equity = equity_all.iloc[start_idx]
end_equity = equity_all.iloc[end_idx]

# 绩效
n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl > 0 else float('inf')

print(f"\n{'='*70}")
print(f"  PortfolioBacktestEngine — HYPE+ZEC+ETH (1.1~7.31)")
print(f"{'='*70}")
print(f"  笔数: {n}")
print(f"  胜率: {wins/n*100:.1f}%" if n else "  胜率: N/A")
print(f"  PF: {pf:.2f}")
print(f"  KillSwitch: 触发{ks['triggers']}次, 停机{ks['halted_bars']}bars")
print(f"  1.1 权益: ${start_equity:.2f}")
print(f"  7.31 权益: ${end_equity:.2f}")
print(f"  区间复利: {(end_equity/start_equity - 1)*100:.2f}%")

print(f"\n--- 按标的 ---")
for sym in SYMBOLS:
    sub = [t for t in trades if t['symbol'] == sym]
    if not sub:
        print(f"  {sym}: 0笔")
        continue
    sw = len([t for t in sub if t.get('capital_return', 0) > 0])
    st = sum(t.get('capital_return', 0) for t in sub)
    print(f"  {sym}: {len(sub)}笔 胜率{sw/len(sub)*100:.1f}% 收益{st*100:.2f}%")

# 按月
print(f"\n--- 按月 ---")
print(f"  {'月份':<8} {'笔数':>4} {'胜率':>6} {'月收益%':>10} {'权益$':>12}")
print("  " + "-" * 45)
monthly = pd.DataFrame([{'ts': t['entry_ts'], 'ret': t.get('capital_return', 0)} for t in trades])
monthly['month'] = pd.to_datetime(monthly['ts']).dt.strftime('%Y-%m')
for month, group in monthly.groupby('month'):
    mn = len(group)
    mw = len(group[group['ret'] > 0])
    mr = sum(group['ret']) * 100
    # 找该月末的 equity
    m_end = pd.Timestamp(month + '-01', tz='UTC') + pd.DateOffset(months=1)
    m_idx = next((i for i, ts in enumerate(equity_all.index) if ts >= m_end), len(equity_all)-1)
    m_eq = equity_all.iloc[m_idx]
    print(f"  {month:<8} {mn:>4} {mw/mn*100:>5.1f}% {mr:>9.2f}% {m_eq:>11.2f}")

# 逐笔
print(f"\n--- 逐笔明细 ({n}笔) ---")
print(f"{'#':>4} {'标的':<5} {'方向':<6} {'入场时间':<20} {'出场时间':<20} {'类型':<16} {'净收益%':>9} {'权益$':>10}")
print("-" * 100)
trades_sorted = sorted(trades, key=lambda t: (t.get('exit_idx', 0), t.get('entry_idx', 0)))
for i, t in enumerate(trades_sorted, 1):
    sym = t['symbol']
    d = 'LONG' if t['direction'] == 1 else 'SHORT'
    et = str(t.get('entry_ts', ''))[:19]
    xt = str(t.get('exit_ts', ''))[:19]
    xt2 = t.get('exit_type', '')[:14]
    r = t.get('capital_return', 0) * 100
    eq_i = min(t['exit_idx'], len(equity_all)-1)
    eq = equity_all.iloc[eq_i]
    print(f"{i:>4} {sym:<5} {d:<6} {et:<20} {xt:<20} {xt2:<16} {r:>8.2f}% {eq:>9.2f}")
