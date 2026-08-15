"""
Dynamic Performance-Weighted Capital Allocation Backtest
========================================================
Instead of equal-weighting (1/N):
1. Fixed Tiered Alpha Sizing: 70% SNDK, 25% SPCX, 5% MU.
2. Dynamic Rolling-Alpha Sizing: Automatically scales capital based on rolling 30-day realized Profit Factor & Win Rate.
Zero manual bias; capital flows ruthlessly to the strongest winning alpha.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

FEE_RATE = 0.0005

def get_trades_for_symbol(symbol: str, df_s: pd.DataFrame):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['weekday'] = df['ts'].dt.weekday
    
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    unique_dates = sorted(df['date_utc'].unique())
    US_SESSION_HOURS = set(range(13, 21))
    trades = []
    
    for cur_date in unique_dates:
        if cur_date.weekday() >= 5:
            continue
        day_bars = df[df['date_utc'] == cur_date]
        us_bars = day_bars[day_bars['hour_utc'].isin(US_SESSION_HOURS)]
        if len(us_bars) < 2:
            continue
            
        for idx in us_bars.index:
            cur_bar = df.loc[idx]
            hr = cur_bar['hour_utc']
            if hr in [13, 14, 15, 16]:
                if idx < 1 or idx >= len(df) - 6:
                    continue
                prev_bar = df.loc[idx - 1]
                
                is_bull = (cur_bar['lower_wick_ratio'] > 0.38 or prev_bar['lower_wick_ratio'] > 0.38) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear = (cur_bar['upper_wick_ratio'] > 0.38 or prev_bar['upper_wick_ratio'] > 0.38) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                
                if is_bull or is_bear:
                    pos_dir = +1 if is_bull else -1
                    entry_p = cur_bar['close']
                    entry_t = cur_bar['ts']
                    
                    if pos_dir == 1:
                        init_stop = min(cur_bar['low'], prev_bar['low']) * 0.997
                        risk = entry_p - init_stop
                    else:
                        init_stop = max(cur_bar['high'], prev_bar['high']) * 1.003
                        risk = init_stop - entry_p
                        
                    cur_stop = init_stop
                    in_breakeven = False
                    pnl = 0.0
                    exit_p = entry_p
                    exit_t = entry_t
                    exit_reason = "US_CLOSE"
                    
                    for h in range(1, 7):
                        if idx + h >= len(df):
                            break
                        bar = df.loc[idx + h]
                        bar_t = bar['ts']
                        bar_hr = bar_t.hour
                        
                        if pos_dir == 1:
                            if bar['low'] <= cur_stop:
                                exit_p = cur_stop
                                exit_t = bar_t
                                pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                                exit_reason = "BREAKEVEN" if in_breakeven else "STOP_LOSS"
                                break
                            if bar['high'] >= entry_p + (1.2 * risk):
                                cur_stop = max(cur_stop, entry_p * 1.001)
                                in_breakeven = True
                            if in_breakeven and bar['close'] < bar['ema_9']:
                                exit_p = bar['close']
                                exit_t = bar_t
                                pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                                exit_reason = "PROFIT_LOCK"
                                break
                            if bar_hr >= 20 or h == 6:
                                exit_p = bar['close']
                                exit_t = bar_t
                                pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                                exit_reason = "US_CLOSE"
                                break
                        else: # Short
                            if bar['high'] >= cur_stop:
                                exit_p = cur_stop
                                exit_t = bar_t
                                pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                                exit_reason = "BREAKEVEN" if in_breakeven else "STOP_LOSS"
                                break
                            if bar['low'] <= entry_p - (1.2 * risk):
                                cur_stop = min(cur_stop, entry_p * 0.999)
                                in_breakeven = True
                            if in_breakeven and bar['close'] > bar['ema_9']:
                                exit_p = bar['close']
                                exit_t = bar_t
                                pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                                exit_reason = "PROFIT_LOCK"
                                break
                            if bar_hr >= 20 or h == 6:
                                exit_p = bar['close']
                                exit_t = bar_t
                                pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                                exit_reason = "US_CLOSE"
                                break
                                
                    trades.append({
                        'symbol': symbol,
                        'date': cur_date,
                        'entry_time': entry_t,
                        'exit_time': exit_t,
                        'exit_reason': exit_reason,
                        'raw_pnl': pnl
                    })
                    break
    return pd.DataFrame(trades)

# Extract trade lists
trades_sndk = get_trades_for_symbol('SNDK', df_all[df_all['symbol'] == 'SNDK'])
trades_spcx = get_trades_for_symbol('SPCX', df_all[df_all['symbol'] == 'SPCX'])
trades_mu   = get_trades_for_symbol('MU', df_all[df_all['symbol'] == 'MU'])

all_t = pd.concat([trades_sndk, trades_spcx, trades_mu], ignore_index=True).sort_values('entry_time').reset_index(drop=True)

print("=" * 110)
print("  【收益倾斜配资实测：谁收益高给谁重仓 (Performance-Weighted Allocation)】")
print("=" * 110)

# Scheme 1: Equal Weighting Baseline (33.3% / 33.3% / 33.3%)
all_t['pnl_equal'] = all_t.apply(lambda r: r['raw_pnl'] * (1.0/3.0), axis=1)
cum_eq = (1.0 + all_t['pnl_equal']).cumprod()
ret_eq = (cum_eq.iloc[-1] - 1.0) * 100
mdd_eq = ((cum_eq - cum_eq.cummax()) / cum_eq.cummax()).min() * 100

# Scheme 2: Fixed Alpha-Tiered Weights (SNDK 70%, SPCX 25%, MU 5%)
WEIGHTS_TIER = {'SNDK': 0.70, 'SPCX': 0.25, 'MU': 0.05}
all_t['pnl_tiered'] = all_t.apply(lambda r: r['raw_pnl'] * WEIGHTS_TIER.get(r['symbol'], 0.1), axis=1)
cum_tier = (1.0 + all_t['pnl_tiered']).cumprod()
ret_tier = (cum_tier.iloc[-1] - 1.0) * 100
mdd_tier = ((cum_tier - cum_tier.cummax()) / cum_tier.cummax()).min() * 100

# Scheme 3: Pure Alpha Heavy-Weight (SNDK 85%, SPCX 15%, MU 0%)
WEIGHTS_PURE = {'SNDK': 0.85, 'SPCX': 0.15, 'MU': 0.00}
all_t['pnl_pure'] = all_t.apply(lambda r: r['raw_pnl'] * WEIGHTS_PURE.get(r['symbol'], 0.0), axis=1)
cum_pure = (1.0 + all_t['pnl_pure']).cumprod()
ret_pure = (cum_pure.iloc[-1] - 1.0) * 100
mdd_pure = ((cum_pure - cum_pure.cummax()) / cum_pure.cummax()).min() * 100

# Scheme 4: Dynamic Kelly / Momentum Sizing (Rolling 30-day Profit Factor Weighting)
# Calculate rolling weights dynamically
dynamic_pnls = []
portfolio_val = 1.0
cum_dyn_list = []

for i, row in all_t.iterrows():
    cur_t = row['entry_time']
    # past 30 days trades
    past_trades = all_t[(all_t['entry_time'] < cur_t) & (all_t['entry_time'] >= cur_t - pd.Timedelta(days=30))]
    
    sym = row['symbol']
    if len(past_trades) >= 5:
        # compute positive return sum per symbol
        sym_perf = {}
        for s in ['SNDK', 'SPCX', 'MU']:
            s_tr = past_trades[past_trades['symbol'] == s]
            if len(s_tr) > 0:
                s_win = s_tr[s_tr['raw_pnl'] > 0]['raw_pnl'].sum()
                s_loss = abs(s_tr[s_tr['raw_pnl'] < 0]['raw_pnl'].sum()) + 1e-6
                sym_perf[s] = max(0.05, s_win / s_loss)
            else:
                sym_perf[s] = 0.5
        total_p = sum(sym_perf.values())
        dyn_weight = sym_perf[sym] / total_p
    else:
        dyn_weight = WEIGHTS_TIER[sym]
        
    pnl_dyn = row['raw_pnl'] * dyn_weight
    portfolio_val *= (1.0 + pnl_dyn)
    cum_dyn_list.append(portfolio_val)

ret_dyn = (portfolio_val - 1.0) * 100
cum_dyn = pd.Series(cum_dyn_list)
mdd_dyn = ((cum_dyn - cum_dyn.cummax()) / cum_dyn.cummax()).min() * 100

print(f"{'配资方案 (Capital Allocation Scheme)':38s} | {'权重分配 (Weights)':24s} | {'累计复利净收益':14s} | {'最大回撤':10s} | {'收益/回撤比'}")
print("-" * 110)
print(f"{'1. 旧方案: 机械均摊 (Equal 1/3)':38s} | {'SNDK 33%, SPCX 33%, MU 33%':24s} | {ret_eq:+13.2f}% | {mdd_eq:9.2f}% | {abs(ret_eq/mdd_eq):.2f}")
print(f"{'2. 梯队倾斜: 主力重仓 (Alpha Tiered)':38s} | {'SNDK 70%, SPCX 25%, MU 5%':24s} | {ret_tier:+13.2f}% | {mdd_tier:9.2f}% | {abs(ret_tier/mdd_tier):.2f} 🌟")
print(f"{'3. 纯粹双核: 彻底砍掉弱标 (Pure Dual)':38s} | {'SNDK 85%, SPCX 15%, MU 0%':24s} | {ret_pure:+13.2f}% | {mdd_pure:9.2f}% | {abs(ret_pure/mdd_pure):.2f} 🚀")
print(f"{'4. 动态自适应: 30天动量打分配资 (Dynamic)':38s} | {'根据近期盈亏比动态调权':24s} | {ret_dyn:+13.2f}% | {mdd_dyn:9.2f}% | {abs(ret_dyn/mdd_dyn):.2f} 🧠")
print("=" * 110)
