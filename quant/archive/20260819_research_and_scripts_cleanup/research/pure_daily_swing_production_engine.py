# -*- coding: utf-8 -*-
"""
纯日线中周期波段生产级引擎 (Pure Daily Swing Production Engine)
===================================================================
彻底确立系统范式:
1. 抛弃日内短线限制: 不搞 3 小时日内抢跑，顺应 5~10 天资金推动主升浪！
2. 小时线职责: 仅用于 T 日开盘 (13:30 UTC) 精准撮合成交与日内极值跟踪。
3. 日线职责: 承担全部核心生命周期 —— 每日选股打分、日线 EMA20 趋势跟踪、5~10 日波段收割。

三大标准日线波段模型同台竞技 (4.5 年 100 标的宏观宇宙, 5 槽位投资组合):
- Model 1 (5日固定波段黄金基准, 5D Fixed Swing): 
  * 入场后持有 5 个完整交易日，T+5 日收盘/开盘止盈平仓，附带 3.5% 跟踪止损

- Model 2 (趋势主升浪奔跑模型, Trend Trailing Swing): 
  * 入场后只要日线收盘价站稳 EMA20 且未破 5.0% 结构底线，无限期持有吃满整段牛市，破位平仓

- Model 3 (混合波段模型, 5D Minimum + Trend Run): 
  * 至少持有 5 天；5 天后若依然处于主升浪 (Close > EMA20 且浮盈 > 0) 继续持有，一旦弱化平仓

对照基准:
- QQQ 纳指 100 (Buy & Hold 4.5 年)
- SPY 标普 500 (Buy & Hold 4.5 年)
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_pure_daily_swing_engine():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D Database from local SQLite...", flush=True)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    piv_open = df_1d.pivot(index='date', columns='ticker', values='open').dropna(how='all')
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    piv_ema20 = piv_close.ewm(span=20).mean()
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    print(f"Total Evaluated Trading Days: {len(trading_dates)} days ({trading_dates[0].strftime('%Y-%m-%d')} to {trading_dates[-1].strftime('%Y-%m-%d')})\n", flush=True)

    # 1. 每日零前视选股候选人 (Top 3 龙头)
    print("Pre-caching Daily Selection Candidates (Zero-Lookahead Cutoff at 20:59 BJT)...", flush=True)
    daily_candidates = {}
    
    for cur_ts in trading_dates:
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 20: continue
            
        qqq = sub_c['QQQ']
        if qqq.iloc[-1] < qqq.ewm(span=20).mean().iloc[-1]: continue
            
        qqq_3d = (sub_c['QQQ'].iloc[-1] / sub_c['QQQ'].iloc[-4] - 1.0) * 100.0
        sector_scores = []
        for sec_id, sec_data in tax.items():
            s_tickers = [t for t in sec_data['tickers'] if t in sub_c.columns]
            if not s_tickers: continue
            rets_3d = [(sub_c[t].iloc[-1] / sub_c[t].iloc[-4] - 1.0) * 100.0 for t in s_tickers if not np.isnan(sub_c[t].iloc[-1])]
            if not rets_3d: continue
            med_ret = np.median(rets_3d)
            rel_mom = med_ret - qqq_3d
            breadth = sum(1 for r in rets_3d if r > qqq_3d) / len(rets_3d)
            vol_exp = sub_v[s_tickers].iloc[-1].sum() / (sub_v[s_tickers].iloc[-6:-1].mean().sum() + 1e-8)
            s_score = (np.clip(rel_mom / 4.0, -2.5, 2.5) * 50.0) + ((breadth - 0.5) * 60.0) + (np.clip(vol_exp - 1.0, -1.0, 1.5) * 20.0)
            sector_scores.append({'sec_id': sec_id, 'score': s_score, 'tickers': s_tickers})
            
        sector_scores.sort(key=lambda x: x['score'], reverse=True)
        winning_tickers = set()
        for s in sector_scores[:2]: winning_tickers.update(s['tickers'])
        
        candidates = []
        for sym in winning_tickers:
            if sym in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']: continue
            if sym not in sub_c.columns or len(sub_c[sym].dropna()) < 25: continue
            c_s = sub_c[sym].dropna()
            h_s = sub_h[sym].dropna()
            l_s = sub_l[sym].dropna()
            v_s = sub_v[sym].dropna()
            prev_close = c_s.iloc[-1]
            ema20 = c_s.ewm(span=20).mean().iloc[-1]
            ret_1d = (c_s.iloc[-1] / c_s.iloc[-2] - 1.0) * 100.0
            vol_surge = v_s.iloc[-1] / (v_s.iloc[-6:-1].mean() + 1e-8)
            trend_dist = (prev_close / ema20 - 1.0) * 100.0
            tr = pd.concat([h_s - l_s, (h_s - c_s.shift(1)).abs(), (l_s - c_s.shift(1)).abs()], axis=1).max(axis=1)
            atr_pct = (tr.rolling(20).mean().iloc[-1] / prev_close) * 100.0
            if prev_close > ema20 and ret_1d > 0.0 and (1.5 <= atr_pct <= 9.5):
                score = (ret_1d * 0.40) + (min(vol_surge, 3.0) * 0.30 * 5.0) + (np.clip(trend_dist, -5.0, 10.0) * 0.30)
                candidates.append((sym, score))
                
        if candidates:
            candidates.sort(key=lambda x: x[1], reverse=True)
            daily_candidates[cur_ts] = [x[0] for x in candidates[:3]]

    print("Selection pre-caching complete! Simulating 3 Daily Swing Models...\n", flush=True)

    # ----------------------------------------------------------------------------------
    # 标准物理 5 槽位日线投资组合引擎 (含单利与复利两种口径)
    # ----------------------------------------------------------------------------------
    def simulate_swing_model(mode='MODEL_1_FIXED_5D', trailing_sl=0.035):
        initial_cash = 100000.0
        cash = initial_cash
        positions = {}
        daily_portfolio_equity = []
        completed_trades = []
        
        for cur_ts in trading_dates:
            cur_idx = dates.index(cur_ts)
            
            # 1. 检查已有持仓的日线生命周期与退出
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                cur_high = piv_high[sym].iloc[cur_idx]
                cur_low = piv_low[sym].iloc[cur_idx]
                cur_close = piv_close[sym].iloc[cur_idx]
                cur_ema = piv_ema20[sym].iloc[cur_idx]
                
                if np.isnan(cur_close): continue
                if cur_high > pos['highest_p']: pos['highest_p'] = cur_high
                
                is_stopped = False
                exit_price = cur_close
                reason = 'HOLD_TIMEOUT'
                
                # A: 移动跟踪止损
                if (cur_low / pos['highest_p'] - 1.0) <= -trailing_sl:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - trailing_sl)
                    reason = 'TRAILING_STOP'
                else:
                    if mode == 'MODEL_1_FIXED_5D':
                        # 满 5 天平仓
                        if pos['hold_count'] >= 5:
                            is_stopped = True
                            exit_price = cur_close
                            reason = '5D_EXPIRE'
                    elif mode == 'MODEL_2_TREND_TRAILING':
                        # 跌破日线 EMA20 平仓
                        if cur_close < cur_ema or pos['hold_count'] >= 20:
                            is_stopped = True
                            exit_price = cur_close
                            reason = 'BREAK_EMA20'
                    elif mode == 'MODEL_3_HYBRID_SWING':
                        # 5天观察期，5天后若破位或亏损平仓，若依然站稳 EMA20 且盈利则继续奔跑
                        if pos['hold_count'] >= 5:
                            profit_pct = (cur_close / pos['entry_price'] - 1.0) * 100.0
                            if cur_close > cur_ema and profit_pct > 0.0:
                                pass # 让利润奔跑！
                            else:
                                is_stopped = True
                                exit_price = cur_close
                                reason = 'WEAKEN_AFTER_5D'
                                
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * (0.0005 + 0.0002)
                    net_val = pos_val - fee_cost
                    cash += net_val
                    
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    completed_trades.append({
                        'symbol': sym,
                        'sector': ticker_to_sector.get(sym, 'unknown'),
                        'entry_date': pos['entry_date'],
                        'exit_date': cur_ts,
                        'hold_days': pos['hold_count'],
                        'pnl_pct': trade_pnl_pct,
                        'pnl_usd': net_val - (pos['shares'] * pos['entry_price']),
                        'reason': reason
                    })
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 2. 开仓新机会 (开盘价成交，5 槽位分配)
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_ts in daily_candidates:
                sec_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    
                cands = daily_candidates[cur_ts]
                for sym in cands:
                    if avail_slots <= 0: break
                    if sym in positions: continue
                    sec = ticker_to_sector.get(sym, 'unknown')
                    if sec_counts.get(sec, 0) >= 2: continue # 40% sector cap
                    
                    open_p = piv_open[sym].iloc[cur_idx]
                    if np.isnan(open_p) or open_p <= 0: continue
                    
                    current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    slot_budget = min(cash * 0.95, current_portfolio_nav / 5.0)
                    if slot_budget < 1000.0: break
                    
                    fee_cost = slot_budget * (0.0005 + 0.0002)
                    buy_val = slot_budget - fee_cost
                    shares = buy_val / open_p
                    cash -= slot_budget
                    
                    positions[sym] = {
                        'entry_price': open_p,
                        'entry_date': cur_ts,
                        'hold_count': 0,
                        'shares': shares,
                        'highest_p': open_p
                    }
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    avail_slots -= 1
                    
            # 3. 记录收盘 NAV
            current_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                current_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_portfolio_equity.append({'date': cur_ts, 'nav': current_nav})
            
        df_eq = pd.DataFrame(daily_portfolio_equity)
        df_eq['return_pct'] = (df_eq['nav'] / initial_cash - 1.0) * 100.0
        df_eq['peak'] = df_eq['nav'].cummax()
        df_eq['drawdown'] = (df_eq['nav'] - df_eq['peak']) / df_eq['peak'] * 100.0
        tdf = pd.DataFrame(completed_trades)
        return df_eq, tdf

    models = [
        ('【Model 1: 5日固定波段黄金基准】 (持有满5天止盈, SL 3.5%)', 'MODEL_1_FIXED_5D', 0.035),
        ('【Model 2: 趋势主升浪奔跑模型】 (跌破日线EMA20退出, SL 5.0%)', 'MODEL_2_TREND_TRAILING', 0.050),
        ('【Model 3: 5日保护 + 趋势狂奔混合】 (5天培育+站稳EMA20骑牛)', 'MODEL_3_HYBRID_SWING', 0.040),
    ]

    qqq_c = piv_close['QQQ']
    spy_c = piv_close['SPY']
    qqq_ret = (qqq_c.iloc[-1] / qqq_c.iloc[30] - 1.0) * 100.0
    spy_ret = (spy_c.iloc[-1] / spy_c.iloc[30] - 1.0) * 100.0
    qqq_mdd = ((qqq_c - qqq_c.cummax()) / qqq_c.cummax() * 100.0).min()
    spy_mdd = ((spy_c - spy_c.cummax()) / spy_c.cummax() * 100.0).min()

    print("=" * 135)
    print("           PURE DAILY SWING ENGINE SHOWDOWN (4.5 YEARS, 100 UNIVERSE, 5-SLOT DISCIPLINE)")
    print("=" * 135)
    print(f"{'日线波段方案架构 (Daily Swing Model)':<60s} | {'4.5年复利净值':>13s} | {'累计单利收益':>12s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 135)
    
    for m_label, m_mode, sl_val in models:
        df_eq, tdf = simulate_swing_model(mode=m_mode, trailing_sl=sl_val)
        tot_ret = df_eq['return_pct'].iloc[-1]
        final_nav = df_eq['nav'].iloc[-1]
        mdd = df_eq['drawdown'].min()
        ann_ret = tot_ret * (252 / len(trading_dates))
        daily_rets = df_eq['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        
        t_count = len(tdf)
        sum_pnl = tdf['pnl_pct'].sum() if t_count else 0.0
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if t_count else 0.0
        
        print(f"{m_label:<60s} | ${final_nav:>11,.0f} | {sum_pnl:>+11.1f}% | {mdd:>7.2f}% | {sharpe:>8.2f} | {pf:>6.2f} | {wr:>4.1f}% | {t_count:>6d}", flush=True)

    print("-" * 135)
    print(f"{'【宏观基准 1: QQQ 纳指 100 Buy & Hold 4.5年】':<60s} | ${100000*(1+qqq_ret/100):>11,.0f} | {qqq_ret:>+11.1f}% | {qqq_mdd:>7.2f}% | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print(f"{'【宏观基准 2: SPY 标普 500 Buy & Hold 4.5年】':<60s} | ${100000*(1+spy_ret/100):>11,.0f} | {spy_ret:>+11.1f}% | {spy_mdd:>7.2f}% | {'--':>8s} | {'--':>6s} | {'--':>5s} | {'--':>6s}")
    print("=" * 135, flush=True)

if __name__ == '__main__':
    run_pure_daily_swing_engine()
