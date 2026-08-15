"""
Test Extreme Capitulation Reversal (P2) and NVDA-Lead Momentum on SNDK & MU.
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

FEE_RATE = 0.0005  # 0.05% Taker fee

print("=" * 100)
print("  【极值恐慌出清捞底策略 (Capitulation Reversal) 实测 —— SNDK & MU】")
print("=" * 100)

for sym in ['SNDK', 'MU']:
    df = df_all[df_all['symbol'] == sym].sort_values('ts').copy().reset_index(drop=True)
    
    # 3-Hour Return and Volume Spike
    df['ret_3h'] = (df['close'] - df['close'].shift(3)) / df['close'].shift(3)
    df['vol_mean_24'] = df['volume'].rolling(24).mean()
    df['vol_ratio'] = df['volume'] / (df['vol_mean_24'] + 1e-8)
    df['rsi_14'] = 100 - (100 / (1 + df['close'].diff().clip(lower=0).rolling(14).mean() / (abs(df['close'].diff().clip(upper=0)).rolling(14).mean() + 1e-8)))
    
    # Signal: 3-hour crash < -3.5% AND Volume > 2.0x mean (Panic capitulation dump)
    df['signal_capitulation_long'] = (df['ret_3h'] < -0.035) & (df['vol_ratio'] > 2.0)
    
    HOLD_BARS = 8  # 8 hours hold
    STOP_LOSS = 0.025 # 2.5% stop loss
    TAKE_PROFIT = 0.05 # 5.0% take profit
    
    trades = []
    i = 30
    while i < len(df) - HOLD_BARS:
        if df.loc[i, 'signal_capitulation_long']:
            entry_p = df.loc[i, 'close']
            entry_t = df.loc[i, 'ts']
            exit_p = entry_p
            exit_t = entry_t
            pnl = 0.0
            
            for h in range(1, HOLD_BARS + 1):
                cur = df.loc[i + h]
                if cur['low'] <= entry_p * (1.0 - STOP_LOSS):
                    exit_p = entry_p * (1.0 - STOP_LOSS)
                    exit_t = cur['ts']
                    pnl = -STOP_LOSS - (2 * FEE_RATE)
                    break
                elif cur['high'] >= entry_p * (1.0 + TAKE_PROFIT):
                    exit_p = entry_p * (1.0 + TAKE_PROFIT)
                    exit_t = cur['ts']
                    pnl = TAKE_PROFIT - (2 * FEE_RATE)
                    break
                elif h == HOLD_BARS:
                    exit_p = cur['close']
                    exit_t = cur['ts']
                    pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
            
            trades.append({
                'symbol': sym,
                'entry_time': entry_t,
                'exit_time': exit_t,
                'entry_price': entry_p,
                'exit_price': exit_p,
                'pnl': pnl
            })
            i += HOLD_BARS
        else:
            i += 1
            
    df_tr = pd.DataFrame(trades)
    if len(df_tr) > 0:
        wr = (df_tr['pnl'] > 0).mean() * 100
        gp = df_tr[df_tr['pnl'] > 0]['pnl'].sum()
        gl = abs(df_tr[df_tr['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        cum = (1.0 + df_tr['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        
        print(f"\n标的: 【{sym}】 (极值恐慌出清捞底 | 交易次数: {len(df_tr)} 笔)")
        print("-" * 75)
        print(f"  • 胜率 (Win Rate)         : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)  : {pf:.2f}")
        print(f"  • 累计复利净收益          : {tot_ret:+.2f}%")
        print(f"  • 最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 75)

print("=" * 100)
