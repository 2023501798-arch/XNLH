"""
Pure Institutional Trend-Following Strategy (Non-Time-Sensitive, Ride the Big Waves).
====================================================================================
Uses Dual-Timeframe Trend Filtering + ATR Chandelier Trailing Stop to let profits run.
Zero time-racing, zero latency stress, purely riding structural trends.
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

def backtest_pure_trend_strategy(symbol_name: str, df_sym: pd.DataFrame):
    df = df_sym.sort_values('ts').copy().reset_index(drop=True)
    
    # 1. Trend Direction Filter (EMA 20, 50, 100 Ribbon)
    df['ema_20'] = df['close'].ewm(span=20).mean()
    df['ema_50'] = df['close'].ewm(span=50).mean()
    df['ema_100'] = df['close'].ewm(span=100).mean()
    
    # Trend Regimes:
    # Strong Bull: EMA20 > EMA50 > EMA100
    # Strong Bear: EMA20 < EMA50 < EMA100
    df['regime_bull'] = (df['ema_20'] > df['ema_50']) & (df['ema_50'] > df['ema_100'])
    df['regime_bear'] = (df['ema_20'] < df['ema_50']) & (df['ema_50'] < df['ema_100'])
    
    # 2. Volatility (ATR 14) for Dynamic Trailing Stop
    df['tr'] = np.maximum(df['high'] - df['low'], 
               np.maximum(abs(df['high'] - df['close'].shift(1)), 
                          abs(df['low'] - df['close'].shift(1))))
    df['atr_14'] = df['tr'].rolling(14).mean()
    
    # 3. Pullback / Breakout Entry Signal
    # Long Entry: Bull regime AND (Close breaks 15-bar High OR Pullback to EMA20 and bounces)
    df['high_15'] = df['high'].shift(1).rolling(15).max()
    df['low_15'] = df['low'].shift(1).rolling(15).min()
    
    df['entry_long'] = df['regime_bull'] & (df['close'] > df['high_15'])
    df['entry_short'] = df['regime_bear'] & (df['close'] < df['low_15'])
    
    # 4. Simulation with Chandelier Trailing Stop (Let Profits Run!)
    trades = []
    in_pos = False
    pos_type = None
    entry_p = 0.0
    entry_t = None
    highest_p = 0.0
    lowest_p = 0.0
    
    ATR_MULT = 2.5  # 2.5x ATR trailing stop
    
    for i in range(100, len(df)):
        cur = df.loc[i]
        
        if not in_pos:
            if cur['entry_long']:
                in_pos = True
                pos_type = 'LONG'
                entry_p = cur['close']
                entry_t = cur['ts']
                highest_p = cur['high']
            elif cur['entry_short']:
                in_pos = True
                pos_type = 'SHORT'
                entry_p = cur['close']
                entry_t = cur['ts']
                lowest_p = cur['low']
        else:
            atr = cur['atr_14']
            
            if pos_type == 'LONG':
                highest_p = max(highest_p, cur['high'])
                trailing_stop = highest_p - (ATR_MULT * atr)
                
                # Check if price hit trailing stop or trend reversed
                if cur['low'] <= trailing_stop or cur['close'] < cur['ema_50']:
                    exit_p = min(cur['close'], trailing_stop)
                    exit_t = cur['ts']
                    pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                    
                    trades.append({
                        'symbol': symbol_name,
                        'type': 'LONG',
                        'entry_time': entry_t,
                        'exit_time': exit_t,
                        'entry_price': entry_p,
                        'exit_price': exit_p,
                        'hold_hours': (exit_t - entry_t).total_seconds() / 3600,
                        'pnl': pnl
                    })
                    in_pos = False
                    
            elif pos_type == 'SHORT':
                lowest_p = min(lowest_p, cur['low'])
                trailing_stop = lowest_p + (ATR_MULT * atr)
                
                if cur['high'] >= trailing_stop or cur['close'] > cur['ema_50']:
                    exit_p = max(cur['close'], trailing_stop)
                    exit_t = cur['ts']
                    pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                    
                    trades.append({
                        'symbol': symbol_name,
                        'type': 'SHORT',
                        'entry_time': entry_t,
                        'exit_time': exit_t,
                        'entry_price': entry_p,
                        'exit_price': exit_p,
                        'hold_hours': (exit_t - entry_t).total_seconds() / 3600,
                        'pnl': pnl
                    })
                    in_pos = False

    return pd.DataFrame(trades)

print("=" * 100)
print("  【纯粹顺势交易系统实测 (Pure Trend-Following & Chandelier Trailing Stop)】")
print("=" * 100)

for sym in ['SNDK', 'MU', 'NVDA', 'BTC', 'SOXL']:
    df_s = df_all[df_all['symbol'] == sym]
    if len(df_s) == 0:
        continue
        
    trades = backtest_pure_trend_strategy(sym, df_s)
    
    if len(trades) > 0:
        wr = (trades['pnl'] > 0).mean() * 100
        gp = trades[trades['pnl'] > 0]['pnl'].sum()
        gl = abs(trades[trades['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        avg_win = trades[trades['pnl'] > 0]['pnl'].mean() * 100 if len(trades[trades['pnl'] > 0]) > 0 else 0.0
        avg_loss = trades[trades['pnl'] < 0]['pnl'].mean() * 100 if len(trades[trades['pnl'] < 0]) > 0 else 0.0
        win_loss_ratio = avg_win / (abs(avg_loss) + 1e-5)
        
        cum = (1.0 + trades['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        avg_hold = trades['hold_hours'].mean()
        
        print(f"\n标的: 【{sym}】 (总样本: {len(df_s):,} 根小时线 | 交易次数: {len(trades)} 笔)")
        print("-" * 80)
        print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
        print(f"  • 单笔盈利/亏损比 (Gain/Loss) : {win_loss_ratio:.2f} (平均赚 +{avg_win:.2f}% / 亏 {avg_loss:.2f}%)")
        print(f"  • 累计复利净收益 (Net Return) : {tot_ret:+.2f}%")
        print(f"  • 平均单笔持仓时间            : {avg_hold:.1f} 小时 (~{avg_hold/24:.1f} 天)")
        print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 80)

print("=" * 100)
