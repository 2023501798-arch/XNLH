"""
当前实盘 Universe: HYPE + ZEC + ETH 全风控回测
================================================================
测试当前实盘的正式 Universe (HYPE + ZEC + ETH, 各 1/3 等权)
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

from trading.signal_builder import build_signal
from backtest.portfolio_engine import PortfolioBacktestEngine
from config.paths import DB_ALPHA_OS

conn = sqlite3.connect(DB_ALPHA_OS)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

SYMBOLS = ['HYPE', 'ZEC', 'ETH']
WEIGHTS = {'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3}

data_dict = {}
IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-1) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # 7D Rolling IC
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    d6['ic_7d'] = ic_7d
    
    # RegimeGate 门控过滤
    sig_gated = d6['signal'].copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic_val = d6['ic_7d'].iloc[i]
            act_val = d6['activity'].iloc[i]
            if np.isnan(ic_val) or np.isnan(act_val) or not (ic_val > IC_THRESHOLD and act_val >= ACTIVITY_THRESHOLD):
                sig_gated.iloc[i] = 0
    d6['signal'] = sig_gated
    data_dict[sym] = d6

# 启动全风控组合回测引擎
engine = PortfolioBacktestEngine(
    weights=WEIGHTS,
    fixed_sl=0.05,
    trailing_sl=0.04,
    take_profit=0.05,
    fee_taker=0.0005,
    fee_maker=0.0002,
    slippage=0.0005,
    stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24,
    bar_hours=6,
    max_positions=3,
    sweep_last_position=True,
    sweep_reserve=0.98,
    kill_switch_dd=0.10,          # 10% 组合回撤熔断
    kill_switch_daily_loss=0.05,   # 5% 单日亏损熔断
    kill_switch_cooldown_bars=2,   # 熔断冷却 2 根 bar (12 小时)
    initial_capital=547.4,
)

res = engine.run(data_dict)
trades = res['trades']
equity = res['equity']
ks = res['kill_switch']
stats = res['stats']

n = len(trades)
wins = len([t for t in trades if t.get('capital_return', 0) > 0])
gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl > 0 else 0
wr = wins / n * 100 if n > 0 else 0
ret_pct = (equity.iloc[-1] / 547.4 - 1) * 100

print("=" * 88)
print("  【当前实盘正式 Universe 全风控回测】 HYPE + ZEC + ETH (全量时间段)")
print("=" * 88)
print(f"  初始资金:       $547.40")
print(f"  期末权益:       ${equity.iloc[-1]:.2f}")
print(f"  累计收益率:     {ret_pct:+.2f}%")
print(f"  总交易笔数:     {n} 笔 (胜 {wins} / 负 {n-wins})")
print(f"  胜率 (WR):      {wr:.1f}%")
print(f"  盈亏比 (PF):    {pf:.2f}")
print(f"  最大回撤 (MDD): {stats.get('MDD%', 'N/A')}%")
print(f"  夏普比率:       {stats.get('Sharpe', 'N/A')}")
print(f"  熔断触发次数:   {ks['triggers']} 次")

print(f"\n  分标的表现:")
for sym in SYMBOLS:
    st = [t for t in trades if t.get('symbol') == sym]
    if not st:
        continue
    sw = len([t for t in st if t.get('capital_return', 0) > 0])
    s_ret = sum(t.get('capital_return', 0) for t in st) * 100
    print(f"    {sym:<6}: 交易 {len(st):<4} 笔 | 胜率 {sw/len(st)*100:>5.1f}% | 贡献收益 {s_ret:>+7.2f}%")

print(f"\n  分年份统计:")
yearly = {}
for t in trades:
    ei = t.get('entry_idx', 0)
    sym = t['symbol']
    if sym in data_dict and ei < len(data_dict[sym]):
        ts = data_dict[sym].index[ei]
        yr = str(ts.year)
    else:
        yr = 'unknown'
    if yr not in yearly:
        yearly[yr] = {'trades': 0, 'wins': 0, 'ret': 0}
    yearly[yr]['trades'] += 1
    if t.get('capital_return', 0) > 0:
        yearly[yr]['wins'] += 1
    yearly[yr]['ret'] += t.get('capital_return', 0)

for yr in sorted(yearly.keys()):
    d = yearly[yr]
    wr_y = d['wins'] / d['trades'] * 100 if d['trades'] > 0 else 0
    print(f"    {yr} 年: 交易 {d['trades']:<4} 笔 | 胜率 {wr_y:>5.1f}% | 贡献收益 {d['ret']*100:>+7.2f}%")
print("=" * 88)
