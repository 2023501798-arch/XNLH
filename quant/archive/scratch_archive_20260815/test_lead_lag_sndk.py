"""
Test US Open Lead-Lag Spillover: NVDA / SOXL Open Gap -> SNDK / MU Follow-Through.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

# Pivot close prices
df_p = df_all.pivot(index='ts', columns='symbol', values='close').ffill().dropna()
df_vol = df_all.pivot(index='ts', columns='symbol', values='volume').ffill().dropna()

print("=" * 100)
print("  【美股开盘跨市场溢出驱动 (US-Open Lead-Lag): NVDA/SOXL 异动 -> SNDK/MU 跟进】")
print("=" * 100)

df_p['hour'] = df_p.index.hour
df_p['date'] = df_p.index.date

# US Market Open is around 13:00 / 14:00 UTC (21:30 / 22:30 Beijing)
# Check 1-hour return of NVDA/SOXL at US Open
df_p['nvda_open_ret'] = df_p['NVDA'].pct_change()
df_p['soxl_open_ret'] = df_p['SOXL'].pct_change() if 'SOXL' in df_p.columns else 0

# Strategy: At 13:00/14:00 UTC, if NVDA 1-hour return > +1.5%, buy SNDK/MU and hold 6 hours!
# If NVDA 1-hour return < -1.5%, short SNDK/MU and hold 6 hours!
FEE_RATE = 0.0005
HOLD_HOURS = 6

for target_sym in ['SNDK', 'MU']:
    if target_sym not in df_p.columns:
        continue
        
    trades = []
    dates_seen = set()
    
    for i in range(len(df_p) - HOLD_HOURS):
        ts = df_p.index[i]
        hr = ts.hour
        dt = ts.date()
        
        # Only check at US market open hour (13:00 or 14:00 UTC)
        if hr in [13, 14] and dt not in dates_seen:
            nvda_move = df_p.loc[ts, 'nvda_open_ret']
            
            if abs(nvda_move) >= 0.012: # NVDA moved > 1.2%
                dates_seen.add(dt)
                pos = +1 if nvda_move > 0 else -1
                
                entry_p = df_p.loc[ts, target_sym]
                exit_p = df_p.iloc[i + HOLD_HOURS][target_sym]
                
                raw_ret = (exit_p - entry_p) / entry_p if pos == 1 else (entry_p - exit_p) / entry_p
                net_pnl = raw_ret - (2 * FEE_RATE)
                
                trades.append({
                    'ts': ts,
                    'nvda_move': nvda_move,
                    'direction': 'LONG' if pos == 1 else 'SHORT',
                    'entry_p': entry_p,
                    'exit_p': exit_p,
                    'pnl': net_pnl
                })
                
    df_t = pd.DataFrame(trades)
    if len(df_t) > 0:
        wr = (df_t['pnl'] > 0).mean() * 100
        gp = df_t[df_t['pnl'] > 0]['pnl'].sum()
        gl = abs(df_t[df_t['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        cum = (1.0 + df_t['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        
        print(f"\n标的: 【{target_sym}】 (美股开盘 NVDA 异动溢出驱动 | 交易次数: {len(df_t)} 笔)")
        print("-" * 75)
        print(f"  • 胜率 (Win Rate)         : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)  : {pf:.2f}")
        print(f"  • 累计复利净收益          : {tot_ret:+.2f}%")
        print(f"  • 交易方向分布            : 做多 {sum(df_t['direction']=='LONG')} 笔 / 做空 {sum(df_t['direction']=='SHORT')} 笔")
        print(f"  • 最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 75)

print("=" * 100)
