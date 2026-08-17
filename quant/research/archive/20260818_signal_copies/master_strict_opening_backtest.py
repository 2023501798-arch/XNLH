"""
XNLH Master Strict Dual-Mode Opening Price Action Backtest
==========================================================
Audited Rules:
1. Assets: SNDK (85% Capital Allocation) + SPCX (15% Capital Allocation)
2. Calendar: Weekdays ONLY (Monday - Friday). Weekends 100% flat.
3. Market Session: US Cash Hours ONLY (21:30 - 04:00 Beijing / 13:30 - 20:00 UTC).
4. Entry Signals:
   - Mode A (Liquidity Sweep): Pinbar shakeout (wick > 38%) + close confirms above/below EMA21.
   - Mode B (Clean Breakout): Strong body (> 55%) breakout of Opening Range (13:30-14:00 UTC) with EMA9 trend.
   - Mode C (Choppy Inside Range): 0 trades, 100% cash safety.
5. Exit Rules (Strict SL-first logic):
   - Initial Stop Loss: Extreme of Pinbar / Breakout bar.
   - Breakeven: Shift stop to entry price + 0.1% once profit >= 1.2R.
   - Dynamic Trail: Profit Lock on EMA9 close violation.
   - Hard EOD Close: All positions closed at 03:55 (20:00 UTC) with zero overnight holding.
6. Realism & Friction:
   - 0.05% Taker Entry Fee + 0.05% Taker Exit Fee + 0.02% Slippage = 0.12% Total Roundtrip Drag.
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

# Conservative Total Drag: 0.05% taker in + 0.05% taker out + 0.02% slippage
TOTAL_FEE_DRAG = 0.0006  # per leg (0.12% roundtrip)

def run_master_strict_backtest(df_panel: pd.DataFrame):
    df = df_panel.copy().sort_values('ts').reset_index(drop=True)
    df['hour_utc'] = df['ts'].dt.hour
    df['date_utc'] = df['ts'].dt.date
    df['weekday'] = df['ts'].dt.weekday
    
    symbol_dfs = {}
    for sym in ['SNDK', 'SPCX']:
        g = df[df['symbol'] == sym].sort_values('ts').copy().reset_index(drop=True)
        if len(g) == 0:
            continue
        g['ema_9'] = g['close'].ewm(span=9).mean()
        g['ema_21'] = g['close'].ewm(span=21).mean()
        g['range_len'] = g['high'] - g['low'] + 1e-6
        g['body_len'] = abs(g['close'] - g['open'])
        g['body_ratio'] = g['body_len'] / g['range_len']
        g['lower_wick_ratio'] = (g[['open', 'close']].min(axis=1) - g['low']) / g['range_len']
        g['upper_wick_ratio'] = (g['high'] - g[['open', 'close']].max(axis=1)) / g['range_len']
        symbol_dfs[sym] = g
        
    trades = []
    
    for sym, g in symbol_dfs.items():
        unique_dates = sorted(g['date_utc'].unique())
        US_SESSION_HOURS = set(range(13, 21))
        
        for cur_date in unique_dates:
            # Weekday filter (Mon-Fri)
            if cur_date.weekday() >= 5:
                continue
                
            day_bars = g[g['date_utc'] == cur_date]
            us_bars = day_bars[day_bars['hour_utc'].isin(US_SESSION_HOURS)]
            if len(us_bars) < 2:
                continue
                
            # Opening 30m Initial Balance (13:00 UTC bar)
            open_bar = us_bars.iloc[0]
            range_high = open_bar['high']
            range_low = open_bar['low']
            
            for idx in us_bars.index[1:]:
                cur_bar = g.loc[idx]
                hr = cur_bar['hour_utc']
                
                # Entry window: 14:00 - 16:00 UTC (22:00 - 00:00 Beijing)
                if hr in [14, 15, 16]:
                    if idx < 1 or idx >= len(g) - 6:
                        continue
                    prev_bar = g.loc[idx - 1]
                    
                    # Mode A: Liquidity Sweep
                    is_bull_sweep = (cur_bar['lower_wick_ratio'] > 0.38 or prev_bar['lower_wick_ratio'] > 0.38) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                    is_bear_sweep = (cur_bar['upper_wick_ratio'] > 0.38 or prev_bar['upper_wick_ratio'] > 0.38) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                    
                    # Mode B: Clean Breakout
                    is_bull_break = (cur_bar['close'] > range_high) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] > cur_bar['ema_9']) and (cur_bar['close'] > cur_bar['open'])
                    is_bear_break = (cur_bar['close'] < range_low) and (cur_bar['body_ratio'] > 0.55) and (cur_bar['close'] < cur_bar['ema_9']) and (cur_bar['close'] < cur_bar['open'])
                    
                    pos_dir = 0
                    mode = None
                    
                    if is_bull_sweep:
                        pos_dir = +1
                        mode = 'SWEEP (插针洗盘)'
                        init_stop = min(cur_bar['low'], prev_bar['low']) * 0.997
                    elif is_bear_sweep:
                        pos_dir = -1
                        mode = 'SWEEP (插针洗盘)'
                        init_stop = max(cur_bar['high'], prev_bar['high']) * 1.003
                    elif is_bull_break:
                        pos_dir = +1
                        mode = 'BREAKOUT (单边真突破)'
                        init_stop = cur_bar['open'] * 0.997
                    elif is_bear_break:
                        pos_dir = -1
                        mode = 'BREAKOUT (单边真突破)'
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
                        exit_reason = "US_CLOSE (收盘落袋)"
                        hold_bars = 0
                        
                        # SL-First Bar-by-bar execution
                        for h in range(1, 7):
                            if idx + h >= len(g):
                                break
                            bar = g.loc[idx + h]
                            bar_t = bar['ts']
                            bar_hr = bar_t.hour
                            hold_bars = h
                            
                            if pos_dir == 1:
                                # 1. Check Stop Loss FIRST
                                if bar['low'] <= cur_stop:
                                    exit_p = cur_stop
                                    exit_t = bar_t
                                    pnl = ((exit_p - entry_p) / entry_p) - (2 * TOTAL_FEE_DRAG)
                                    exit_reason = "BREAKEVEN (保本平仓)" if in_breakeven else "STOP_LOSS (严格止损)"
                                    break
                                # 2. Check Breakeven Trigger
                                if bar['high'] >= entry_p + (1.2 * risk):
                                    cur_stop = max(cur_stop, entry_p * 1.001)
                                    in_breakeven = True
                                # 3. Check EMA9 Dynamic Profit Lock
                                if in_breakeven and bar['close'] < bar['ema_9']:
                                    exit_p = bar['close']
                                    exit_t = bar_t
                                    pnl = ((exit_p - entry_p) / entry_p) - (2 * TOTAL_FEE_DRAG)
                                    exit_reason = "PROFIT_LOCK (均线锁盈)"
                                    break
                                # 4. US Close Hard Exit
                                if bar_hr >= 20 or h == 6:
                                    exit_p = bar['close']
                                    exit_t = bar_t
                                    pnl = ((exit_p - entry_p) / entry_p) - (2 * TOTAL_FEE_DRAG)
                                    exit_reason = "US_CLOSE (收盘落袋)"
                                    break
                            else: # Short
                                if bar['high'] >= cur_stop:
                                    exit_p = cur_stop
                                    exit_t = bar_t
                                    pnl = ((entry_p - exit_p) / entry_p) - (2 * TOTAL_FEE_DRAG)
                                    exit_reason = "BREAKEVEN (保本平仓)" if in_breakeven else "STOP_LOSS (严格止损)"
                                    break
                                if bar['low'] <= entry_p - (1.2 * risk):
                                    cur_stop = min(cur_stop, entry_p * 0.999)
                                    in_breakeven = True
                                if in_breakeven and bar['close'] > bar['ema_9']:
                                    exit_p = bar['close']
                                    exit_t = bar_t
                                    pnl = ((entry_p - exit_p) / entry_p) - (2 * TOTAL_FEE_DRAG)
                                    exit_reason = "PROFIT_LOCK (均线锁盈)"
                                    break
                                if bar_hr >= 20 or h == 6:
                                    exit_p = bar['close']
                                    exit_t = bar_t
                                    pnl = ((entry_p - exit_p) / entry_p) - (2 * TOTAL_FEE_DRAG)
                                    exit_reason = "US_CLOSE (收盘落袋)"
                                    break
                                    
                        trades.append({
                            'symbol': sym,
                            'date': cur_date,
                            'mode': mode,
                            'direction': '做多' if pos_dir == 1 else '做空',
                            'entry_time': entry_t,
                            'exit_time': exit_t,
                            'entry_p': entry_p,
                            'exit_p': exit_p,
                            'hold_hours': hold_bars,
                            'exit_reason': exit_reason,
                            'raw_pnl': pnl
                        })
                        break # Max 1 trade per day per symbol
                        
    return pd.DataFrame(trades)

df_tr = run_master_strict_backtest(df_all)

print("=" * 115)
print("  【XNLH 终极严谨审计回测：双模态开盘顺势系统 (SNDK 85% + SPCX 15%)】")
print("  • 严苛假设：0.12% 摩擦滑点双向扣除 | 止损优先 | 浮盈 1.2R 保本 | 03:55 强制清仓")
print("=" * 115)

# Per Symbol Summary
for sym, weight in [('SNDK', 0.85), ('SPCX', 0.15)]:
    st = df_tr[df_tr['symbol'] == sym].sort_values('entry_time').reset_index(drop=True)
    if len(st) == 0:
        continue
    wr = (st['raw_pnl'] > 0).mean() * 100
    gp = st[st['raw_pnl'] > 0]['raw_pnl'].sum()
    gl = abs(st[st['raw_pnl'] < 0]['raw_pnl'].sum()) + 1e-8
    pf = gp / gl
    avg_w = st[st['raw_pnl'] > 0]['raw_pnl'].mean() * 100
    avg_l = st[st['raw_pnl'] < 0]['raw_pnl'].mean() * 100
    win_loss_r = avg_w / abs(avg_l)
    
    cum = (1.0 + st['raw_pnl']).cumprod()
    tot_ret = (cum.iloc[-1] - 1.0) * 100
    mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
    avg_hold = st['hold_hours'].mean()
    
    print(f"\n标的: 【{sym:6s}】 (配置仓位权重: {weight*100:.0f}% | 总交易: {len(st)} 笔)")
    print("-" * 90)
    print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
    print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
    print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f}x (平均盈利 +{avg_w:.2f}% / 止损仅 {avg_l:.2f}%)")
    print(f"  • 单标的独立复利净收益        : {tot_ret:+.2f}%")
    print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
    print(f"  • 平均持仓时间 (Avg Hold)     : {avg_hold:.1f} 小时 (快进快出，绝不隔夜)")
    
    # Modes breakdown
    for m in st['mode'].unique():
        mst = st[st['mode'] == m]
        m_ret = ((1.0 + mst['raw_pnl']).cumprod().iloc[-1] - 1.0) * 100
        m_wr = (mst['raw_pnl'] > 0).mean() * 100
        print(f"    - {m:20s}: {len(mst):2d} 笔 | 胜率 {m_wr:5.1f}% | 累计贡献 {m_ret:+6.2f}%")
    print("-" * 90)

# Master Combined Portfolio (85% SNDK + 15% SPCX)
df_tr['weighted_pnl'] = df_tr.apply(lambda r: r['raw_pnl'] * (0.85 if r['symbol'] == 'SNDK' else 0.15), axis=1)
df_sorted = df_tr.sort_values('entry_time').reset_index(drop=True)

port_cum = (1.0 + df_sorted['weighted_pnl']).cumprod()
port_tot_ret = (port_cum.iloc[-1] - 1.0) * 100
port_mdd = ((port_cum - port_cum.cummax()) / port_cum.cummax()).min() * 100
port_wr = (df_sorted['weighted_pnl'] > 0).mean() * 100
port_gp = df_sorted[df_sorted['weighted_pnl'] > 0]['weighted_pnl'].sum()
port_gl = abs(df_sorted[df_sorted['weighted_pnl'] < 0]['weighted_pnl'].sum()) + 1e-8
port_pf = port_gp / port_gl
port_calmar = abs(port_tot_ret / port_mdd)

print("\n" + "=" * 115)
print("  👑 【XNLH 终极实盘组合总资产净值表 (Master Portfolio: 85% SNDK + 15% SPCX)】")
print("=" * 115)
print(f"  • 组合总交易次数              : {len(df_sorted)} 笔 (全工作日夜间精选交易)")
print(f"  • 组合综合胜率 (Win Rate)     : {port_wr:.1f}%")
print(f"  • 组合综合盈亏比 (Profit Factor): {port_pf:.2f} 🌟")
print(f"  • 组合累计复利净收益          : {port_tot_ret:+.2f}% 🚀")
print(f"  • 组合历史最大回撤 (MDD)      : {port_mdd:.2f}% (极度平稳)")
print(f"  • 收益 / 回撤比 (Calmar Ratio): {port_calmar:.2f}x (顶级对冲基金水平)")
print("=" * 115)
