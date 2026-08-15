"""
Cross-Asset Universality Test: Opening Sweep & Trend Continuation across Multiple High-Beta Assets.
===================================================================================================
Tests across:
- Semiconductor / US Tech Synthetics: SNDK, MU, SOXL, NVDA
- High-Beta Crypto: HYPE (98.4% vol), ZEC (119.8% vol), ETH, BTC
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

# Load semiconductor data
con1 = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_semi = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con1)
df_semi['ts'] = pd.to_datetime(df_semi['ts'])
con1.close()

# Load alpha_os data (HYPE, ZEC, BTC, ETH)
con2 = sqlite3.connect('d:/XNLH/data/alpha_os.db')
df_crypto = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con2)
df_crypto['ts'] = pd.to_datetime(df_crypto['ts'])
con2.close()

FEE_RATE = 0.0005

def evaluate_sweep_strategy(symbol: str, df_s: pd.DataFrame, is_us_stock: bool = True):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['weekday'] = df['ts'].dt.weekday
    
    # Calculate indicators
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    # Annualized Volatility
    ann_vol = df['close'].pct_change().std() * np.sqrt(24 * 365) * 100
    
    trades = []
    
    # Opening window: 13:00 to 16:00 UTC (US Market Cash Open)
    for i in range(25, len(df) - 6):
        cur = df.loc[i]
        prev = df.loc[i - 1]
        
        # Filter: Weekday only (Mon-Fri) & US Open Window (13-16 UTC)
        if cur['weekday'] < 5 and cur['hour_utc'] in [13, 14, 15, 16]:
            is_bull = (cur['lower_wick_ratio'] > 0.38 or prev['lower_wick_ratio'] > 0.38) and (cur['close'] > cur['ema_21']) and (cur['close'] > cur['open'])
            is_bear = (cur['upper_wick_ratio'] > 0.38 or prev['upper_wick_ratio'] > 0.38) and (cur['close'] < cur['ema_21']) and (cur['close'] < cur['open'])
            
            if is_bull or is_bear:
                pos_dir = +1 if is_bull else -1
                entry_p = cur['close']
                entry_t = cur['ts']
                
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
                
                for h in range(1, 7):
                    bar = df.loc[i + h]
                    bar_hr = bar['hour_utc']
                    
                    if pos_dir == 1:
                        if bar['low'] <= cur_stop:
                            exit_p = cur_stop
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            break
                        if bar['high'] >= entry_p + (1.2 * risk):
                            cur_stop = max(cur_stop, entry_p * 1.001)
                            in_breakeven = True
                        if in_breakeven and bar['close'] < bar['ema_9']:
                            exit_p = bar['close']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            break
                        if bar_hr >= 20 or h == 6:
                            exit_p = bar['close']
                            pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                            break
                    else: # Short
                        if bar['high'] >= cur_stop:
                            exit_p = cur_stop
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            break
                        if bar['low'] <= entry_p - (1.2 * risk):
                            cur_stop = min(cur_stop, entry_p * 0.999)
                            in_breakeven = True
                        if in_breakeven and bar['close'] > bar['ema_9']:
                            exit_p = bar['close']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            break
                        if bar_hr >= 20 or h == 6:
                            exit_p = bar['close']
                            pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                            break
                            
                trades.append({'pnl': pnl})
                
    df_tr = pd.DataFrame(trades)
    return df_tr, ann_vol

print("=" * 105)
print("  【跨资产全景普适性大检验 (Cross-Asset Universality & Volatility Spectrum)】")
print("=" * 105)
print(f"{'标的 (Symbol)':12s} | {'资产分类 (Category)':18s} | {'年化波动率':10s} | {'交易笔数':8s} | {'胜率':8s} | {'盈亏比':8s} | {'单笔盈亏比':12s} | {'累计净收益'}")
print("-" * 105)

symbols_to_test = [
    ('SNDK', df_semi[df_semi['symbol'] == 'SNDK'], 'AI存储/高热题材'),
    ('HYPE', df_crypto[df_crypto['symbol'] == 'HYPE'], '高弹性新公链/生态'),
    ('ZEC',  df_crypto[df_crypto['symbol'] == 'ZEC'],  '高波动隐私币/题材'),
    ('MU',   df_semi[df_semi['symbol'] == 'MU'],     '美光半导体'),
    ('SOXL', df_semi[df_semi['symbol'] == 'SOXL'],   '3倍做多半导体'),
    ('NVDA', df_semi[df_semi['symbol'] == 'NVDA'],   '英伟达大白马'),
    ('ETH',  df_crypto[df_crypto['symbol'] == 'ETH'], '以太坊主流'),
    ('BTC',  df_crypto[df_crypto['symbol'] == 'BTC'], '比特币基准'),
]

for sym_name, sym_df, cat in symbols_to_test:
    if len(sym_df) == 0:
        continue
    trades_df, ann_vol = evaluate_sweep_strategy(sym_name, sym_df)
    
    if len(trades_df) > 0:
        wr = (trades_df['pnl'] > 0).mean() * 100
        gp = trades_df[trades_df['pnl'] > 0]['pnl'].sum()
        gl = abs(trades_df[trades_df['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        avg_w = trades_df[trades_df['pnl'] > 0]['pnl'].mean() * 100 if len(trades_df[trades_df['pnl'] > 0]) > 0 else 0.0
        avg_l = trades_df[trades_df['pnl'] < 0]['pnl'].mean() * 100 if len(trades_df[trades_df['pnl'] < 0]) > 0 else 0.0
        win_loss_r = avg_w / (abs(avg_l) + 1e-5)
        cum_ret = ((1.0 + trades_df['pnl']).cumprod().iloc[-1] - 1.0) * 100
        
        print(f"{sym_name:12s} | {cat:18s} | {ann_vol:8.1f}% | {len(trades_df):8d} | {wr:6.1f}% | {pf:6.2f} | {win_loss_r:6.2f}x ({avg_w:+.1f}%/{avg_l:.1f}%) | {cum_ret:+8.2f}%")

print("=" * 105)
