"""
Complete Multi-Dimensional Backtest Suite
=========================================
Database: D:/XNLH/data/alpha_os.db (Restored, 100% Original)
Engine:   SLTPEngine (v1.2 Live Parameters) + PortfolioBacktestEngine
Signals:  build_signal (Physics-identical, oiv_chg_6h)
Regime:   RegimeGate (ic_7d > 0.10 AND activity >= 1.452%)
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

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0005, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold_hours=24, bar_hours=6,
    bars_per_year=1460, leverage=1.0,
)

conn = sqlite3.connect(DB_PATH)
ohlcv_raw = pd.read_sql("SELECT ts, symbol, open, high, low, close FROM ohlcv_1h ORDER BY ts ASC", conn)
oi_raw = pd.read_sql("SELECT ts, symbol, oi_value FROM open_interest ORDER BY ts ASC", conn)
conn.close()

symbols = ['HYPE', 'ZEC', 'ETH', 'BTC']
d6_frames = {}

for sym in symbols:
    d = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d is not None:
        d = d.dropna(subset=['chg'])
        
        # Calculate 7D IC & Activity for RegimeGate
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
        d['gate_pass'] = (d['ic_7d'] > 0.10) & (d['activity_7d'] >= 1.452)
        d['signal_gated'] = d['signal'].copy()
        d['signal_gated'][~d['gate_pass']] = 0
        
        d6_frames[sym] = d

print("=" * 90)
print("  XNLH 全标的 & 全周期多维回测审计 (数据库: D:/XNLH/data/alpha_os.db)")
print(f"  初始资金: ${INIT_CAP} | 杠杆: 1.0x | 费率: Taker 5bps / Maker 2bps | 止损滑点: 3x")
print("=" * 90)

# ==============================================================================
# 1. 单标的独立回测 (Single Asset Performance)
# ==============================================================================
print("\n" + "=" * 90)
print("  [PART 1: 单标的独立回测 — 裸跑 vs RegimeGate 门控]")
print("=" * 90)

periods = [
    ('全量历史周期 (Full)', lambda df: df),
    ('历史样本外 (2022-01 ~ 2025-05)', lambda df: df[(df.index >= '2022-01-01') & (df.index < '2025-06-01')]),
    ('实盘运行窗口 (2025-06 ~ 2026-08)', lambda df: df[df.index >= '2025-06-01']),
]

for sym in symbols:
    d = d6_frames.get(sym)
    if d is None: continue
    
    print(f"\n{'─'*90}")
    print(f"  █ 标的: {sym} (全周期 {len(d)} 根 6H Bar | {d.index[0].strftime('%Y-%m-%d')} ~ {d.index[-1].strftime('%Y-%m-%d')})")
    print(f"{'─'*90}")
    print(f"  {'时段':<30} {'模式':<10} {'交易':>5} {'胜率':>7} {'PF':>6} {'Sharpe':>7} {'总收益%':>10} {'MDD%':>8}")
    print(f"  " + "-" * 86)
    
    for p_name, p_filter in periods:
        sub = p_filter(d)
        if len(sub) < 30: continue
        
        # 模式 A: 裸跑 (No Gate)
        eng_raw = SLTPEngine(**ENGINE_PARAMS)
        s_raw, t_raw, _ = eng_raw.run(sub[['open', 'high', 'low', 'close']], sub['signal'])
        
        # 模式 B: 门控 (RegimeGate)
        eng_gate = SLTPEngine(**ENGINE_PARAMS)
        s_gate, t_gate, _ = eng_gate.run(sub[['open', 'high', 'low', 'close']], sub['signal_gated'])
        
        print(f"  {p_name:<30} {'裸跑':<10} {len(t_raw):>5} {s_raw.get('WR%',0):>6.1f}% {s_raw.get('PF',0):>6.2f} {s_raw.get('Sharpe',0):>7.2f} {s_raw.get('TotalRet%',0):>+9.1f}% {s_raw.get('MDD%',0):>7.1f}%")
        print(f"  {' ':30} {'RegimeGate':<10} {len(t_gate):>5} {s_gate.get('WR%',0):>6.1f}% {s_gate.get('PF',0):>6.2f} {s_gate.get('Sharpe',0):>7.2f} {s_gate.get('TotalRet%',0):>+9.1f}% {s_gate.get('MDD%',0):>7.1f}%")

# ==============================================================================
# 2. 实盘 Universe 组合回测 (Portfolio Backtest Engine)
# ==============================================================================
print("\n" + "=" * 90)
print("  [PART 2: 实盘当前 Universe 组合回测 (HYPE + ZEC + ETH, 等权 1/3, 本金 $547)]")
print("=" * 90)

universe_syms = ['HYPE', 'ZEC', 'ETH']
u_frames = {s: d6_frames[s] for s in universe_syms if s in d6_frames}

# 对齐公共时段
all_idx = sorted(list(set.union(*[set(df.index) for df in u_frames.values()])))
min_ts = max([df.index[0] for df in u_frames.values()])
print(f"  组合共同数据起点: {min_ts.strftime('%Y-%m-%d %H:%M:%S')} UTC (受限于 HYPE 上线时间)")

# 组合 A: 裸跑组合
eng_p_raw = PortfolioBacktestEngine(
    weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    initial_capital=INIT_CAP
)
res_raw = eng_p_raw.run({s: df[df.index >= min_ts] for s, df in u_frames.items()})

# 组合 B: 门控组合 (RegimeGate)
u_gated_frames = {}
for s, df in u_frames.items():
    sub = df[df.index >= min_ts].copy()
    sub['signal'] = sub['signal_gated']
    u_gated_frames[s] = sub

eng_p_gate = PortfolioBacktestEngine(
    weights={'HYPE': 1/3, 'ZEC': 1/3, 'ETH': 1/3},
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    initial_capital=INIT_CAP
)
res_gate = eng_p_gate.run(u_gated_frames)

for label, res in [('组合 A: 裸跑 (No Gate)', res_raw), ('组合 B: 门控 (RegimeGate 过滤)', res_gate)]:
    st = res['stats']
    tr = res['trades']
    eq = res['equity']
    ks = res['kill_switch']
    
    wins = len([t for t in tr if t.get('capital_return', 0) > 0])
    wr = wins / len(tr) * 100 if tr else 0
    gp = sum(t.get('capital_return', 0) for t in tr if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in tr if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    
    print(f"\n  --- {label} ---")
    print(f"  回测周期: {eq.index[0].strftime('%Y-%m-%d')} ~ {eq.index[-1].strftime('%Y-%m-%d')} ({len(eq)} 根 6H Bar)")
    print(f"  初始资金: ${INIT_CAP:.2f} -> 期末净值: ${eq.iloc[-1]:,.2f} (总收益: {(eq.iloc[-1]/INIT_CAP-1)*100:+.1f}%)")
    print(f"  交易总数: {len(tr)} 笔 (胜 {wins} / 负 {len(tr)-wins})")
    print(f"  胜率 WR : {wr:.1f}%")
    print(f"  Profit Factor: {pf:.2f}")
    print(f"  Sharpe  : {st.get('Sharpe', 0)}")
    print(f"  最大回撤 MDD: {st.get('MDD%', 0)}% (最低净值: ${eq.min():,.2f}, 峰值净值: ${eq.max():,.2f})")
    print(f"  Kill Switch 触发: {ks['triggers']} 次 (停牌 {ks['halted_bars']} bars)")
    print(f"  出场类型分布: {st.get('ExitTypes', {})}")
    
    # 标的贡献拆解
    print(f"  各标的成交明细:")
    for s in universe_syms:
        s_tr = [t for t in tr if t.get('symbol') == s]
        s_wins = len([t for t in s_tr if t.get('capital_return', 0) > 0])
        s_wr = s_wins / len(s_tr) * 100 if s_tr else 0
        s_gp = sum(t.get('capital_return', 0) for t in s_tr if t.get('capital_return', 0) > 0)
        s_gl = abs(sum(t.get('capital_return', 0) for t in s_tr if t.get('capital_return', 0) <= 0))
        s_pf = s_gp / s_gl if s_gl > 0 else float('inf')
        print(f"    - {s:<5}: {len(s_tr):>4} 笔交易 | 胜率={s_wr:>5.1f}% | PF={s_pf:>5.2f} | 净贡献={(s_gp-s_gl)*100:>+7.2f}%")

print("\n" + "=" * 90)
print("  回测审计完成。")
print("=" * 90)
