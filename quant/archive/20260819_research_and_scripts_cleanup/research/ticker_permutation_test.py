# -*- coding: utf-8 -*-
"""
行业内代码随机置换测试 (Ticker Permutation Monte Carlo Test)
============================================================
保持大盘择时 (QQQ EMA20) 和行业轮动 (Sector Radar) 不变，
但在优胜行业内部，随机挑选股票 (Random Stock Selection)，与我们的能量打分选股 (Energy Score) 进行 30 次蒙特卡洛对决！
-> 彻底剥离行业 Beta，验证选股打分模型贡献了多少纯 Alpha！
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_ticker_permutation_test():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    piv_open = df_1d.pivot(index='date', columns='ticker', values='open').dropna(how='all')
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    dates = sorted(piv_close.index)
    start_ytd = pd.to_datetime('2026-01-01')
    trading_dates_ytd = [d for d in dates if d >= start_ytd and d.weekday() < 5]
    
    # 行业雷达每日优胜板块
    daily_sector_winning_tickers = {}
    for cur_ts in trading_dates_ytd:
        sub_c = piv_close[piv_close.index < cur_ts]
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
        filtered_win = [s for s in winning_tickers if s not in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']]
        daily_sector_winning_tickers[cur_ts.date()] = filtered_win

    def run_sim(is_random=False, seed=42):
        if is_random: np.random.seed(seed)
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav = []
        comp_trades = []
        
        for cur_ts in trading_dates_ytd:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # 平仓
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                c_h = piv_high[sym].iloc[cur_idx]
                c_l = piv_low[sym].iloc[cur_idx]
                c_c = piv_close[sym].iloc[cur_idx]
                if np.isnan(c_c): continue
                if c_h > pos['highest_p']: pos['highest_p'] = c_h
                
                is_stopped = False
                exit_price = c_c
                if (c_l / pos['highest_p'] - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - 0.035)
                elif pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = c_c
                    
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    cash += (pos_val * (1.0 - 0.0007))
                    pnl = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    comp_trades.append({'symbol': sym, 'pnl_pct': pnl, 'pnl_usd': (pos_val * (1.0 - 0.0007)) - pos['budget']})
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 开仓
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_sector_winning_tickers:
                pool = [s for s in daily_sector_winning_tickers[cur_date] if s not in positions]
                if pool:
                    if is_random:
                        # 随机盲选 3 只
                        chosen = list(np.random.permutation(pool))[:3]
                    else:
                        # 能量打分选 Top 3
                        sub_c = piv_close[piv_close.index < cur_ts]
                        sub_h = piv_high[piv_high.index < cur_ts]
                        sub_l = piv_low[piv_low.index < cur_ts]
                        sub_v = piv_vol[piv_vol.index < cur_ts]
                        cands = []
                        for sym in pool:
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
                                cands.append({'symbol': sym, 'score': score})
                        cands.sort(key=lambda x: x['score'], reverse=True)
                        chosen = [c['symbol'] for c in cands[:3]]
                        
                    if chosen:
                        current_nav_est = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                        weights = [0.40, 0.30, 0.20][:len(chosen)]
                        for sym, w in zip(chosen[:avail_slots], weights):
                            open_p = piv_open[sym].iloc[cur_idx]
                            if np.isnan(open_p) or open_p <= 0: continue
                            slot_budget = current_nav_est * w
                            fee = slot_budget * 0.0007
                            shares = (slot_budget - fee) / open_p
                            cash -= slot_budget
                            positions[sym] = {'entry_price': open_p, 'shares': shares, 'hold_count': 0, 'highest_p': open_p, 'budget': slot_budget}
                            
            c_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                c_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav.append(c_nav)
            
        s_nav = pd.Series(daily_nav)
        peak = s_nav.cummax()
        mdd = ((s_nav - peak) / peak * 100.0).min()
        tot_ret = (s_nav.iloc[-1] / initial_cash - 1.0) * 100.0
        d_rets = s_nav.pct_change().dropna()
        sharpe = (d_rets.mean() / d_rets.std() * np.sqrt(252)) if d_rets.std() > 0 else 0.0
        tdf = pd.DataFrame(comp_trades)
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if not tdf.empty else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if not tdf.empty else 0.0
        return {'tot_ret': tot_ret, 'mdd': mdd, 'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': len(tdf)}

    # 1. 我们的能量打分模型
    r_model = run_sim(is_random=False)
    
    # 2. 行业内随机代码 20 次蒙特卡洛测试
    random_results = []
    for s in range(20):
        r_rnd = run_sim(is_random=True, seed=100 + s)
        random_results.append(r_rnd)
        
    df_rnd = pd.DataFrame(random_results)
    
    print("=" * 125)
    print("       EXPERIMENT 4: TICKER PERMUTATION MONTE CARLO TEST (行业内选股置换测试, YTD 2026)")
    print("=" * 125)
    print(f"{'测试模式 (Selection Method)':<45s} | {'YTD 收益率':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    print(f"{'1. [生产模型] 能量打分精准选股 (Energy Score)':<45s} | {r_model['tot_ret']:>+9.2f}% | {r_model['mdd']:>7.2f}% | {r_model['sharpe']:>8.2f} | {r_model['pf']:>6.2f} | {r_model['wr']:>4.1f}% | {r_model['trades']:>6d}")
    print(f"{'2. [随机置换] 行业内随机买入 20 次平均值 (Sector Beta)':<45s} | {df_rnd['tot_ret'].mean():>+9.2f}% | {df_rnd['mdd'].mean():>7.2f}% | {df_rnd['sharpe'].mean():>8.2f} | {df_rnd['pf'].mean():>6.2f} | {df_rnd['wr'].mean():>4.1f}% | {int(df_rnd['trades'].mean()):>6d}")
    print(f"{'3. [随机置换] 最差单次表现 (Worst Seed)':<45s} | {df_rnd['tot_ret'].min():>+9.2f}% | {df_rnd['mdd'].min():>7.2f}% | {df_rnd['sharpe'].min():>8.2f} | {df_rnd['pf'].min():>6.2f} | {df_rnd['wr'].min():>4.1f}% | {int(df_rnd['trades'].mean()):>6d}")
    print(f"{'4. [随机置换] 最佳单次表现 (Best Seed)':<45s} | {df_rnd['tot_ret'].max():>+9.2f}% | {df_rnd['mdd'].max():>7.2f}% | {df_rnd['sharpe'].max():>8.2f} | {df_rnd['pf'].max():>6.2f} | {df_rnd['wr'].max():>4.1f}% | {int(df_rnd['trades'].mean()):>6d}")
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_ticker_permutation_test()
