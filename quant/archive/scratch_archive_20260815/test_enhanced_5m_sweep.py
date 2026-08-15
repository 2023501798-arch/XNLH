"""
Enhanced 5M Opening Liquidity Sweep & Trend-Following (Breakeven + Dynamic EMA Trail).
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

FEE_RATE = 0.0005

def backtest_enhanced_sweep_system(symbol: str, df_s: pd.DataFrame):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    df['hour'] = df['ts'].dt.hour
    
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    OPEN_HOURS = [13, 14, 15, 0, 8]
    trades = []
    
    for i in range(25, len(df) - 12):
        cur = df.loc[i]
        prev = df.loc[i - 1]
        
        if cur['hour'] in OPEN_HOURS:
            # Bullish Sweep: Downside wick > 0.40 AND Close > EMA21 AND Close > Open (Bear trap shakeout completed)
            is_bull = (cur['lower_wick_ratio'] > 0.40 or prev['lower_wick_ratio'] > 0.40) and (cur['close'] > cur['ema_21']) and (cur['close'] > cur['open'])
            
            # Bearish Sweep: Upside wick > 0.40 AND Close < EMA21 AND Close < Open (Bull trap fakeout completed)
            is_bear = (cur['upper_wick_ratio'] > 0.40 or prev['upper_wick_ratio'] > 0.40) and (cur['close'] < cur['ema_21']) and (cur['close'] < cur['open'])
            
            if is_bull or is_bear:
                pos_dir = +1 if is_bull else -1
                entry_p = cur['close']
                entry_t = cur['ts']
                
                # Stop loss at the extreme of the shakeout pinbar
                if pos_dir == 1:
                    init_stop = min(cur['low'], prev['low']) * 0.997
                    risk = entry_p - init_stop
                else:
                    init_stop = max(cur['high'], prev['high']) * 1.003
                    risk = init_stop - entry_p
                    
                cur_stop = init_stop
                in_breakeven = False
                pnl = 0.0
                exit_p = entry_p
                exit_t = entry_t
                exit_reason = "TREND_EXIT"
                
                # Run dynamic bar simulation (Let profits run along EMA9!)
                for h in range(1, 13):
                    bar = df.loc[i + h]
                    
                    if pos_dir == 1:
                        # Check Stop
                        if bar['low'] <= cur_stop:
                            exit_p = cur_stop
                            exit_t = bar['ts']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "BREAKEVEN" if in_breakeven else "STOP_LOSS"
                            break
                            
                        # If price moved > 1.2R in our favor, move stop to Breakeven
                        if bar['high'] >= entry_p + (1.2 * risk):
                            cur_stop = max(cur_stop, entry_p * 1.001)
                            in_breakeven = True
                            
                        # If in profit and close drops below EMA9, lock in profit and exit!
                        if in_breakeven and bar['close'] < bar['ema_9']:
                            exit_p = bar['close']
                            exit_t = bar['ts']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "PROFIT_LOCK"
                            break
                            
                        if h == 12:
                            exit_p = bar['close']
                            exit_t = bar['ts']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            
                    else: # Short
                        if bar['high'] >= cur_stop:
                            exit_p = cur_stop
                            exit_t = bar['ts']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "BREAKEVEN" if in_breakeven else "STOP_LOSS"
                            break
                            
                        if bar['low'] <= entry_p - (1.2 * risk):
                            cur_stop = min(cur_stop, entry_p * 0.999)
                            in_breakeven = True
                            
                        if in_breakeven and bar['close'] > bar['ema_9']:
                            exit_p = bar['close']
                            exit_t = bar['ts']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "PROFIT_LOCK"
                            break
                            
                        if h == 12:
                            exit_p = bar['close']
                            exit_t = bar['ts']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                
                trades.append({
                    'symbol': symbol,
                    'type': 'LONG' if pos_dir == 1 else 'SHORT',
                    'entry_time': entry_t,
                    'exit_time': exit_t,
                    'entry_p': entry_p,
                    'exit_p': exit_p,
                    'exit_reason': exit_reason,
                    'pnl': pnl
                })
                
    return pd.DataFrame(trades)

print("=" * 100)
print("  【开盘插针洗盘反转 + 动态移动止盈系统实测 (Sweep + Dynamic Trail)】")
print("=" * 100)

for sym in ['SNDK', 'MU', 'NVDA', 'SOXL']:
    df_s = df_all[df_all['symbol'] == sym]
    if len(df_s) == 0:
        continue
    tr = backtest_enhanced_sweep_system(sym, df_s)
    
    if len(tr) > 0:
        wr = (tr['pnl'] > 0).mean() * 100
        gp = tr[tr['pnl'] > 0]['pnl'].sum()
        gl = abs(tr[tr['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        avg_win = tr[tr['pnl'] > 0]['pnl'].mean() * 100 if len(tr[tr['pnl'] > 0]) > 0 else 0.0
        avg_loss = tr[tr['pnl'] < 0]['pnl'].mean() * 100 if len(tr[tr['pnl'] < 0]) > 0 else 0.0
        win_loss_r = avg_win / (abs(avg_loss) + 1e-5)
        
        cum = (1.0 + tr['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        
        pl_cnt = sum(tr['exit_reason'] == 'PROFIT_LOCK')
        be_cnt = sum(tr['exit_reason'] == 'BREAKEVEN')
        sl_cnt = sum(tr['exit_reason'] == 'STOP_LOSS')
        
        print(f"\n标的: 【{sym:6s}】 (插针确认 + 顺势动态锁盈 | 交易次数: {len(tr)} 笔)")
        print("-" * 80)
        print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
        print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f} (平均盈利 +{avg_win:.2f}% / 止损 {avg_loss:.2f}%)")
        print(f"  • 累计复利净收益              : {tot_ret:+.2f}%")
        print(f"  • 出场分布                    : 动态锁盈 {pl_cnt} 笔 | 保本出局 {be_cnt} 笔 | 严格止损 {sl_cnt} 笔")
        print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 75)

print("=" * 100)
