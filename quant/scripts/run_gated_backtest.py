"""
全量回测 + RegimeGate 完整状态机模拟
模拟: OI 活跃度 + IC 门控 + 48h 观察期 → 看最终剩多少交易
"""
import sys, os
sys.path.insert(0, '/opt/xnlh')
os.environ['XNLH_DATA_DIR'] = '/opt/xnlh/data'

import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr
from backtest.engine import SLTPEngine
from trading.signal_builder import build_signal

DB_ALPHA = '/opt/xnlh/data/alpha_os.db'
from trading.strategy_config import UNIVERSE as SYMBOLS
IC_THRESHOLD = 0.10
IC_P_THRESHOLD = 0.1
IC_30D_FLOOR = -0.05
ACTIVITY_THRESHOLD = 0.014516
OBSERVATION_BARS = 8  # 48h / 6h = 8 bars

ENGINE_PARAMS = dict(
    fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05,
    pos_size=0.33, fee=0.0005, slippage=0.0001,
    max_hold_hours=24, bar_hours=6,
    fee_taker=0.0005, fee_maker=0.0002,
    funding_rate_per_8h=0.0001, stop_slippage_mult=3.0, leverage=1.0,
)

# 加载数据
conn = sqlite3.connect(DB_ALPHA)
ohlcv_raw = pd.read_sql("SELECT * FROM ohlcv_1h", conn)
oi_raw = pd.read_sql("SELECT * FROM open_interest", conn)
conn.close()

# 预计算每个标的的 IC + 活跃度序列
print("预计算 IC + OI 活跃度序列...")

def calc_full_metrics(d6, sym):
    """计算每个 bar 的: 7D IC, 7D p, 30D IC, 30D p, OI 活跃度"""
    d6 = d6.copy()
    d6['oi_chg'] = d6['oiv'].pct_change(1)
    d6['fwd_ret'] = d6['close'].shift(-6) / d6['close'] - 1
    d6['activity'] = d6['oi_chg'].abs().rolling(28).mean()
    
    ic_7d = pd.Series(np.nan, index=d6.index)
    p_7d = pd.Series(np.nan, index=d6.index)
    ic_30d = pd.Series(np.nan, index=d6.index)
    p_30d = pd.Series(np.nan, index=d6.index)
    
    valid_data = d6.dropna(subset=['oi_chg', 'fwd_ret'])
    
    for i in range(28, len(d6)):
        # 7D IC
        recent = d6.iloc[i-28:i]
        vr = recent.dropna(subset=['oi_chg', 'fwd_ret'])
        if len(vr) >= 15:
            ic7, p7 = spearmanr(vr['oi_chg'], vr['fwd_ret'])
            ic_7d.iloc[i] = ic7 if not np.isnan(ic7) else 0
            p_7d.iloc[i] = p7 if not np.isnan(p7) else 1
        
        # 30D IC (全部可用历史, 排除当前 bar)
        av = valid_data[valid_data.index < d6.index[i]]
        if len(av) >= 28:
            ic30, p30 = spearmanr(av['oi_chg'], av['fwd_ret'])
            ic_30d.iloc[i] = ic30 if not np.isnan(ic30) else 0
            p_30d.iloc[i] = p30 if not np.isnan(p30) else 1
    
    return ic_7d, p_7d, ic_30d, p_30d, d6['activity']

# 存储
sym_data = {}
for sym in SYMBOLS:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, lookback=24, threshold=20)
    if d6 is None:
        continue
    ic7, p7, ic30, p30, act = calc_full_metrics(d6, sym)
    sym_data[sym] = {'d6': d6, 'ic_7d': ic7, 'p_7d': p7, 'ic_30d': ic30, 'p_30d': p30, 'activity': act}
    print(f"  {sym}: {len(d6)} bars")

# ===== 跑原始回测 =====
engine = SLTPEngine(**ENGINE_PARAMS)
all_trades = []

for sym in SYMBOLS:
    if sym not in sym_data:
        continue
    d6 = sym_data[sym]['d6']
    signal = d6['signal'].astype(int)
    stats, trades, equity = engine.run(d6, signal)
    
    for t in trades:
        t['symbol'] = sym
        t['entry_idx'] = t['entry_idx']
        t['entry_time'] = d6.index[t['entry_idx']] if t['entry_idx'] < len(d6) else None
        all_trades.append(t)

print(f"\n原始回测: {len(all_trades)} 笔")

# ===== 模拟 RegimeGate 状态机 =====
def simulate_gate(sym_data, sym):
    """模拟 RegimeGate 状态机, 返回每个 bar 是否允许交易"""
    d6 = sym_data[sym]['d6']
    ic7 = sym_data[sym]['ic_7d']
    p7 = sym_data[sym]['p_7d']
    ic30 = sym_data[sym]['ic_30d']
    p30 = sym_data[sym]['p_30d']
    act = sym_data[sym]['activity']
    
    n = len(d6)
    can_trade = [False] * n
    
    state = 'DORMANT'
    obs_count = 0  # 观察期计数
    
    for i in range(n):
        ic_7d_val = ic7.iloc[i] if not np.isnan(ic7.iloc[i]) else 0
        p_7d_val = p7.iloc[i] if not np.isnan(p7.iloc[i]) else 1
        ic_30d_val = ic30.iloc[i] if not np.isnan(ic30.iloc[i]) else 0
        p_30d_val = p30.iloc[i] if not np.isnan(p30.iloc[i]) else 1
        act_val = act.iloc[i] if not np.isnan(act.iloc[i]) else 0
        
        # 门控条件
        act_pass = act_val >= ACTIVITY_THRESHOLD
        ic_pass = (ic_7d_val > IC_THRESHOLD and p_7d_val < IC_P_THRESHOLD) and (ic_30d_val > IC_30D_FLOOR)
        
        both_pass = act_pass and ic_pass
        
        if state == 'DORMANT':
            if both_pass:
                state = 'OBSERVING'
                obs_count = 1
            can_trade[i] = False
            
        elif state == 'OBSERVING':
            if both_pass:
                obs_count += 1
                if obs_count >= OBSERVATION_BARS:  # 48h = 8 bars
                    state = 'ACTIVE'
                    can_trade[i] = True  # 观察期完成, 这个 bar 可以交易
                else:
                    can_trade[i] = False
            else:
                # 条件恶化, 回到 DORMANT
                state = 'DORMANT'
                obs_count = 0
                can_trade[i] = False
                
        elif state == 'ACTIVE':
            if both_pass:
                can_trade[i] = True
            else:
                # 立即降级
                state = 'DORMANT'
                obs_count = 0
                can_trade[i] = False
    
    return can_trade

# ===== 对每个标的模拟门控 =====
gate_results = {}
for sym in SYMBOLS:
    if sym not in sym_data:
        continue
    can_trade = simulate_gate(sym_data, sym)
    gate_results[sym] = can_trade
    d6 = sym_data[sym]['d6']
    active_bars = sum(can_trade)
    total_bars = len(d6)
    print(f"  {sym}: {total_bars} bars, ACTIVE {active_bars} bars ({active_bars/total_bars*100:.1f}%)")

# ===== 过滤交易 =====
# 只保留 RegimeGate ACTIVE 时的交易
# 注意: 回测中 entry_idx 是在 d6 中的索引
gated_trades = []
blocked_trades = []

for t in all_trades:
    sym = t['symbol']
    entry_idx = t['entry_idx']
    if sym in gate_results and entry_idx < len(gate_results[sym]):
        if gate_results[sym][entry_idx]:
            gated_trades.append(t)
        else:
            blocked_trades.append(t)

# ===== 统计 =====
def stats_block(trades, label):
    n = len(trades)
    if n == 0:
        print(f"  {label}: 0 笔")
        return
    wins = len([t for t in trades if t.get('capital_return', 0) > 0])
    losses = n - wins
    wr = wins / n * 100
    total_ret = sum(t.get('capital_return', 0) for t in trades) * 100
    avg_ret = np.mean([t.get('capital_return', 0) for t in trades]) * 100
    gp = sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) > 0)
    gl = abs(sum(t.get('capital_return', 0) for t in trades if t.get('capital_return', 0) <= 0))
    pf = gp / gl if gl > 0 else float('inf')
    print(f"  {label}: {n} 笔 | 胜率 {wr:.1f}% | 平均 {avg_ret:.2f}% | 总收益 {total_ret:.2f}% | PF {pf:.2f}")

print(f"\n{'='*80}")
print(f"  逐步过滤效果")
print(f"{'='*80}")

stats_block(all_trades, "1. 原始回测 (无门控)")
stats_block(gated_trades, "2. RegimeGate 过滤后 (含48h观察期)")
stats_block(blocked_trades, "   被拦截的交易")

print(f"\n  拦截率: {len(blocked_trades)}/{len(all_trades)} = {len(blocked_trades)/len(all_trades)*100:.1f}%")
print(f"  保留率: {len(gated_trades)}/{len(all_trades)} = {len(gated_trades)/len(all_trades)*100:.1f}%")
print(f"  收益保留: {sum(t.get('capital_return',0) for t in gated_trades)/sum(t.get('capital_return',0) for t in all_trades)*100:.1f}%")

# ===== 按标的分 =====
print(f"\n{'='*80}")
print(f"  按标的分解")
print(f"{'='*80}")
for sym in SYMBOLS:
    sym_all = [t for t in all_trades if t['symbol'] == sym]
    sym_gated = [t for t in gated_trades if t['symbol'] == sym]
    sym_blocked = [t for t in blocked_trades if t['symbol'] == sym]
    print(f"\n  {sym}:")
    stats_block(sym_all, "    原始")
    stats_block(sym_gated, "    门控后")
    stats_block(sym_blocked, "    被拦")

# ===== 分步拆解: 哪一步损失最多 =====
print(f"\n{'='*80}")
print(f"  分步损失拆解")
print(f"{'='*80}")

# Step 1: 只看 IC 门控 (7D>0.10 p<0.1 且 30D>-0.05), 不看活跃度, 不看观察期
ic_only = []
for t in all_trades:
    sym = t['symbol']
    idx = t['entry_idx']
    d = sym_data[sym]
    ic7 = d['ic_7d'].iloc[idx] if idx < len(d['ic_7d']) else 0
    p7 = d['p_7d'].iloc[idx] if idx < len(d['p_7d']) else 1
    ic30 = d['ic_30d'].iloc[idx] if idx < len(d['ic_30d']) else 0
    p30 = d['p_30d'].iloc[idx] if idx < len(d['p_30d']) else 1
    if np.isnan(ic7): ic7 = 0
    if np.isnan(p7): p7 = 1
    if np.isnan(ic30): ic30 = 0
    if np.isnan(p30): p30 = 1
    ic_pass = (ic7 > IC_THRESHOLD and p7 < IC_P_THRESHOLD) and (ic30 > IC_30D_FLOOR)
    if ic_pass:
        ic_only.append(t)

stats_block(all_trades, "1. 原始")
stats_block(ic_only, "2. IC 门控后 (无活跃度/无观察期)")

# Step 2: 加活跃度
oi_ic = []
for t in all_trades:
    sym = t['symbol']
    idx = t['entry_idx']
    d = sym_data[sym]
    ic7 = d['ic_7d'].iloc[idx] if idx < len(d['ic_7d']) else 0
    p7 = d['p_7d'].iloc[idx] if idx < len(d['p_7d']) else 1
    ic30 = d['ic_30d'].iloc[idx] if idx < len(d['ic_30d']) else 0
    act = d['activity'].iloc[idx] if idx < len(d['activity']) else 0
    if np.isnan(ic7): ic7 = 0
    if np.isnan(p7): p7 = 1
    if np.isnan(ic30): ic30 = 0
    if np.isnan(act): act = 0
    ic_pass = (ic7 > IC_THRESHOLD and p7 < IC_P_THRESHOLD) and (ic30 > IC_30D_FLOOR)
    act_pass = act >= ACTIVITY_THRESHOLD
    if ic_pass and act_pass:
        oi_ic.append(t)

stats_block(oi_ic, "3. IC+活跃度门控后 (无观察期)")
stats_block(gated_trades, "4. 完整门控 (IC+活跃度+48h观察期)")

# 观察期损失
obs_lost = [t for t in oi_ic if t not in gated_trades]
stats_block(obs_lost, "   观察期损失的交易")
