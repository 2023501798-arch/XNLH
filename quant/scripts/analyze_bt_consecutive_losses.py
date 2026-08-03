import sys
sys.path.insert(0, '/opt/xnlh')
import pandas as pd
import numpy as np
from backtest.engine import SLTPEngine
from backtest_cli import load_data, build_signal, find_db

db_path = find_db()
symbols = ['BTC', 'HYPE', 'ZEC']
engine = SLTPEngine(fixed_sl=0.05, trailing_sl=0.04, take_profit=0.05, fee=0.0005, slippage=0.0001, pos_size=0.40)
ohlcv_raw, oi_raw = load_data(db_path, symbols, '2025-06-01', '2026-08-02')

all_trades = []
for sym in symbols:
    d6 = build_signal(sym, ohlcv_raw, oi_raw, 24, 20)
    if d6 is None: continue
    _, trades, _ = engine.run(d6, d6['signal'])
    for t in trades:
        t['symbol'] = sym
        t['entry_time'] = d6.index[t['entry_idx']]
        t['exit_time'] = d6.index[t['exit_idx']] if t['exit_idx'] < len(d6) else d6.index[-1]
        all_trades.append(t)

all_trades.sort(key=lambda x: x['exit_time'])
df = pd.DataFrame(all_trades)
df = df[df['exit_type'] != 'force_close'].copy()

# 统计连亏分布
streaks = []
cur_streak = 0
for idx, r in df.iterrows():
    if r['net_return'] < 0:
        cur_streak += 1
    else:
        if cur_streak > 0:
            streaks.append(cur_streak)
        cur_streak = 0
if cur_streak > 0:
    streaks.append(cur_streak)

streak_counts = pd.Series(streaks).value_counts().sort_index()

print(f"=== 14 个月全量回测 (1,173 笔交易) 连亏分布与抗抗打击测试 ===")
print(f"总交易笔数: {len(df)} 笔")
print(f"胜率: {(df['net_return'] > 0).mean()*100:.2f}%")
print(f"历史最大连亏笔数: {max(streaks)} 笔")

print("\n--- 连亏次数分布表 ---")
for streak_len, count in streak_counts.items():
    print(f"  连续亏损 {streak_len} 笔: 出现过 {count} 次")

print("\n--- 历史连亏发生的时期样例 ---")
# 找出 4 连亏及以上的片段
cluster_starts = []
c = 0
for i, r in enumerate(df.to_dict('records')):
    if r['net_return'] < 0:
        c += 1
    else:
        if c >= 4:
            print(f"在 {str(df.iloc[i-c]['exit_time'])[:10]} 至 {str(df.iloc[i-1]['exit_time'])[:10]} 期间遭遇了 {c} 连亏")
        c = 0
