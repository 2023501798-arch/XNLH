"""
2022-01-01 至 2025-05-31 全量实盘级回测 (数据源: D:/XNLH/data/alpha_os.db)
========================================================================
测试内容:
1. 单标的单独回测 (BTC / ETH / ZEC) — Raw 原始 vs Gated 门控
2. 多资产组合实盘全风控回测 (BTC+ETH / ETH+ZEC / BTC+ETH+ZEC)
   - 包含: RegimeGate + 10%回撤熔断 + 5%日损熔断 + 12h冷却 + 5%TP + 5%SL + 4%Trail + 24h出场
   - 摩擦: Taker 0.05% + Maker 0.02% + 滑点 0.05% (止损0.15%) + 8H资金费 0.01%
"""
import sys, os
sys.stdout.reconfigure(encoding='utf-8')
sys.path.insert(0, 'd:/XNLH/quant')

import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine
from backtest.portfolio_engine import PortfolioBacktestEngine
from config.paths import DB_ALPHA_OS

START_DATE = '2022-01-01'
END_DATE = '2025-05-31 23:59:59'

conn = sqlite3.connect(DB_ALPHA_OS)
ohlcv_raw = pd.read_sql(f"SELECT * FROM ohlcv_1h WHERE ts >= '{START_DATE}' AND ts <= '{END_DATE}'", conn)
oi_raw = pd.read_sql(f"SELECT * FROM open_interest WHERE ts >= '{START_DATE}' AND ts <= '{END_DATE}'", conn)
conn.close()

V18_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6, bars_per_year=1460,
    pos_size=0.33, leverage=1.0,
)

single_engine = SLTPEngine(**V18_PARAMS)

IC_THRESHOLD = 0.10
ACTIVITY_THRESHOLD = 0.014516

print("=" * 92)
print(f"  【全量回测报告】 2022-01-01 至 2025-05-31 (共 3.4 年 / 41 个月)")
print(f"  数据源: D:/XNLH/data/alpha_os.db (纯正币安合约 K 线 + OI)")
print("=" * 92)

# ==============================================================================
# 1. 单标的独立表现
# ==============================================================================
print("\n" + "=" * 92)
print("  一、 单标的独立表现 (SLTPEngine v1.2 撮合)")
print("=" * 92)
print(f"{'标的':<6} | {'6H IC':<8} | {'Raw交易':<8} {'Raw胜率':<8} {'Raw收益':<9} {'Raw PF':<7} | {'Gated交易':<10} {'Gated胜率':<10} {'Gated收益':<10} {'Gated PF':<9} | {'门控拦截率':<8}")
print("-" * 92)

processed_data = {}

for sym in ['BTC', 'ETH', 'ZEC']:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-1) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    # 7D 滚动 IC
    ic_7d = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        chunk = d6.iloc[i-28:i]
        v = chunk.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(v) >= 15:
            ic, _ = spearmanr(v['oi_chg'], v['fwd_ret'])
            ic_7d.iloc[i] = ic if not np.isnan(ic) else 0
    d6['ic_7d'] = ic_7d
    
    # 全量 6H IC
    valid = d6.dropna(subset=['oi_chg', 'fwd_ret'])
    full_ic, _ = spearmanr(valid['oi_chg'], valid['fwd_ret'])
    
    # Raw 回测
    _, trades_raw, eq_raw = single_engine.run(d6, d6['signal'])
    n_r = len(trades_raw)
    w_r = len([t for t in trades_raw if t['net_return'] > 0])
    wr_r = w_r / n_r * 100 if n_r else 0
    gp_r = sum(t['capital_return'] for t in trades_raw if t['capital_return'] > 0)
    gl_r = abs(sum(t['capital_return'] for t in trades_raw if t['capital_return'] <= 0))
    pf_r = gp_r / gl_r if gl_r else 0
    ret_r = sum(t['capital_return'] for t in trades_raw) * 100
    
    # Gated 回测
    sig_gated = d6['signal'].copy()
    for i in range(len(d6)):
        if sig_gated.iloc[i] != 0:
            ic_val = d6['ic_7d'].iloc[i]
            act_val = d6['activity'].iloc[i]
            if np.isnan(ic_val) or np.isnan(act_val) or not (ic_val > IC_THRESHOLD and act_val >= ACTIVITY_THRESHOLD):
                sig_gated.iloc[i] = 0
    d6['signal'] = sig_gated
    processed_data[sym] = d6
    
    _, trades_g, eq_g = single_engine.run(d6, sig_gated)
    n_g = len(trades_g)
    w_g = len([t for t in trades_g if t['net_return'] > 0])
    wr_g = w_g / n_g * 100 if n_g else 0
    gp_g = sum(t['capital_return'] for t in trades_g if t['capital_return'] > 0)
    gl_g = abs(sum(t['capital_return'] for t in trades_g if t['capital_return'] <= 0))
    pf_g = gp_g / gl_g if gl_g else 0
    ret_g = sum(t['capital_return'] for t in trades_g) * 100
    
    blocked_rate = (n_r - n_g) / n_r * 100 if n_r else 0
    print(f"{sym:<6} | {full_ic:>+7.4f} | {n_r:<8} {wr_r:>5.1f}%  {ret_r:>+7.1f}% {pf_r:>6.2f} | {n_g:<10} {wr_g:>5.1f}%    {ret_g:>+7.1f}%   {pf_g:>6.2f}  | {blocked_rate:>6.1f}%")

# ==============================================================================
# 2. 组合实盘级全风控回测
# ==============================================================================
print("\n" + "=" * 92)
print("  二、 组合全风控实盘级撮合 (含熔断、日损、保证金、出场管理)")
print("=" * 92)

combos = [
    ("BTC + ETH (各 50%)", {'BTC': 0.5, 'ETH': 0.5}, ['BTC', 'ETH']),
    ("ETH + ZEC (各 50%)", {'ETH': 0.5, 'ZEC': 0.5}, ['ETH', 'ZEC']),
    ("BTC + ETH + ZEC (等权 1/3)", {'BTC': 1/3, 'ETH': 1/3, 'ZEC': 1/3}, ['BTC', 'ETH', 'ZEC']),
]

for title, weights, sym_list in combos:
    sub_dict = {s: processed_data[s] for s in sym_list if s in processed_data}
    
    port_engine = PortfolioBacktestEngine(
        weights=weights,
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        fee_taker=0.0005, fee_maker=0.0002, slippage=0.0005,
        stop_slippage_mult=3.0, funding_rate_per_8h=0.0001,
        max_hold_hours=24, bar_hours=6,
        max_positions=len(sym_list),
        sweep_last_position=True, sweep_reserve=0.98,
        kill_switch_dd=0.10, kill_switch_daily_loss=0.05,
        kill_switch_cooldown_bars=2, initial_capital=547.4,
    )
    
    res = port_engine.run(sub_dict)
    trades = res['trades']
    equity = res['equity']
    ks = res['kill_switch']
    stats = res['stats']
    
    n = len(trades)
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    wr = wins / n * 100 if n > 0 else 0
    gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else 0
    ret_pct = (equity.iloc[-1] / 547.4 - 1) * 100
    
    print(f"\n>> 【{title}】")
    print(f"  初始资金:   $547.40   ->   期末权益: ${equity.iloc[-1]:.2f} (累计收益: {ret_pct:+.2f}%)")
    print(f"  交易总数:   {n} 笔 (胜 {wins} / 负 {n-wins}) | 胜率: {wr:.1f}% | PF: {pf:.2f}")
    print(f"  最大回撤:   {stats.get('MDD%', 'N/A')}% | 夏普比率: {stats.get('Sharpe', 'N/A')}")
    print(f"  熔断触发:   {ks['triggers']} 次 | 累计停机冷却: {ks['halted_bars']*6} 小时")
    
    # 逐年拆解
    yearly = {}
    for t in trades:
        ei = t.get('entry_idx', 0)
        sym = t['symbol']
        if sym in sub_dict and ei < len(sub_dict[sym]):
            yr = str(sub_dict[sym].index[ei].year)
        else:
            yr = 'unknown'
        if yr not in yearly:
            yearly[yr] = {'trades': 0, 'wins': 0, 'ret': 0}
        yearly[yr]['trades'] += 1
        if t.get('capital_return', 0) > 0:
            yearly[yr]['wins'] += 1
        yearly[yr]['ret'] += t.get('capital_return', 0)
    
    print("  逐年统计:")
    for yr in sorted(yearly.keys()):
        d = yearly[yr]
        w_pct = d['wins'] / d['trades'] * 100 if d['trades'] else 0
        print(f"    - {yr} 年: {d['trades']:<4} 笔 | 胜率 {w_pct:>5.1f}% | 收益贡献 {d['ret']*100:>+7.2f}%")

print("\n" + "=" * 92)
