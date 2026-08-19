# -*- coding: utf-8 -*-
"""
选股与退出机制大决战: 机械轮动 vs 纯趋势退出 vs 混合主升浪奔跑
===================================================================
核心命题:
Selection 负责【找鱼 (买什么)】，Trend 负责【养鱼 (让利润奔跑)】！
测试三大退出模型在 100 标的 4.5 年跨周期真实组合状态机下的表现:

- Model A (固定 5 日机械轮动基准, Fixed 5D): 
  * 入场后持有满 5 天无脑换仓平仓 (易截断赢家)

- Model B (纯趋势跟随退出, Pure Trend Following): 
  * 入场后不设固定天数上限，只要满足 3 大条件就一直持有:
    1. 价格 > EMA20
    2. 行业仍在领跑板块 (Sector Rank <= 2)
    3. 未跌破 4.0% 跟踪止损
  * 趋势破位才平仓离场

- Model C (混合模式: 5日培育期 + 趋势主升浪奔跑, Hybrid Trend Riding):
  * 前 5 天: 给予充分的 Alpha 点火观察窗口
  * 5 天后: 如果标的依然处于主升浪 (Price > EMA20 且 浮盈为正)，继续持有让利润狂奔！
  * 一旦跌破 EMA20 或 浮盈回撤触碰止损才平仓

评价维度:
- 收益与最大回撤
- 换手率与交易频次 (是否大幅减少无效磨损)
- 最大单笔盈利 (是否真正吃到了 50%~100% 的翻倍大主升浪)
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

def run_holding_exit_mode_showdown():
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
    
    # 预计算每个股票的 EMA20 矩阵
    piv_ema20 = piv_close.ewm(span=20).mean()
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    print(f"Total Evaluated Trading Days: {len(trading_dates)} days ({trading_dates[0].strftime('%Y-%m-%d')} to {trading_dates[-1].strftime('%Y-%m-%d')})\n", flush=True)

    # 预计算每日零前视选股候选人与行业排名
    print("Pre-caching Daily Selection Candidates & Sector Rankings...", flush=True)
    daily_candidates = {}  # cur_ts -> List[sym]
    daily_top_sectors = {} # cur_ts -> Set[sec_id]
    
    for cur_ts in trading_dates:
        sub_c = piv_close[piv_close.index < cur_ts]
        sub_h = piv_high[piv_high.index < cur_ts]
        sub_l = piv_low[piv_low.index < cur_ts]
        sub_v = piv_vol[piv_vol.index < cur_ts]
        if len(sub_c) < 20:
            continue
            
        qqq = sub_c['QQQ']
        if qqq.iloc[-1] < qqq.ewm(span=20).mean().iloc[-1]:
            continue
            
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
        top_2_sec = set([s['sec_id'] for s in sector_scores[:2]])
        daily_top_sectors[cur_ts] = top_2_sec
        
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
            daily_candidates[cur_ts] = [x[0] for x in candidates]

    print("Selection pre-caching complete! Simulating 3 Exit Models...\n", flush=True)

    # ----------------------------------------------------------------------------------
    # 统一组合模拟引擎 (支持三种不同的退出模式)
    # ----------------------------------------------------------------------------------
    def simulate_exit_mode(mode='MODEL_A_FIXED_5D', max_slots=5, sector_cap=2):
        initial_cash = 100000.0
        cash = initial_cash
        positions = {}
        daily_portfolio_equity = []
        completed_trades = []
        total_turnover_volume = 0.0
        total_fees_paid = 0.0
        
        for cur_ts in trading_dates:
            cur_idx = dates.index(cur_ts)
            top_sectors_today = daily_top_sectors.get(cur_ts, set())
            
            # 1. 检查已有持仓的每日状态与退出条件
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                cur_high = piv_high[sym].iloc[cur_idx]
                cur_low = piv_low[sym].iloc[cur_idx]
                cur_close = piv_close[sym].iloc[cur_idx]
                cur_ema20 = piv_ema20[sym].iloc[cur_idx]
                
                if np.isnan(cur_close):
                    continue
                    
                if cur_high > pos['highest_p']:
                    pos['highest_p'] = cur_high
                    
                is_stopped = False
                exit_price = cur_close
                reason = 'HOLD_TIMEOUT'
                
                # A: 基础硬止损 (跌破最高点 4.0% 跟踪止损)
                if (cur_low / pos['highest_p'] - 1.0) <= -0.040:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - 0.040)
                    reason = 'TRAILING_STOP'
                else:
                    # 根据模式判定不同退出逻辑
                    if mode == 'MODEL_A_FIXED_5D':
                        # 模式 A: 满 5 天无脑平仓
                        if pos['hold_count'] >= 5:
                            is_stopped = True
                            exit_price = cur_close
                            reason = 'FIXED_5D_EXPIRE'
                            
                    elif mode == 'MODEL_B_PURE_TREND':
                        # 模式 B: 纯趋势退出 (跌破 EMA20 或 行业掉出前2)
                        sec = ticker_to_sector.get(sym, 'unknown')
                        if cur_close < cur_ema20:
                            is_stopped = True
                            exit_price = cur_close
                            reason = 'BREAK_EMA20'
                        elif pos['hold_count'] >= 3 and sec not in top_sectors_today:
                            is_stopped = True
                            exit_price = cur_close
                            reason = 'SECTOR_FALLOUT'
                            
                    elif mode == 'MODEL_C_HYBRID_RIDING':
                        # 模式 C: 混合模式 (前5天保护期; 5天后若 Price > EMA20 且盈利，继续持有让利润狂奔！)
                        if pos['hold_count'] >= 5:
                            profit_pct = (cur_close / pos['entry_price'] - 1.0) * 100.0
                            # 如果依然在 EMA20 之上且处于浮盈状态 -> 继续骑牛主升浪！
                            if cur_close > cur_ema20 and profit_pct > 0.0:
                                pass # 豁免平仓，继续持有！
                            else:
                                is_stopped = True
                                exit_price = cur_close
                                reason = 'TREND_WEAKEN_AFTER_5D'
                                
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * (0.0005 + 0.0002)
                    net_val = pos_val - fee_cost
                    cash += net_val
                    total_turnover_volume += pos_val
                    total_fees_paid += fee_cost
                    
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
                    
            for s in closed_syms:
                del positions[s]
                
            # 2. 开仓新机会 (如果还有空余 Slot)
            available_slots = max_slots - len(positions)
            if available_slots > 0 and cur_ts in daily_candidates:
                sector_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sector_counts[sec] = sector_counts.get(sec, 0) + 1
                    
                cands = daily_candidates[cur_ts]
                for sym in cands:
                    if available_slots <= 0:
                        break
                    if sym in positions:
                        continue # 已持有，不重复下单
                        
                    sec = ticker_to_sector.get(sym, 'unknown')
                    if sector_counts.get(sec, 0) >= sector_cap:
                        continue # 行业上限已满
                        
                    open_p = piv_open[sym].iloc[cur_idx]
                    if np.isnan(open_p) or open_p <= 0:
                        continue
                        
                    current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    slot_target_budget = min(cash * 0.95, current_portfolio_nav / max_slots)
                    
                    if slot_target_budget < 1000.0:
                        break
                        
                    fee_cost = slot_target_budget * (0.0005 + 0.0002)
                    buy_val = slot_target_budget - fee_cost
                    shares = buy_val / open_p
                    cash -= slot_target_budget
                    total_turnover_volume += buy_val
                    total_fees_paid += fee_cost
                    
                    positions[sym] = {
                        'entry_price': open_p,
                        'entry_date': cur_ts,
                        'hold_count': 0,
                        'shares': shares,
                        'highest_p': open_p
                    }
                    sector_counts[sec] = sector_counts.get(sec, 0) + 1
                    available_slots -= 1
                    
            # 3. 记录当天收盘 NAV
            current_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                if not np.isnan(c_p) and c_p > 0:
                    current_nav += pos['shares'] * c_p
                else:
                    current_nav += pos['shares'] * pos['entry_price']
            daily_portfolio_equity.append({'date': cur_ts, 'nav': current_nav})
            
        df_eq = pd.DataFrame(daily_portfolio_equity)
        df_eq['return_pct'] = (df_eq['nav'] / initial_cash - 1.0) * 100.0
        df_eq['peak'] = df_eq['nav'].cummax()
        df_eq['drawdown'] = (df_eq['nav'] - df_eq['peak']) / df_eq['peak'] * 100.0
        tdf = pd.DataFrame(completed_trades)
        return df_eq, tdf, total_turnover_volume, total_fees_paid

    models = [
        ('Model A: Fixed 5D Rotation (固定5天机械轮动基准)', 'MODEL_A_FIXED_5D'),
        ('Model B: Pure Trend Following (纯趋势跌破EMA20退出)', 'MODEL_B_PURE_TREND'),
        ('Model C: Hybrid Mode (5天培育 + 主升浪奔跑)', 'MODEL_C_HYBRID_RIDING'),
    ]

    print("=" * 130)
    print("           HOLDING & EXIT ARCHITECTURE SHOWDOWN (4.5 YEARS, 100 ASSETS, 5-SLOT DISCIPLINE)")
    print("=" * 130)
    
    for m_label, m_mode in models:
        df_eq, tdf, tot_vol, tot_fees = simulate_exit_mode(mode=m_mode, max_slots=5, sector_cap=2)
        tot_ret = df_eq['return_pct'].iloc[-1]
        mdd = df_eq['drawdown'].min()
        ann_ret = tot_ret * (252 / len(trading_dates))
        calmar = abs(ann_ret / mdd) if mdd != 0 else 0.0
        daily_rets = df_eq['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        
        t_count = len(tdf)
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
        avg_hold = tdf['hold_days'].mean() if t_count else 0.0
        max_win = tdf['pnl_pct'].max() if t_count else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_pct'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8))
        ann_turnover = tot_vol / 100000.0 / (len(trading_dates) / 252)
        
        print(f"[{m_label}]")
        print(f"  * Total Return : {tot_ret:>+10.2f}% | Annualized: {ann_ret:>+8.2f}% | Max DD: {mdd:>6.2f}%")
        print(f"  * Calmar Ratio : {calmar:>10.2f} | Sharpe Ratio: {sharpe:>6.2f} | Profit Factor: {pf:.2f}")
        print(f"  * Trade Counts : {t_count:>6d} trades | Win Rate: {wr:>5.1f}% | Avg Hold: {avg_hold:.1f} days")
        print(f"  * Max Trade Win: {max_win:>+9.2f}% (是否抓住超级大主升浪?)")
        print(f"  * Ann Turnover : ~{ann_turnover:>7.1f}x NAV/year | Total Fees: ${tot_fees:,.2f} USD\n")

    print("=" * 130, flush=True)

if __name__ == '__main__':
    run_holding_exit_mode_showdown()
