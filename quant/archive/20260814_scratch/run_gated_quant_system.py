"""
Complete Gated Quantitative System Simulation (2021 ~ 2026)
===========================================================
- Database: D:/XNLH/data/alpha_os.db (Restored, Pure)
- Strategy: oiv_chg_6h (lookback=24, threshold=20)
- RegimeGate: ic_7d > 0.10 AND activity >= 1.452% (No lookahead, strictly causal)
- Engine: PortfolioBacktestEngine + SLTPEngine (Live v1.2 execution model)
- Risk Control: 5% SL, 4% Trail, 5% TP, 24h MaxHold, 10% Kill Switch
"""
import sys, os
sys.path.insert(0, 'd:/XNLH/quant')
sys.stdout.reconfigure(encoding='utf-8')
import sqlite3
import pandas as pd
import numpy as np
from scipy import stats

from trading.signal_builder import build_signal
from backtest.engine import SLTPEngine
from backtest.portfolio_engine import PortfolioBacktestEngine

DB_PATH = 'd:/XNLH/data/alpha_os.db'
INIT_CAP = 547.0

conn = sqlite3.connect(DB_PATH)
ohlcv_raw = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest ORDER BY ts ASC", conn)
conn.close()

symbols = ['HYPE', 'ZEC', 'ETH', 'BTC']
d6_frames = {}

for sym in symbols:
    d = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d is None: continue
    d = d.dropna(subset=['chg'])
    
    # Strictly Causal Rolling 7D (28 bars) IC & Activity
    d['fwd_ret'] = d['close'].shift(-1) / d['close'] - 1
    chg_v = d['chg'].values
    ret_v = d['fwd_ret'].values
    
    ic_7d = []
    act_7d = []
    for i in range(len(d)):
        if i < 28:
            ic_7d.append(np.nan)
            act_7d.append(np.nan)
        else:
            sub_c = chg_v[i-28:i]
            sub_r = ret_v[i-28:i]
            if np.std(sub_c) > 1e-8 and np.std(sub_r) > 1e-8:
                val, _ = stats.spearmanr(sub_c, sub_r)
            else:
                val = 0.0
            ic_7d.append(val)
            act_7d.append(np.mean(np.abs(sub_c)) * 100)
            
    d['ic_7d'] = ic_7d
    d['activity_7d'] = act_7d
    # Causal Gate Condition: evaluated at close of previous bar
    d['gate_pass'] = (d['ic_7d'] > 0.10) & (d['activity_7d'] >= 1.452)
    d['signal_gated'] = d['signal'].copy()
    d['signal_gated'][~d['gate_pass']] = 0
    d6_frames[sym] = d

print("=" * 95)
print("  完整量化体系回测 (信号 + RegimeGate 门控 + SL/TP/Trail + 资金管理)")
print(f"  数据库: D:/XNLH/data/alpha_os.db | 起步本金: ${INIT_CAP} | 杠杆: 1.0x")
print("=" * 95)

# 1. 逐年门控运行效果 (Yearly Gated Breakdown)
print("\n[PART 1: 标的逐年门控实测表现 (RegimeGate 激活)]")

for sym in ['BTC', 'ETH', 'ZEC', 'HYPE']:
    d = d6_frames.get(sym)
    if d is None: continue
    
    eng = SLTPEngine(
        fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
        pos_size=0.33, fee_taker=0.0005, fee_maker=0.0002,
        slippage=0.0005, stop_slippage_mult=3.0,
        funding_rate_per_8h=0.0001, max_hold_hours=24,
        bar_hours=6, bars_per_year=1460, leverage=1.0
    )
    
    stats_g, trades_g, eq_g = eng.run(d[['open', 'high', 'low', 'close']], d['signal_gated'])
    
    df_t = pd.DataFrame(trades_g)
    if not df_t.empty:
        df_t['entry_time'] = [d.index[t['entry_idx']] if t['entry_idx'] < len(d) else None for t in trades_g]
        df_t['year'] = df_t['entry_time'].dt.year
    
    print(f"\n{'─'*95}")
    print(f"  █ 标的: {sym} (全周期门控放行: {len(trades_g)} 笔交易 | 总体胜率: {stats_g.get('WR%',0)}% | PF: {stats_g.get('PF',0)} | 总收益: {stats_g.get('TotalRet%',0):+0.1f}%)")
    print(f"{'─'*95}")
    print(f"  {'年份':<8} {'放行交易':>8} {'胜率':>8} {'PF':>7} {'均盈%':>8} {'均亏%':>8} {'净收益%':>10} {'门控状态/保护作用'}")
    print(f"  " + "-" * 91)
    
    if not df_t.empty:
        for yr in sorted(d.index.year.unique()):
            sub = df_t[df_t['year'] == yr]
            n = len(sub)
            if n > 0:
                w = (sub['return'] > 0).sum()
                wr = w / n * 100
                gp = sub[sub['return'] > 0]['return'].sum()
                gl = abs(sub[sub['return'] <= 0]['return'].sum())
                pf = gp / gl if gl else float('inf')
                avg_w = sub[sub['return'] > 0]['return'].mean() * 100 if w else 0
                avg_l = sub[sub['return'] <= 0]['return'].mean() * 100 if (n-w) else 0
                net_ret = (gp - gl) * 100
                status = "✔ 动量爆发, 大幅盈利" if pf >= 1.5 else ("~ 震荡微利" if pf >= 1.0 else "✘ 局部磨损")
                print(f"  {yr:<8} {n:>8} {wr:>7.1f}% {pf:>7.2f} {avg_w:>+7.2f}% {avg_l:>7.2f}% {net_ret:>+9.2f}%   {status}")
            else:
                print(f"  {yr:<8} {0:>8} {'-':>8} {'-':>7} {'-':>8} {'-':>8} {'0.00%':>10}   🛡️ 门控全休眠 (拦截全部亏损)")

# 2. 实盘 Universe 组合门控回测 (Portfolio Backtest)
print("\n" + "=" * 95)
print("  [PART 2: 实盘 Universe (HYPE + ZEC + ETH) 组合回测 — 完整风控闭环]")
print("=" * 95)

universe_syms = ['HYPE', 'ZEC', 'ETH']
u_frames = {s: d6_frames[s] for s in universe_syms}
min_ts = max([df.index[0] for df in u_frames.values()])

# Build Gated frames
u_gated = {}
for s, df in u_frames.items():
    sub = df[df.index >= min_ts].copy()
    sub['signal'] = sub['signal_gated']
    u_gated[s] = sub

eng_p = PortfolioBacktestEngine(
    weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    initial_capital=INIT_CAP
)

res = eng_p.run(u_gated)
st = res['stats']
tr = res['trades']
eq = res['equity']
ks = res['kill_switch']

wins = len([t for t in tr if t.get('capital_return', 0) > 0])
wr = wins / len(tr) * 100 if tr else 0
gp = sum(t.get('capital_return', 0) for t in tr if t.get('capital_return', 0) > 0)
gl = abs(sum(t.get('capital_return', 0) for t in tr if t.get('capital_return', 0) <= 0))
pf = gp / gl if gl else float('inf')

print(f"\n  实盘组合回测概览 ({eq.index[0].strftime('%Y-%m-%d')} ~ {eq.index[-1].strftime('%Y-%m-%d')}):")
print(f"    初始本金: ${INIT_CAP:.2f} -> 期末资产: ${eq.iloc[-1]:,.2f}")
print(f"    总收益率: {(eq.iloc[-1]/INIT_CAP - 1)*100:+,.1f}%")
print(f"    总交易数: {len(tr)} 笔 (胜 {wins} / 负 {len(tr)-wins})")
print(f"    组合胜率: {wr:.1f}%")
print(f"    Profit Factor: {pf:.2f}")
print(f"    最大回撤: {st.get('MDD%', 0)}%")
print(f"    Kill Switch 触发: {ks['triggers']} 次 (停牌保护 {ks['halted_bars']} bars)")
print(f"    出场分布: {st.get('ExitTypes', {})}")

print(f"\n  标的详细战绩:")
for s in universe_syms:
    s_tr = [t for t in tr if t.get('symbol') == s]
    s_w = len([t for t in s_tr if t.get('capital_return', 0) > 0])
    s_wr = s_w / len(s_tr) * 100 if s_tr else 0
    s_gp = sum(t.get('capital_return', 0) for t in s_tr if t.get('capital_return', 0) > 0)
    s_gl = abs(sum(t.get('capital_return', 0) for t in s_tr if t.get('capital_return', 0) <= 0))
    s_pf = s_gp / s_gl if s_gl else float('inf')
    print(f"    - {s:<5}: {len(s_tr):>4} 笔 | 胜率: {s_wr:>5.1f}% | PF: {s_pf:>5.2f} | 净贡献: {(s_gp-s_gl)*100:>+7.2f}%")

print("\n" + "=" * 95)
