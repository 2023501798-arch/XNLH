"""
Test Trend-Following Momentum Breakout on SNDK and MU (Going WITH the massive volatility).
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

FEE_RATE = 0.0005

print("=" * 100)
print("  【顺势动量突破策略 (Trend Momentum Breakout) 实测 —— SNDK & MU】")
print("=" * 100)

for sym in ['SNDK', 'MU', 'SOXL']:
    df = df_all[df_all['symbol'] == sym].sort_values('ts').copy().reset_index(drop=True)
    
    # 20-Hour Donchian Channel & EMA
    df['high_20'] = df['high'].shift(1).rolling(20).max()
    df['low_20'] = df['low'].shift(1).rolling(20).min()
    df['ema_50'] = df['close'].ewm(span=50).mean()
    df['vol_mean_20'] = df['volume'].rolling(20).mean()
    
    # Breakout with Volume:
    # Long: Close breaks 20-hour High AND Close > EMA50 AND Volume > 1.2x mean
    # Short: Close breaks 20-hour Low AND Close < EMA50 AND Volume > 1.2x mean
    df['signal_long'] = (df['close'] > df['high_20']) & (df['close'] > df['ema_50']) & (df['volume'] > 1.2 * df['vol_mean_20'])
    df['signal_short'] = (df['close'] < df['low_20']) & (df['close'] < df['ema_50']) & (df['volume'] > 1.2 * df['vol_mean_20'])
    
    HOLD_BARS = 12 # 12 hours hold
    STOP_LOSS = 0.020 # 2.0% stop loss
    TAKE_PROFIT = 0.060 # 6.0% take profit (1:3 risk-reward)
    
    trades = []
    i = 50
    while i < len(df) - HOLD_BARS:
        is_long = df.loc[i, 'signal_long']
        is_short = df.loc[i, 'signal_short']
        
        if is_long or is_short:
            pos_dir = +1 if is_long else -1
            entry_p = df.loc[i, 'close']
            entry_t = df.loc[i, 'ts']
            pnl = 0.0
            
            for h in range(1, HOLD_BARS + 1):
                cur = df.loc[i + h]
                if pos_dir == +1:
                    if cur['low'] <= entry_p * (1.0 - STOP_LOSS):
                        pnl = -STOP_LOSS - (2 * FEE_RATE)
                        break
                    elif cur['high'] >= entry_p * (1.0 + TAKE_PROFIT):
                        pnl = TAKE_PROFIT - (2 * FEE_RATE)
                        break
                    elif h == HOLD_BARS:
                        pnl = ((cur['close'] - entry_p) / entry_p) - (2 * FEE_RATE)
                else: # Short
                    if cur['high'] >= entry_p * (1.0 + STOP_LOSS):
                        pnl = -STOP_LOSS - (2 * FEE_RATE)
                        break
                    elif cur['low'] <= entry_p * (1.0 - TAKE_PROFIT):
                        pnl = TAKE_PROFIT - (2 * FEE_RATE)
                        break
                    elif h == HOLD_BARS:
                        pnl = ((entry_p - cur['close']) / entry_p) - (2 * FEE_RATE)
            
            trades.append({
                'symbol': sym,
                'type': 'LONG' if pos_dir == 1 else 'SHORT',
                'entry_time': entry_t,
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
        
        print(f"\n标的: 【{sym}】 (双向顺势突破 1:3 盈亏比 | 交易次数: {len(df_tr)} 笔)")
        print("-" * 75)
        print(f"  • 胜率 (Win Rate)         : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)  : {pf:.2f}")
        print(f"  • 累计复利净收益          : {tot_ret:+.2f}%")
        print(f"  • 多空交易分布            : 做多 {sum(df_tr['type']=='LONG')} 笔 / 做空 {sum(df_tr['type']=='SHORT')} 笔")
        print(f"  • 最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 75)

print("=" * 100)
