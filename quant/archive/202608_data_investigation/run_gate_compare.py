"""不同门控组合的回测对比"""
import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

import sqlite3, pandas as pd, numpy as np
from scipy.stats import spearmanr
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
from trading.strategy_config import UNIVERSE as SYMBOLS
ACT = 0.014516

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33, fee=0.0005, slippage=0.0001,
    max_hold_hours=24, bar_hours=6,
    fee_taker=0.0005, fee_maker=0.0002,
    funding_rate_per_8h=0.0001, stop_slippage_mult=3.0, leverage=1.0,
)

conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

print("预计算...")
sym_data = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None: continue
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    ic7 = pd.Series(np.nan, index=d6.index)
    p7 = pd.Series(np.nan, index=d6.index)
    ic30 = pd.Series(np.nan, index=d6.index)
    for i in range(28, len(d6)):
        recent = d6.iloc[i-28:i]
        vr = recent.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(vr) >= 15:
            a, b = spearmanr(vr['oi_chg'], vr['fwd_ret'])
            ic7.iloc[i] = a if not np.isnan(a) else 0
            p7.iloc[i] = b if not np.isnan(b) else 1
        av = d6.dropna(subset=['oi_chg', 'fwd_ret'])
        av = av[av.index < d6.index[i]]
        if len(av) >= 28:
            c, _ = spearmanr(av['oi_chg'], av['fwd_ret'])
            ic30.iloc[i] = c if not np.isnan(c) else 0
    
    sym_data[sym] = {'d6': d6, 'ic7': ic7, 'p7': p7, 'ic30': ic30, 'act': d6['activity']}

# 跑回测
engine = SLTPEngine(**ENGINE_PARAMS)
all_trades = []
for sym in SYMBOLS:
    if sym not in sym_data: continue
    d6 = sym_data[sym]['d6']
    signal = d6['signal'].astype(int)
    _, trades, _ = engine.run(d6, signal)
    for t in trades:
        t['symbol'] = sym
        all_trades.append(t)

def analyze(trades, label):
    n = len(trades)
    if n == 0:
        print(f"  {label:<45} {0:>5}")
        return
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    wr = wins / n * 100
    tot = sum(t.get('capital_return', 0) for t in trades) * 100
    avg = np.mean([t.get('capital_return', 0) for t in trades]) * 100
    gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    print(f"  {label:<45} {n:>5} {wr:>5.1f}% {avg:>7.2f}% {tot:>8.2f}% {pf:>6.2f}")

def simulate_gate(obs_bars, use_7d, use_p, use_30d_floor, use_activity):
    """模拟门控, 返回每笔交易是否允许"""
    gate = {}
    for sym in SYMBOLS:
        if sym not in sym_data: continue
        d = sym_data[sym]
        n = len(d['d6'])
        can = [False] * n
        state = 'DORMANT'
        obs_count = 0
        for i in range(n):
            ic7 = d['ic7'].iloc[i] if not np.isnan(d['ic7'].iloc[i]) else 0
            p7 = d['p7'].iloc[i] if not np.isnan(d['p7'].iloc[i]) else 1
            ic30 = d['ic30'].iloc[i] if not np.isnan(d['ic30'].iloc[i]) else 0
            act = d['act'].iloc[i] if not np.isnan(d['act'].iloc[i]) else 0
            
            checks = []
            if use_7d: checks.append(ic7 > 0.10)
            if use_p: checks.append(p7 < 0.1)
            if use_30d_floor: checks.append(ic30 > -0.05)
            if use_activity: checks.append(act >= ACT)
            
            both_pass = all(checks) if checks else True
            
            if obs_bars == 0:
                can[i] = both_pass
            else:
                if state == 'DORMANT':
                    if both_pass:
                        state = 'OBSERVING'
                        obs_count = 1
                elif state == 'OBSERVING':
                    if both_pass:
                        obs_count += 1
                        if obs_count >= obs_bars:
                            state = 'ACTIVE'
                            can[i] = True
                    else:
                        state = 'DORMANT'
                        obs_count = 0
                elif state == 'ACTIVE':
                    if both_pass:
                        can[i] = True
                    else:
                        state = 'DORMANT'
                        obs_count = 0
        gate[sym] = can
    return gate

def filter_trades(gate):
    out = []
    for t in all_trades:
        sym = t['symbol']
        idx = t['entry_idx']
        if sym in gate and idx < len(gate[sym]) and gate[sym][idx]:
            out.append(t)
    return out

print(f"\n{'='*90}")
print(f"  不同门控组合对比 (总 {len(all_trades)} 笔, 原始 PF 4.11)")
print(f"{'='*90}")
print(f"  {'组合':<45} {'笔数':>5} {'胜率':>6} {'平均':>8} {'总收益':>10} {'PF':>6}")
print("-" * 90)

analyze(all_trades, "0. 原始 (无门控)")

# 用户要求: 只看 7D > 0.10, 无 p, 无 30D, 无观察期, 无活跃度
g = simulate_gate(obs_bars=0, use_7d=True, use_p=False, use_30d_floor=False, use_activity=False)
analyze(filter_trades(g), "1. 仅 7D>0.10 (无p无30D无OI无观察)")

# 加活跃度
g = simulate_gate(obs_bars=0, use_7d=True, use_p=False, use_30d_floor=False, use_activity=True)
analyze(filter_trades(g), "2. 7D>0.10 + OI活跃度")

# 加 p 值
g = simulate_gate(obs_bars=0, use_7d=True, use_p=True, use_30d_floor=False, use_activity=False)
analyze(filter_trades(g), "3. 7D>0.10 + p<0.1")

# 加 30D floor
g = simulate_gate(obs_bars=0, use_7d=True, use_p=False, use_30d_floor=True, use_activity=False)
analyze(filter_trades(g), "4. 7D>0.10 + 30D>-0.05")

# 全部 IC 条件 (无观察期)
g = simulate_gate(obs_bars=0, use_7d=True, use_p=True, use_30d_floor=True, use_activity=True)
analyze(filter_trades(g), "5. 7D>0.10+p<0.1+30D>-0.05+OI (无观察)")

# 全部 + 24h 观察期
g = simulate_gate(obs_bars=4, use_7d=True, use_p=True, use_30d_floor=True, use_activity=True)
analyze(filter_trades(g), "6. 全部条件 + 24h观察期")

# 全部 + 48h 观察期
g = simulate_gate(obs_bars=8, use_7d=True, use_p=True, use_30d_floor=True, use_activity=True)
analyze(filter_trades(g), "7. 全部条件 + 48h观察期")

# 用户最想要的: 7D>0.10 + OI, 无观察期
g = simulate_gate(obs_bars=0, use_7d=True, use_p=False, use_30d_floor=False, use_activity=True)
analyze(filter_trades(g), "8. 7D>0.10 + OI (无p无30D无观察)")

# 7D>0.10 + OI + 24h观察
g = simulate_gate(obs_bars=4, use_7d=True, use_p=False, use_30d_floor=False, use_activity=True)
analyze(filter_trades(g), "9. 7D>0.10 + OI + 24h观察期")

# 7D>0.10 + OI + 48h观察
g = simulate_gate(obs_bars=8, use_7d=True, use_p=False, use_30d_floor=False, use_activity=True)
analyze(filter_trades(g), "10. 7D>0.10 + OI + 48h观察期")
