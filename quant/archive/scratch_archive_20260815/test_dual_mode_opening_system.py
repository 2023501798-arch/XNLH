"""
Dual-Mode Opening System:
- Pattern 1: Liquidity Sweep / Fakeout (插针洗盘反转顺势)
- Pattern 2: Clean Momentum Breakout (不插针，放量真阳线/真阴线突破开盘区间顺势)
- Pattern 3: No Pinbar & No Breakout (窄幅震荡，系统严格 0 交易空仓防守)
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

def run_dual_mode_test(symbol: str, df_s: pd.DataFrame):
    df = df_s.sort_values('ts').copy().reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['weekday'] = df['ts'].dt.weekday
    
    df['ema_9'] = df['close'].ewm(span=9).mean()
    df['ema_21'] = df['close'].ewm(span=21).mean()
    df['range_len'] = df['high'] - df['low'] + 1e-6
    df['body_len'] = abs(df['close'] - df['open'])
    df['body_ratio'] = df['body_len'] / df['range_len']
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
            
        # Initial Balance (13:00 UTC bar)
        open_bar = us_bars.iloc[0]
        range_high = open_bar['high']
        range_low = open_bar['low']
        
        for idx in us_bars.index[1:]:
            cur_bar = df.loc[idx]
            hr = cur_bar['hour_utc']
            if hr in [14, 15, 16]:
                prev_bar = df.loc[idx - 1]
                
                # Mode 1: Liquidity Sweep (插针洗盘)
                is_bull_sweep = (cur_bar['lower_wick_ratio'] > 0.38 or prev_bar['lower_wick_ratio'] > 0.38) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_sweep = (cur_bar['upper_wick_ratio'] > 0.38 or prev_bar['upper_wick_ratio'] > 0.38) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                
                # Mode 2: Clean Momentum Breakout (不插针，直接大实体真突破开盘区间)
                is_bull_breakout = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                is_bear_breakout = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])
                
                signal_type = None
                pos_dir = 0
                
                if is_bull_sweep:
                    pos_dir = +1
                    signal_type = "SWEEP"
                    init_stop = min(cur_bar['low'], prev_bar['low']) * 0.997
                elif is_bear_sweep:
                    pos_dir = -1
                    signal_type = "SWEEP"
                    init_stop = max(cur_bar['high'], prev_bar['high']) * 1.003
                elif is_bull_breakout:
                    pos_dir = +1
                    signal_type = "CLEAN_BREAKOUT"
                    init_stop = cur_bar['open'] * 0.997
                elif is_bear_breakout:
                    pos_dir = -1
                    signal_type = "CLEAN_BREAKOUT"
                    init_stop = cur_bar['open'] * 1.003
                    
                if pos_dir != 0:
                    entry_p = cur_bar['close']
                    entry_t = cur_bar['ts']
                    risk = abs(entry_p - init_stop)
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
                        'signal_type': signal_type,
                        'entry_time': entry_t,
                        'exit_time': exit_t,
                        'entry_p': entry_p,
                        'exit_p': exit_p,
                        'exit_reason': exit_reason,
                        'pnl': pnl
                    })
                    break
    return pd.DataFrame(trades)

print("=" * 110)
print("  【全场景覆盖实测：插针洗盘 vs 放量真突破 vs 无信号空仓 (Dual-Mode System)】")
print("=" * 110)

for sym in ['SNDK', 'SPCX']:
    df_s = df_all[df_all['symbol'] == sym]
    tr = run_dual_mode_test(sym, df_s)
    
    if len(tr) > 0:
        wr = (tr['pnl'] > 0).mean() * 100
        gp = tr[tr['pnl'] > 0]['pnl'].sum()
        gl = abs(tr[tr['pnl'] < 0]['pnl'].sum()) + 1e-8
        pf = gp / gl
        cum = (1.0 + tr['pnl']).cumprod()
        tot_ret = (cum.iloc[-1] - 1.0) * 100
        
        sweep_tr = tr[tr['signal_type'] == 'SWEEP']
        breakout_tr = tr[tr['signal_type'] == 'CLEAN_BREAKOUT']
        
        sweep_ret = ((1.0 + sweep_tr['pnl']).cumprod().iloc[-1] - 1.0) * 100 if len(sweep_tr) > 0 else 0.0
        breakout_ret = ((1.0 + breakout_tr['pnl']).cumprod().iloc[-1] - 1.0) * 100 if len(breakout_tr) > 0 else 0.0
        
        print(f"\n标的: 【{sym:6s}】 (全形态实测 | 总交易: {len(tr)} 笔):")
        print("-" * 85)
        print(f"  • 综合总胜率 (Win Rate)       : {wr:.1f}% | 综合盈亏比 (PF): {pf:.2f} | 累计净收益: {tot_ret:+.2f}%")
        print(f"  • 模式 1: 插针洗盘反转 (Sweep) : {len(sweep_tr)} 笔交易 | 贡献净收益 {sweep_ret:+.2f}%")
        print(f"  • 模式 2: 放量单边真突破 (Break): {len(breakout_tr)} 笔交易 | 贡献净收益 {breakout_ret:+.2f}%")
        print("-" * 85)

print("=" * 110)
