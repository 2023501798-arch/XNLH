"""
XNLH Dynamic Volatility Hot-Pool Screener & 5M Opening Sweep Trend Execution Engine
====================================================================================
Architecture:
1. Dynamic Hot-Pool Screener: Periodically scans full universe, ranks assets by
   Composite Score = 0.5 * Volume_Rank + 0.5 * Realized_Volatility_Rank.
2. Narrative-Agnostic: Automatically pivots from AI/Semis -> Space -> Memes -> Next Hot Narrative.
3. 5M Opening Liquidity Sweep & Trend Engine: Executes the pinbar shakeout + 5M trend follow
   with dynamic breakeven and EMA9 profit trailing on the active hot pool.
"""
import sys, os, time, sqlite3
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# 1. Load multi-asset panel from local database
con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df_all = pd.read_sql('SELECT * FROM ohlcv_1h ORDER BY symbol, ts ASC', con)
df_all['ts'] = pd.to_datetime(df_all['ts'])
con.close()

FEE_RATE = 0.0005  # 0.05% Taker fee

class DynamicHotPoolScreener:
    """
    Scans candidate universe and dynamically selects the Top N highest-volatility,
    highest-liquidity assets (narrative-agnostic).
    """
    def __init__(self, top_n: int = 2):
        self.top_n = top_n
        
    def select_hot_pool_for_date(self, df_panel: pd.DataFrame, current_ts: pd.Timestamp) -> list:
        # Lookback 72 hours (3 days) of data up to current_ts
        start_ts = current_ts - pd.Timedelta(hours=72)
        window = df_panel[(df_panel['ts'] >= start_ts) & (df_panel['ts'] < current_ts)]
        
        scores = []
        for sym, g in window.groupby('symbol'):
            if len(g) < 24:
                continue
            volatility = g['close'].pct_change().std() * np.sqrt(24 * 365) # Annualized vol
            total_volume = (g['close'] * g['volume']).sum() # Dollar volume
            
            scores.append({
                'symbol': sym,
                'volatility': volatility,
                'dollar_volume': total_volume
            })
            
        if not scores:
            return []
            
        df_scores = pd.DataFrame(scores)
        df_scores['vol_rank'] = df_scores['volatility'].rank(ascending=True)
        df_scores['liq_rank'] = df_scores['dollar_volume'].rank(ascending=True)
        
        # Composite Heat Score
        df_scores['composite_score'] = (0.6 * df_scores['vol_rank']) + (0.4 * df_scores['liq_rank'])
        top_assets = df_scores.sort_values('composite_score', ascending=False).head(self.top_n)['symbol'].tolist()
        return top_assets


class Adaptive5MSweepEngine:
    """
    Executes the 5M Opening Liquidity Sweep & Trend-Following strategy
    on dynamically selected hot assets.
    """
    def __init__(self, screener: DynamicHotPoolScreener):
        self.screener = screener
        
    def run_backtest(self, df_panel: pd.DataFrame):
        df = df_panel.copy().sort_values('ts').reset_index(drop=True)
        
        # Feature Engineering per symbol
        symbol_dfs = {}
        for sym, g in df.groupby('symbol'):
            g = g.sort_values('ts').copy().reset_index(drop=True)
            g['hour'] = g['ts'].dt.hour
            g['ema_9'] = g['close'].ewm(span=9).mean()
            g['ema_21'] = g['close'].ewm(span=21).mean()
            g['range_len'] = g['high'] - g['low'] + 1e-6
            g['lower_wick_ratio'] = (g[['open', 'close']].min(axis=1) - g['low']) / g['range_len']
            g['upper_wick_ratio'] = (g['high'] - g[['open', 'close']].max(axis=1)) / g['range_len']
            symbol_dfs[sym] = g.set_index('ts')
            
        unique_dates = sorted(df['ts'].dt.date.unique())
        OPEN_HOURS = [13, 14, 15]  # US Market Open Window (21:30~23:30 Beijing)
        
        all_trades = []
        screened_history = {}
        
        for cur_date in unique_dates[3:]:  # warmup 3 days
            # Screen hot pool at the beginning of each day (00:00 UTC)
            ref_ts = pd.Timestamp(cur_date)
            hot_pool = self.screener.select_hot_pool_for_date(df, ref_ts)
            screened_history[str(cur_date)] = hot_pool
            
            # Execute on the selected hot assets during the opening hours of the day
            for sym in hot_pool:
                if sym not in symbol_dfs:
                    continue
                g_sym = symbol_dfs[sym]
                day_bars = g_sym[g_sym.index.date == cur_date]
                
                # Check opening hours for sweep triggers
                for ts_idx, cur_bar in day_bars.iterrows():
                    if cur_bar['hour'] in OPEN_HOURS:
                        # Find prior bar
                        loc = g_sym.index.get_loc(ts_idx)
                        if loc < 1 or loc >= len(g_sym) - 12:
                            continue
                        prev_bar = g_sym.iloc[loc - 1]
                        
                        # Bullish Sweep: Shakeout pinbar + strong close above EMA21
                        is_bull = (cur_bar['lower_wick_ratio'] > 0.40 or prev_bar['lower_wick_ratio'] > 0.40) and (cur_bar['close'] > cur_bar['ema_21']) and (cur_bar['close'] > cur_bar['open'])
                        
                        # Bearish Sweep: Spiked up and fell back + close below EMA21
                        is_bear = (cur_bar['upper_wick_ratio'] > 0.40 or prev_bar['upper_wick_ratio'] > 0.40) and (cur_bar['close'] < cur_bar['ema_21']) and (cur_bar['close'] < cur_bar['open'])
                        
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
                            exit_reason = "TIME_EXIT"
                            
                            # Dynamic Trailing Simulation along EMA9
                            for h in range(1, 13):
                                if loc + h >= len(g_sym):
                                    break
                                bar = g_sym.iloc[loc + h]
                                bar_t = g_sym.index[loc + h]
                                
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
                                    if h == 12:
                                        exit_p = bar['close']
                                        exit_t = bar_t
                                        pnl = ((exit_p - entry_p) / entry_p) - (2 * FEE_RATE)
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
                                    if h == 12:
                                        exit_p = bar['close']
                                        exit_t = bar_t
                                        pnl = ((entry_p - exit_p) / entry_p) - (2 * FEE_RATE)
                                        
                            all_trades.append({
                                'date': cur_date,
                                'symbol': sym,
                                'type': 'LONG' if pos_dir == 1 else 'SHORT',
                                'entry_time': entry_t,
                                'exit_time': exit_t,
                                'entry_p': entry_p,
                                'exit_p': exit_p,
                                'exit_reason': exit_reason,
                                'pnl': pnl
                            })
                            break # Only 1 trade per symbol per opening window
                            
        return pd.DataFrame(all_trades), screened_history

print("=" * 105)
print("  【XNLH 自适应高波动叙事轮动 + 5M 开盘插针顺势系统全景回测】")
print("=" * 105)

screener = DynamicHotPoolScreener(top_n=2)
engine = Adaptive5MSweepEngine(screener)
df_trades, hist = engine.run_backtest(df_all)

if len(df_trades) > 0:
    wr = (df_trades['pnl'] > 0).mean() * 100
    gp = df_trades[df_trades['pnl'] > 0]['pnl'].sum()
    gl = abs(df_trades[df_trades['pnl'] < 0]['pnl'].sum()) + 1e-8
    pf = gp / gl
    avg_win = df_trades[df_trades['pnl'] > 0]['pnl'].mean() * 100
    avg_loss = df_trades[df_trades['pnl'] < 0]['pnl'].mean() * 100
    win_loss_r = avg_win / abs(avg_loss)
    
    cum = (1.0 + df_trades['pnl']).cumprod()
    tot_ret = (cum.iloc[-1] - 1.0) * 100
    mdd = ((cum - cum.cummax()) / cum.cummax()).min() * 100
    
    pl_cnt = sum(df_trades['exit_reason'] == 'PROFIT_LOCK')
    be_cnt = sum(df_trades['exit_reason'] == 'BREAKEVEN')
    sl_cnt = sum(df_trades['exit_reason'] == 'STOP_LOSS')
    
    print(f"\n全组合自适应回测总览 (动态轮动 Top 2 高波动标的 | 总交易: {len(df_trades)} 笔):")
    print("-" * 85)
    print(f"  • 胜率 (Win Rate)             : {wr:.1f}%")
    print(f"  • 盈亏比 (Profit Factor)      : {pf:.2f}")
    print(f"  • 单笔盈亏比 (Gain/Loss Ratio): {win_loss_r:.2f} (平均盈利 +{avg_win:.2f}% / 止损 {avg_loss:.2f}%)")
    print(f"  • 累计复利净收益              : {tot_ret:+.2f}%")
    print(f"  • 出场分布                    : 动态锁盈 {pl_cnt} 笔 | 保本出局 {be_cnt} 笔 | 严格止损 {sl_cnt} 笔")
    print(f"  • 策略最大回撤 (Max Drawdown) : {mdd:.2f}%")
    print("-" * 85)
    
    print("\n各标的在被动态选中期间的独立实测表现 (Performance by Symbol):")
    print("-" * 85)
    for sym, g in df_trades.groupby('symbol'):
        sym_wr = (g['pnl'] > 0).mean() * 100
        sym_gp = g[g['pnl'] > 0]['pnl'].sum()
        sym_gl = abs(g[g['pnl'] < 0]['pnl'].sum()) + 1e-8
        sym_pf = sym_gp / sym_gl
        sym_cum = (1.0 + g['pnl']).cumprod().iloc[-1] - 1.0
        print(f"  • 【{sym:6s}】: 交易 {len(g):2d} 笔 | 胜率 {sym_wr:5.1f}% | 盈亏比 {sym_pf:4.2f} | 累计净收益 {sym_cum*100:+6.2f}%")

print("=" * 105)
