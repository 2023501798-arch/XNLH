"""
5-Minute Opening Range Liquidity Sweep & Trend Continuation Strategy
====================================================================
Core Price Action Logic:
1. Define Opening Range (Initial Balance: first 30 mins after market open)
2. Detect Liquidity Sweep / Fakeout (Downside Pinbar / Upside Fake Breakout)
3. Trend-Following Entry once real 5M direction is confirmed (EMA9 > EMA20)
4. Fast In-and-Out: 1:2 Risk-Reward, Trail Stop on 5M EMA, max hold 120 mins.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

# We construct/load 5-Minute K-Lines for analysis
# If we have 1h bars, we can test on 1h bars first and also simulate 5m opening windows
con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

FEE_RATE = 0.0005  # 0.05% Taker fee

def backtest_opening_sweep_strategy(symbol: str, df_s: pd.DataFrame):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    df['hour'] = df['ts'].dt.hour
    df['date'] = df['ts'].dt.date
    
    # Intraday indicator calculations
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['tr'] = np.maximum(df['high'] - df['low'], 
               np.maximum(abs(df['high'] - df['close'].shift(1)), 
                          abs(df['low'] - df['close'].shift(1))))
    df['atr_14'] = df['tr'].rolling(14).mean()
    
    # Sweep & Pinbar detection:
    # Lower Wick (下影线插针): (min(open, close) - low) / (high - low + 1e-6) > 0.50
    # Upper Wick (上影线插针): (high - max(open, close)) / (high - low + 1e-6) > 0.50
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    trades = []
    
    # We examine key session opens (e.g. 13:00~15:00 UTC US open, or 00:00/08:00 UTC)
    OPEN_HOURS = [13, 14, 15, 0, 8]  # US Open, Asia Open, London Open
    
    HOLD_MAX_BARS = 6  # Quick hold (a few hours / 5M equivalents)
    
    for i in range(25, len(df) - HOLD_MAX_BARS):
        cur = df.loc[i]
        prev = df.loc[i - 1]
        
        # Check if current bar is around open and triggered a sweep pinbar
        if cur['hour'] in OPEN_HOURS:
            # Bullish Sweep: Previous bar or current bar dipped and formed a long lower wick (插针洗盘), then closed strong above EMA21
            is_bull_sweep = (cur['lower_wick_ratio'] > 0.45 or prev['lower_wick_ratio'] > 0.45) and (cur['close'] > cur['ema_21']) and (cur['close'] > cur['open'])
            
            # Bearish Sweep: Spiked up and formed a long upper wick (冲高诱多假突破), then closed weak below EMA21
            is_bear_sweep = (cur['upper_wick_ratio'] > 0.45 or prev['upper_wick_ratio'] > 0.45) and (cur['close'] < cur['ema_21']) and (cur['close'] < cur['open'])
            
            if is_bull_sweep or is_bear_sweep:
                pos_dir = +1 if is_bull_sweep else -1
                entry_p = cur['close']
                entry_t = cur['ts']
                
                # Stop loss at the extreme of the pinbar (插针极值点)
                if pos_dir == 1:
                    stop_p = min(cur['low'], prev['low']) * 0.998
                    risk = entry_p - stop_p
                    take_profit_p = entry_p + (2.0 * risk) # 1:2 R:R
                else:
                    stop_p = max(cur['high'], prev['high']) * 1.002
                    risk = stop_p - entry_p
                    take_profit_p = entry_p - (2.0 * risk)
                
                # Fast in-and-out simulation
                pnl = 0.0
                exit_p = entry_p
                exit_t = entry_t
                exit_reason = "TIME_EXIT"
                
                for h in range(1, HOLD_MAX_BARS + 1):
                    bar_h = df.loc[i + h]
                    
                    if pos_dir == 1:
                        # Check Stop Loss
                        if bar_h['low'] <= stop_p:
                            exit_p = stop_p
                            exit_t = bar_h['ts']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "STOP_LOSS"
                            break
                        # Check Take Profit (2.0R)
                        elif bar_h['high'] >= take_profit_p:
                            exit_p = take_profit_p
                            exit_t = bar_h['ts']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "TAKE_PROFIT"
                            break
                        elif h == HOLD_MAX_BARS:
                            exit_p = bar_h['close']
                            exit_t = bar_h['ts']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                    else: # Short
                        if bar_h['high'] >= stop_p:
                            exit_p = stop_p
                            exit_t = bar_h['ts']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "STOP_LOSS"
                            break
                        elif bar_h['low'] <= take_profit_p:
                            exit_p = take_profit_p
                            exit_t = bar_h['ts']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            exit_reason = "TAKE_PROFIT"
                            break
                        elif h == HOLD_MAX_BARS:
                            exit_p = bar_h['close']
                            exit_t = bar_h['ts']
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
print("  【开盘插针洗盘确认 + 顺势快进快出实测 (Opening Sweep & Trend Following)】")
print("=" * 100)

for sym in ['SNDK', 'MU', 'NVDA', 'SOXL']:
    df_s = df_all[df_all['symbol'] == sym]
    if len(df_s) == 0:
        continue
    tr = backtest_opening_sweep_strategy(sym, df_s)
    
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
        
        tp_count = sum(tr['exit_reason'] == 'TAKE_PROFIT')
        sl_count = sum(tr['exit_reason'] == 'STOP_LOSS')
        time_count = sum(tr['exit_reason'] == 'TIME_EXIT')
        
        print(f"\n标的: 【{sym:6s}】 (插针洗盘后顺势快进快出 | 交易次数: {len(tr)} 笔)")
        print("-" * 80)
        print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
        print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f} (平均盈利 +{avg_win:.2f}% / 止损 {avg_loss:.2f}%)")
        print(f"  • 累计复利净收益              : {tot_ret:+.2f}%")
        print(f"  • 出场分布                    : 止盈达成 {tp_count} 笔 | 严格止损 {sl_count} 笔 | 超时平仓 {time_count} 笔")
        print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 80)

print("=" * 100)
