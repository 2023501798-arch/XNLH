"""
Test Daily / 4H Donchian Trend Following across Crypto, US Tech, and Semiconductors.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

# Load Semiconductor data (aggregate 1h to 4h / 1d)
con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_semi = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_semi['ts'] = pd.to_datetime(df_semi['ts'])
con.close()

# Resample 1h to 4h
semi_4h_list = []
for sym, g in df_semi.groupby('symbol'):
    g = g.set_index('ts').sort_index()
    res = g.resample('4h').agg({
        'open': 'first',
        'high': 'max',
        'low': 'min',
        'close': 'last',
        'volume': 'sum'
    }).dropna().reset_index()
    res['symbol'] = sym
    semi_4h_list.append(res)

df_semi_4h = pd.concat(semi_4h_list, ignore_index=True)

FEE_RATE = 0.0005

def run_4h_trend_following(symbol: str, df_s: pd.DataFrame, n_breakout: int = 20, n_exit: int = 10):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    if len(df) < 50:
        return pd.DataFrame()
        
    df['high_n'] = df['high'].shift(1).rolling(n_breakout).max()
    df['low_exit'] = df['low'].shift(1).rolling(n_exit).min()
    df['tr'] = np.maximum(df['high'] - df['low'], 
               np.maximum(abs(df['high'] - df['close'].shift(1)), 
                          abs(df['low'] - df['close'].shift(1))))
    df['atr_20'] = df['tr'].rolling(20).mean()
    df['ma_50'] = df['close'].rolling(50).mean()
    
    trades = []
    in_pos = False
    entry_p = 0.0
    entry_t = None
    stop_p = 0.0
    
    for i in range(n_breakout + 5, len(df)):
        cur = df.loc[i]
        
        if not in_pos:
            # 4H Long Breakout: Close > 20-bar High AND Close > 50-bar MA
            if cur['close'] > cur['high_n'] and cur['close'] > cur['ma_50']:
                in_pos = True
                entry_p = cur['close']
                entry_t = cur['ts']
                stop_p = entry_p - (2.5 * cur['atr_20'])
        else:
            # Exit: Price drops below 10-bar Low OR Hits 2.5x ATR Stop
            if cur['low'] <= stop_p or cur['close'] < cur['low_exit']:
                exit_p = cur['close']
                exit_t = cur['ts']
                pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                
                trades.append({
                    'symbol': symbol,
                    'entry_time': entry_t,
                    'exit_time': exit_t,
                    'hold_hours': (exit_t - entry_t).total_seconds() / 3600,
                    'entry_price': entry_p,
                    'exit_price': exit_p,
                    'pnl': pnl
                })
                in_pos = False
                
    return pd.DataFrame(trades)

print("=" * 100)
print("  【4小时级别大周期顺势趋势跟踪实测 (4H Donchian Trend Following)】")
print("=" * 100)

for sym in ['SNDK', 'MU', 'NVDA', 'BTC', 'ETH', 'SOXL']:
    df_s = df_semi_4h[df_semi_4h['symbol'] == sym]
    tr = run_4h_trend_following(sym, df_s, n_breakout=20, n_exit=10)
    
    if len(tr) > 0:
        wr = (tr['pnl'] > 0).mean() * 100
        gp = tr[tr['pnl'] > 0]['pnl'].sum()
        gl = abs(tr[tr['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        avg_w = tr[tr['pnl'] > 0]['pnl'].mean() * 100 if len(tr[tr['pnl'] > 0]) > 0 else 0.0
        avg_l = tr[tr['pnl'] < 0]['pnl'].mean() * 100 if len(tr[tr['pnl'] < 0]) > 0 else 0.0
        win_loss_r = avg_w / (abs(avg_l) + 1e-5)
        cum = (1.0 + tr['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        avg_h = tr['hold_hours'].mean()
        
        print(f"\n标的: 【{sym:6s}】 (4H 大趋势 | 交易次数: {len(tr)} 笔)")
        print("-" * 75)
        print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
        print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f} (平均盈利 +{avg_w:.2f}% / 止损 {avg_l:.2f}%)")
        print(f"  • 累计复利净收益              : {tot_ret:+.2f}%")
        print(f"  • 平均单笔持仓时间            : {avg_h:.1f} 小时 (~{avg_h/24:.1f} 天)")
        print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 75)

print("=" * 100)
