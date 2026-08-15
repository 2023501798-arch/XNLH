"""
Backtest Volatility Compression Breakout (P1) and Momentum Squeeze on SNDK and MU 1H bars.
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

FEE_RATE = 0.0005  # 0.05% Taker fee in crypto perps

def backtest_symbol_alphas(symbol_name: str, df_sym: pd.DataFrame):
    df = df_sym.sort_values('ts').copy().reset_index(drop=True)
    
    # Feature Engineering
    df['ret_1h'] = df['close'].pct_change()
    df['hl_ratio'] = (df['high'] - df['low']) / (df['close'] + 1e-8)
    
    # 1. P1 Factor: ATR Compression + Volume Z-Score
    df['hl_mean_10'] = df['hl_ratio'].rolling(10).mean()
    df['vol_mean_20'] = df['volume'].rolling(20).mean()
    df['vol_std_20'] = df['volume'].rolling(20).std() + 1e-8
    df['vol_zscore'] = (df['volume'] - df['vol_mean_20']) / df['vol_std_20']
    
    df['p1_score'] = (1.0 / (df['hl_mean_10'] + 1e-4)) * df['vol_zscore']
    
    # Moving Averages & Trend
    df['ma_20'] = df['close'].rolling(20).mean()
    df['ma_50'] = df['close'].rolling(50).mean()
    df['trend_bullish'] = df['close'] > df['ma_20']
    
    # Signal Generation:
    # Trigger Long: P1 Spike > 80th percentile AND Close > MA20 AND Close > Open (Upward breakout after compression)
    p1_thresh = df['p1_score'].quantile(0.85)
    
    df['signal_long'] = (df['p1_score'] > p1_thresh) & (df['close'] > df['ma_20']) & (df['close'] > df['open'])
    df['signal_short'] = (df['p1_score'] > p1_thresh) & (df['close'] < df['ma_20']) & (df['close'] < df['open'])
    
    # Trade Execution Simulation (Hold for 6 bars / 6 hours or trail stop)
    HOLD_BARS = 6
    STOP_LOSS = 0.025  # 2.5% stop loss
    TAKE_PROFIT = 0.06 # 6.0% take profit
    
    trades = []
    i = 50
    while i < len(df) - HOLD_BARS:
        if df.loc[i, 'signal_long']:
            entry_p = df.loc[i, 'close']
            entry_t = df.loc[i, 'ts']
            exit_p = entry_p
            exit_t = entry_t
            pnl = 0.0
            
            for h in range(1, HOLD_BARS + 1):
                cur_bar = df.loc[i + h]
                # Check Stop Loss
                if cur_bar['low'] <= entry_p * (1.0 - STOP_LOSS):
                    exit_p = entry_p * (1.0 - STOP_LOSS)
                    exit_t = cur_bar['ts']
                    pnl = -STOP_LOSS - (2 * FEE_RATE)
                    break
                # Check Take Profit
                elif cur_bar['high'] >= entry_p * (1.0 + TAKE_PROFIT):
                    exit_p = entry_p * (1.0 + TAKE_PROFIT)
                    exit_t = cur_bar['ts']
                    pnl = TAKE_PROFIT - (2 * FEE_RATE)
                    break
                elif h == HOLD_BARS:
                    exit_p = cur_bar['close']
                    exit_t = cur_bar['ts']
                    pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
            
            trades.append({
                'symbol': symbol_name,
                'entry_time': entry_t,
                'exit_time': exit_t,
                'type': 'LONG',
                'entry_price': entry_p,
                'exit_price': exit_p,
                'pnl': pnl
            })
            i += HOLD_BARS  # cooldown
        else:
            i += 1
            
    df_trades = pd.DataFrame(trades)
    return df_trades

print("=" * 100)
print("  【闪迪 (SNDK) & 美光 (MU) 高波动起爆策略实测 (P1 ATR Compression Breakout)】")
print("=" * 100)

for sym in ['SNDK', 'MU', 'SOXL']:
    df_s = df_all[df_all['symbol'] == sym]
    if len(df_s) == 0:
        continue
    trades = backtest_symbol_alphas(sym, df_s)
    
    if len(trades) > 0:
        win_rate = (trades['pnl'] > 0).mean() * 100
        total_pnl = trades['pnl'].sum() * 100
        gross_profit = trades[trades['pnl'] > 0]['pnl'].sum()
        gross_loss = abs(trades[trades['pnl'] < 0]['pnl'].sum()) + 1e-8
        profit_factor = gross_profit / gross_loss
        avg_win = trades[trades['pnl'] > 0]['pnl'].mean() * 100 if len(trades[trades['pnl'] > 0]) > 0 else 0.0
        avg_loss = trades[trades['pnl'] < 0]['pnl'].mean() * 100 if len(trades[trades['pnl'] < 0]) > 0 else 0.0
        
        # Compound Return
        cum = (1.0 + trades['pnl']).cumprod()
        total_cum_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        
        print(f"\n标的: 【{sym}】 (总样本: {len(df_s):,} 根小时线 | 交易次数: {len(trades)} 笔)")
        print("-" * 75)
        print(f"  • 胜率 (Win Rate)         : {win_rate:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)  : {profit_factor:.2f}")
        print(f"  • 累计复利收益 (Net Comp) : {total_cum_ret:+.2f}%")
        print(f"  • 平均单笔盈利 vs 亏损   : +{avg_win:.2f}% / {avg_loss:.2f}%")
        print(f"  • 最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 75)
    else:
        print(f"[{sym}] No trades generated.")

print("=" * 100)
