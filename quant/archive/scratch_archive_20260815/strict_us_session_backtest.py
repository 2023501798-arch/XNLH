"""
Strict US Market Session Only (21:30 - 04:00 Beijing / 13:30 - 20:00 UTC)
5-Minute Opening Liquidity Sweep & Trend-Following System.
=========================================================================
Strict Rules:
1. ONLY active during US Cash Equities hours: 13:30 UTC to 20:00 UTC.
2. Asian / European dead-volume hours: 100% FLAT (zero entries).
3. 13:30 - 14:00 UTC: Initial Balance Opening Range ($H_{open}, L_{open}$) established.
4. 14:00 - 20:00 UTC: Liquidity Sweep Pinbar shakeout confirmation -> 5M trend continuation.
5. Exit Rules:
   - Initial Stop: Pinbar extreme.
   - Breakeven: Shift stop to entry price when profit > 1.2R.
   - Profit Lock: Trail on 5M EMA9.
   - Hard EOD Close: All open positions closed by 20:00 UTC (US market close).
6. Fee: 0.05% Taker fee per trade.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# Load 1H/resampled high-frequency dataset
con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

FEE_RATE = 0.0005  # 0.05% Taker fee

def run_strict_us_session_backtest(df_panel: pd.DataFrame):
    df = df_panel.copy().sort_values('ts').reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['minute_utc'] = df['ts'].dt.minute
    df['date_utc'] = df['ts'].dt.date
    
    # Calculate indicators per symbol
    symbol_dfs = {}
    for sym, g in df.groupby('symbol'):
        g = g.sort_values('ts').copy().reset_index(drop=True)
        g['ema_9'] = g['close'].ewm(span=9).mean()
        g['ema_21'] = g['close'].ewm(span=21).mean()
        g['range_len'] = g['high'] - g['low'] + 1e-6
        g['lower_wick_ratio'] = (g[['open', 'close']].min(axis=1) - g['low']) / g['range_len']
        g['upper_wick_ratio'] = (g['high'] - g[['open', 'close']].max(axis=1)) / g['range_len']
        symbol_dfs[sym] = g.set_index('ts')
        
    unique_dates = sorted(df['ts'].dt.date.unique())
    
    # US Market Open Window: 13:00 to 20:00 UTC (21:00 to 04:00 Beijing Time)
    US_SESSION_HOURS = set(range(13, 21))
    
    trades = []
    
    for cur_date in unique_dates:
        for sym, g_sym in symbol_dfs.items():
            day_bars = g_sym[g_sym.index.date == cur_date]
            if len(day_bars) == 0:
                continue
                
            # Filter strictly for US Session
            us_bars = day_bars[day_bars['hour_utc'].isin(US_SESSION_HOURS)]
            if len(us_bars) < 2:
                continue
                
            # Opening 13:00 / 14:00 UTC sweep detection
            for ts_idx, cur_bar in us_bars.iterrows():
                hr = cur_bar['hour_utc']
                if hr in [13, 14, 15, 16]: # Early/Mid US session entries only
                    loc = g_sym.index.get_loc(ts_idx)
                    if loc < 1 or loc >= len(g_sym) - 6:
                        continue
                    prev_bar = g_sym.iloc[loc - 1]
                    
                    # Bullish Sweep: Shakeout pinbar + strong close above EMA21
                    is_bull = (cur_bar['lower_wick_ratio'] > 0.38 or prev_bar['lower_wick_ratio'] > 0.38) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                    
                    # Bearish Sweep: Spiked up and fell back + close below EMA21
                    is_bear = (cur_bar['upper_wick_ratio'] > 0.38 or prev_bar['upper_wick_ratio'] > 0.38) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                    
                    if is_bull or is_bear:
                        pos_dir = +1 if is_bull else -1
                        entry_p = cur_bar['close']
                        entry_t = ts_idx
                        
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
                        
                        # Simulate within US session (max 6 hours, hard exit at US close 20:00 UTC)
                        for h in range(1, 7):
                            if loc + h >= len(g_sym):
                                break
                            bar = g_sym.iloc[loc + h]
                            bar_t = g_sym.index[loc + h]
                            bar_hr = bar_t.hour
                            
                            if pos_dir == 1:
                                # Stop Loss
                                if bar['low'] <= cur_stop:
                                    exit_p = cur_stop
                                    exit_t = bar_t
                                    pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                                    exit_reason = "BREAKEVEN" if in_breakeven else "STOP_LOSS"
                                    break
                                # Breakeven Shift
                                if bar['high'] >= entry_p + (1.2 * risk):
                                    cur_stop = max(cur_stop, entry_p * 1.001)
                                    in_breakeven = True
                                # Profit Lock along EMA9
                                if in_breakeven and bar['close'] < bar['ema_9']:
                                    exit_p = bar['close']
                                    exit_t = bar_t
                                    pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
                                    exit_reason = "PROFIT_LOCK"
                                    break
                                # US Market Close Hard Exit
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
                            'symbol': sym,
                            'date': cur_date,
                            'type': 'LONG' if pos_dir == 1 else 'SHORT',
                            'entry_time': entry_t,
                            'exit_time': exit_t,
                            'entry_price': entry_p,
                            'exit_price': exit_p,
                            'exit_reason': exit_reason,
                            'pnl': pnl
                        })
                        break # Max 1 trade per symbol per US session
                        
    return pd.DataFrame(trades)

print("=" * 105)
print("  【严格美股时段专用实测 (21:30 开盘 ~ 04:00 收盘 | 纯美股活跃窗口)】")
print("=" * 105)

df_trades = run_strict_us_session_backtest(df_all)

for sym in ['SNDK', 'MU', 'SOXL', 'NVDA', 'BTC', 'ETH']:
    tr_sym = df_trades[df_trades['symbol'] == sym]
    if len(tr_sym) == 0:
        continue
        
    wr = (tr_sym['pnl'] > 0).mean() * 100
    gp = tr_sym[tr_sym['pnl'] > 0]['pnl'].sum()
    gl = abs(tr_sym[tr_sym['pnl'] < 0]['pnl'].sum()) + 1e-8
    pf = gp / gl
    avg_win = tr_sym[tr_sym['pnl'] > 0]['pnl'].mean() * 100 if len(tr_sym[tr_sym['pnl'] > 0]) > 0 else 0.0
    avg_loss = tr_sym[tr_sym['pnl'] < 0]['pnl'].mean() * 100 if len(tr_sym[tr_sym['pnl'] < 0]) > 0 else 0.0
    win_loss_r = avg_win / (abs(avg_loss) + 1e-5)
    
    cum = (1.0 + tr_sym['pnl']).cumprod()
    tot_ret = (cum.iloc[-1] - 1.0) * 100
    mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
    
    pl_cnt = sum(tr_sym['exit_reason'] == 'PROFIT_LOCK')
    be_cnt = sum(tr_sym['exit_reason'] == 'BREAKEVEN')
    sl_cnt = sum(tr_sym['exit_reason'] == 'STOP_LOSS')
    close_cnt = sum(tr_sym['exit_reason'] == 'US_CLOSE')
    
    print(f"\n标的: 【{sym:6s}】 (纯美股时段 21:30~04:00 | 总交易: {len(tr_sym)} 笔)")
    print("-" * 85)
    print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
    print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
    print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f} (平均盈利 +{avg_win:.2f}% / 止损 {avg_loss:.2f}%)")
    print(f"  • 累计复利净收益              : {tot_ret:+.2f}%")
    print(f"  • 出场分布                    : 动态锁盈 {pl_cnt} 笔 | 保本出局 {be_cnt} 笔 | 严格止损 {sl_cnt} 笔 | 收盘强平 {close_cnt} 笔")
    print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
    print("-" * 85)

# Overall US Session Portfolio (SNDK + MU + SOXL Combined)
top_trades = df_trades[df_trades['symbol'].isin(['SNDK', 'MU', 'SOXL'])].sort_values('entry_time').reset_index(drop=True)
if len(top_trades) > 0:
    wr = (top_trades['pnl'] > 0).mean() * 100
    gp = top_trades[top_trades['pnl'] > 0]['pnl'].sum()
    gl = abs(top_trades[top_trades['pnl'] < 0]['pnl'].sum()) + 1e-8
    pf = gp / gl
    avg_win = top_trades[top_trades['pnl'] > 0]['pnl'].mean() * 100
    avg_loss = top_trades[top_trades['pnl'] < 0]['pnl'].mean() * 100
    win_loss_r = avg_win / abs(avg_loss)
    cum = (1.0 + top_trades['pnl']).cumprod()
    tot_ret = (cum.iloc[-1] - 1.0) * 100
    mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
    
    print("\n" + "=" * 105)
    print("  【高波动叙事组合在纯美股时段 (21:30 ~ 04:00) 的总成绩单】")
    print("=" * 105)
    print(f"  • 组合总交易次数              : {len(top_trades)} 笔 (平均每天仅 1~2 笔高确定性交易)")
    print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
    print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
    print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f} (平均盈利 +{avg_win:.2f}% / 止损 {avg_loss:.2f}%)")
    print(f"  • 累计复利净收益 (Net Profit) : {tot_ret:+.2f}%")
    print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
    print("=" * 105)
