"""
Official Standard Engine Backtest for Top 3 Narrative Assets: SNDK, MU, SPCX
=============================================================================
Rules:
1. Assets: SNDK (AI Storage), MU (Micron), SPCX (SpaceX)
2. Trading Window: Weekdays (Monday - Friday), 21:30 to 04:00 Beijing (13:30 to 20:00 UTC)
3. Strategy: Opening Liquidity Sweep Pinbar Shakeout -> 5M Trend Continuation
4. Risk Management:
   - Initial Stop Loss: Pinbar extreme tip (risk ~1.2% - 1.8%)
   - Breakeven Shift: Move SL to entry price once profit >= 1.2R
   - Dynamic Trailing: Profit Lock along EMA9
   - EOD Hard Close: 100% Cash by 04:00 Beijing (20:00 UTC)
5. Friction: 0.05% Taker fee on entry and exit.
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

FEE_RATE = 0.0005  # 0.05% Taker fee

def backtest_standard_symbol(symbol: str, df_s: pd.DataFrame):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['weekday'] = df['ts'].dt.weekday  # 0=Mon, 4=Fri, 5=Sat, 6=Sun
    
    # Calculate indicators
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['lower_wick_ratio'] = (df[['open', 'close']].min(axis=1) - df['low']) / df['range_len']
    df['upper_wick_ratio'] = (df['high'] - df[['open', 'close']].max(axis=1)) / df['range_len']
    
    ann_vol = df['close'].pct_change().std() * np.sqrt(24 * 365) * 100
    
    unique_dates = sorted(df['date_utc'].unique())
    US_SESSION_HOURS = set(range(13, 21))
    
    trades = []
    
    for cur_date in unique_dates:
        # Weekday filter (Mon-Fri)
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
                
                # Liquidity Sweep Pinbar Filter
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
                        'type': 'LONG' if pos_dir == 1 else 'SHORT',
                        'entry_time': entry_t,
                        'exit_time': exit_t,
                        'entry_p': entry_p,
                        'exit_p': exit_p,
                        'exit_reason': exit_reason,
                        'pnl': pnl
                    })
                    break # 1 trade per day per symbol
                    
    return pd.DataFrame(trades), ann_vol

print("=" * 110)
print("  【XNLH 官方标准引擎实测总览：三大核心高热标的 (SNDK / SPCX / MU)】")
print("  • 规则：工作日 (周一至周五) | 纯美股时段 (21:30~04:00) | 插针顺势 + 保本锁盈 + 收盘强平")
print("=" * 110)

all_trades_list = []

for sym in ['SNDK', 'SPCX', 'MU']:
    df_s = df_all[df_all['symbol'] == sym]
    if len(df_s) == 0:
        print(f"[{sym}] No data found.")
        continue
        
    df_tr, ann_vol = backtest_standard_symbol(sym, df_s)
    
    if len(df_tr) > 0:
        all_trades_list.append(df_tr)
        wr = (df_tr['pnl'] > 0).mean() * 100
        gp = df_tr[df_tr['pnl'] > 0]['pnl'].sum()
        gl = abs(df_tr[df_tr['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        avg_w = df_tr[df_tr['pnl'] > 0]['pnl'].mean() * 100 if len(df_tr[df_tr['pnl'] > 0]) > 0 else 0.0
        avg_l = df_tr[df_tr['pnl'] < 0]['pnl'].mean() * 100 if len(df_tr[df_tr['pnl'] < 0]) > 0 else 0.0
        win_loss_r = avg_w / (abs(avg_l) + 1e-5)
        
        cum = (1.0 + df_tr['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
        
        pl_cnt = sum(df_tr['exit_reason'] == 'PROFIT_LOCK')
        be_cnt = sum(df_tr['exit_reason'] == 'BREAKEVEN')
        sl_cnt = sum(df_tr['exit_reason'] == 'STOP_LOSS')
        close_cnt = sum(df_tr['exit_reason'] == 'US_CLOSE')
        
        t_min = str(df_s['ts'].min())[:10]
        t_max = str(df_s['ts'].max())[:10]
        
        print(f"\n标的: 【{sym:6s}】 (样本: {len(df_s):,} 根小时线 | 时间: {t_min} ~ {t_max} | 年化波动: {ann_vol:.1f}%)")
        print("-" * 88)
        print(f"  • 总交易次数                  : {len(df_tr):d} 笔 (纯美股工作日夜晚)")
        print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
        print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
        print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f}x (平均大赚 +{avg_w:.2f}% / 止损仅 {avg_l:.2f}%)")
        print(f"  • 累计复利净收益 (Net Return) : {tot_ret:+.2f}%")
        print(f"  • 出场分布                    : 动态锁盈 {pl_cnt} 笔 | 保本出局 {be_cnt} 笔 | 严格止损 {sl_cnt} 笔 | 收盘落袋 {close_cnt} 笔")
        print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
        print("-" * 88)

# Combined 3-Asset Portfolio Performance
if all_trades_list:
    df_combined = pd.concat(all_trades_list, ignore_index=True).sort_values('entry_time').reset_index(drop=True)
    c_wr = (df_combined['pnl'] > 0).mean() * 100
    c_gp = df_combined[df_combined['pnl'] > 0]['pnl'].sum()
    c_gl = abs(df_combined[df_combined['pnl'] < 0]['pnl'].sum()) + 1e-8
    c_pf = c_gp / c_gl
    c_avg_w = df_combined[df_combined['pnl'] > 0]['pnl'].mean() * 100
    c_avg_l = df_combined[df_combined['pnl'] < 0]['pnl'].mean() * 100
    c_win_loss_r = c_avg_w / abs(c_avg_l)
    
    # Portfolio compound return (equal weighting / 1 slot per trade)
    c_cum = (1.0 + (df_combined['pnl'] / 2.0)).cumprod() # 50% position size per trade
    c_tot_ret = (c_cum.iloc[-1] - 1.0) * 100
    c_mdd = ((c_cum - c_cum.cummax()) / c_cum.cummax()).min() * 100
    
    print("\n" + "=" * 110)
    print("  🌟 【SNDK + SPCX + MU 三大核心标的组合总账本 (Portfolio Total)】")
    print("=" * 110)
    print(f"  • 组合总交易次数              : {len(df_combined)} 笔")
    print(f"  • 组合综合胜率 (Win Rate)     : {c_wr:.1f}%")
    print(f"  • 组合综合盈亏比 (PF)         : {c_pf:.2f}")
    print(f"  • 组合单笔盈亏比 (Gain/Loss)  : {c_win_loss_r:.2f}x (平均赚 +{c_avg_w:.2f}% / 止损 {c_avg_l:.2f}%)")
    print(f"  • 组合累计复利净收益          : {c_tot_ret:+.2f}% (半仓平滑运作)")
    print(f"  • 组合最大回撤 (Max Drawdown) : {c_mdd:.2f}%")
    print("=" * 110)
