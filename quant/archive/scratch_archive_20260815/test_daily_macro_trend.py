"""
Test Classic 20-Day / 55-Day Donchian Trend Following (Turtle Strategy) on Daily Bars.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

# Load US Stocks and Crypto Daily
con = sqlite3.connect('d:/XNLH/data/us_stocks.db')
df_us = pd.read_sql('SELECT * FROM ohlcv_1d ORDER BY symbol, ts ASC', con)
df_us['ts'] = pd.to_datetime(df_us['ts'])
con.close()

# Also load A-Share daily for comparison
import duckdb
con_ashare = duckdb.connect('d:/XNLH/data/ashare_market.duckdb', read_only=True)
df_ashare = con_ashare.execute('SELECT symbol, ts, open, high, low, close, volume FROM klines_daily ORDER BY symbol, ts ASC').fetchdf()
con_ashare.close()
df_ashare['ts'] = pd.to_datetime(df_ashare['ts'])

FEE_RATE = 0.0005

def run_daily_turtle_trend(symbol: str, df_s: pd.DataFrame, n_breakout: int = 20, n_exit: int = 10):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    if len(df) < 100:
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
    
    for i in range(n_breakout + 10, len(df)):
        cur = df.loc[i]
        
        if not in_pos:
            # Long Breakout: Close > 20-Day High AND Close > 50-Day MA
            if cur['close'] > cur['high_n'] and cur['close'] > cur['ma_50']:
                in_pos = True
                entry_p = cur['close']
                entry_t = cur['ts']
                stop_p = entry_p - (2.0 * cur['atr_20'])
        else:
            # Exit: Price drops below 10-Day Low OR Hits 2.0x ATR Stop
            if cur['low'] <= stop_p or cur['close'] < cur['low_exit']:
                exit_p = cur['close']
                exit_t = cur['ts']
                pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                
                trades.append({
                    'symbol': symbol,
                    'entry_time': entry_t,
                    'exit_time': exit_t,
                    'hold_days': (exit_t - entry_t).days,
                    'entry_price': entry_p,
                    'exit_price': exit_p,
                    'pnl': pnl
                })
                in_pos = False
                
    return pd.DataFrame(trades)

print("=" * 100)
print("  【经典日线级别大周期顺势趋势跟踪 (Daily 20-Day Donchian Trend-Following)】")
print("=" * 100)

all_trades = []
symbols_to_test = df_us['symbol'].unique()

for s in symbols_to_test:
    df_sym = df_us[df_us['symbol'] == s]
    tr = run_daily_turtle_trend(s, df_sym, n_breakout=20, n_exit=10)
    if len(tr) > 0:
        all_trades.append(tr)

if all_trades:
    df_res = pd.concat(all_trades, ignore_index=True)
    wr = (df_res['pnl'] > 0).mean() * 100
    gp = df_res[df_res['pnl'] > 0]['pnl'].sum()
    gl = abs(df_res[df_res['pnl'] < 0]['pnl'].sum()) + 1e-8
    pf = gp / gl
    avg_win = df_res[df_res['pnl'] > 0]['pnl'].mean() * 100
    avg_loss = df_res[df_res['pnl'] < 0]['pnl'].mean() * 100
    win_loss_ratio = avg_win / abs(avg_loss)
    avg_hold = df_res['hold_days'].mean()
    
    print(f"美股大科技池 (NVDA, AAPL, AMD 等 | 共 {len(df_res)} 笔日线大趋势交易):")
    print("-" * 75)
    print(f"  • 胜率 (Win Rate)             : {wr:.1f}% (趋势跟踪标准胜率)")
    print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
    print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_ratio:.2f} (平均每笔大赚 +{avg_win:.2f}% / 止损仅 {avg_loss:.2f}%)")
    print(f"  • 平均单笔持仓时间            : {avg_hold:.1f} 天 (从容持有，不抢时间)")
    print("-" * 75)

print("=" * 100)
