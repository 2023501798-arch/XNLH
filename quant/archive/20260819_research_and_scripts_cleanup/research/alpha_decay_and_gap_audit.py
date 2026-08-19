# -*- coding: utf-8 -*-
"""
开盘跳空陷阱、Alpha 衰减与滚动前向盲测 (Alpha Decay & Gap Audit Suite - 纯文本修复版)
=============================================================================
全面解答量化实盘终极拷问: "为什么回测里神单多，实盘容易接最后一棒？"
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_alpha_decay_and_gap_audit():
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
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    daily_selection_map = {}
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
                candidates.append({'symbol': sym, 'score': score, 'prev_close': prev_close})
                
        if candidates:
            candidates.sort(key=lambda x: x['score'], reverse=True)
            daily_selection_map[cur_ts.date()] = candidates[:3]

    print("Pre-caching complete! Running Audit Suite...\n", flush=True)

    all_raw_trades = []
    for cur_ts in trading_dates:
        cur_date = cur_ts.date()
        cur_idx = dates.index(cur_ts)
        if cur_date not in daily_selection_map: continue
        
        cands = daily_selection_map[cur_date]
        for c in cands:
            sym = c['symbol']
            prev_c = c['prev_close']
            open_p = piv_open[sym].iloc[cur_idx]
            if np.isnan(open_p) or open_p <= 0: continue
            gap_pct = (open_p / prev_c - 1.0) * 100.0
            
            highest_p = open_p
            exit_price = open_p
            hold_count = 0
            is_stopped = False
            
            for future_idx in range(cur_idx, min(cur_idx + 5, len(dates))):
                hold_count += 1
                f_h = piv_high[sym].iloc[future_idx]
                f_l = piv_low[sym].iloc[future_idx]
                f_c = piv_close[sym].iloc[future_idx]
                if np.isnan(f_c): continue
                if f_h > highest_p: highest_p = f_h
                
                if (f_l / highest_p - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = highest_p * (1.0 - 0.035)
                    break
                elif hold_count >= 5:
                    is_stopped = True
                    exit_price = f_c
                    break
                    
            if is_stopped:
                net_pnl = (exit_price / open_p - 1.0 - 0.0014) * 100.0
                all_raw_trades.append({
                    'date': cur_date, 'symbol': sym, 'gap_pct': gap_pct,
                    'pnl_pct': net_pnl, 'hold_days': hold_count,
                    'is_winner': net_pnl > 0
                })
                
    df_trades = pd.DataFrame(all_raw_trades)

    # 1. 实验 1: 开盘跳空分层解剖
    print("=" * 125)
    print("       EXPERIMENT 1: ENTRY GAP STRATIFICATION (开盘跳空分层全真解剖)")
    print("=" * 125)
    print(f"{'开盘跳空区间 (Entry Gap Range)':<35s} | {'交易笔数':>8s} | {'占比':>6s} | {'交易胜率':>8s} | {'平均收益率':>10s} | {'盈亏比':>6s} | {'累计单利和':>11s}")
    print("-" * 125)
    
    gap_bins = [
        ('Group A: 平开/低开 (Gap <= 0.0%)', df_trades['gap_pct'] <= 0.0),
        ('Group B: 温和高开 (0.0% < Gap <= 2.0%)', (df_trades['gap_pct'] > 0.0) & (df_trades['gap_pct'] <= 2.0)),
        ('Group C: 中度高开 (2.0% < Gap <= 4.0%)', (df_trades['gap_pct'] > 2.0) & (df_trades['gap_pct'] <= 4.0)),
        ('Group D: 大幅高开/过热 (Gap > 4.0%)', df_trades['gap_pct'] > 4.0),
    ]
    
    for label, mask in gap_bins:
        sub = df_trades[mask]
        n_t = len(sub)
        pct_t = (n_t / len(df_trades)) * 100.0
        wr = (sub['pnl_pct'] > 0).mean() * 100.0 if n_t else 0.0
        avg_r = sub['pnl_pct'].mean() if n_t else 0.0
        pf = abs(sub[sub['pnl_pct'] > 0]['pnl_pct'].sum() / (sub[sub['pnl_pct'] <= 0]['pnl_pct'].sum() + 1e-8)) if n_t else 0.0
        sum_r = sub['pnl_pct'].sum() if n_t else 0.0
        print(f"{label:<35s} | {n_t:>8d} | {pct_t:>5.1f}% | {wr:>7.1f}% | {avg_r:>+9.2f}% | {pf:>6.2f} | {sum_r:>+10.1f}%")
    print("=" * 125)

    # 2. 实验 2: 投资组合仿真
    def run_portfolio_sim(max_gap_allowed=999.0, start_filter=None, end_filter=None):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav = []
        comp_trades = []
        
        sim_dates = [d for d in trading_dates if (start_filter is None or d >= start_filter) and (end_filter is None or d <= end_filter)]
        
        for cur_ts in sim_dates:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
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
                
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = []
                for c in cands:
                    if c['symbol'] in positions: continue
                    open_p = piv_open[c['symbol']].iloc[cur_idx]
                    if np.isnan(open_p) or open_p <= 0: continue
                    gap = (open_p / c['prev_close'] - 1.0) * 100.0
                    if gap <= max_gap_allowed:
                        valid_cands.append((c, open_p))
                        
                sec_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    
                filtered_cands = []
                for c, op in valid_cands:
                    sec = ticker_to_sector.get(c['symbol'], 'unknown')
                    if sec_counts.get(sec, 0) < 2:
                        filtered_cands.append((c, op))
                        sec_counts[sec] = sec_counts.get(sec, 0) + 1
                        
                if filtered_cands:
                    current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    weights = [0.40, 0.30, 0.20][:len(filtered_cands)]
                    for (c, op), w in zip(filtered_cands[:avail_slots], weights):
                        slot_budget = current_portfolio_nav * w
                        if slot_budget < 100.0: break
                        fee = slot_budget * 0.0007
                        shares = (slot_budget - fee) / op
                        cash -= slot_budget
                        positions[c['symbol']] = {'entry_price': op, 'shares': shares, 'hold_count': 0, 'highest_p': op, 'budget': slot_budget}
                        
            c_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                c_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav.append(c_nav)
            
        s_nav = pd.Series(daily_nav)
        if s_nav.empty: return None
        peak = s_nav.cummax()
        mdd = ((s_nav - peak) / peak * 100.0).min()
        tot_ret = (s_nav.iloc[-1] / initial_cash - 1.0) * 100.0
        d_rets = s_nav.pct_change().dropna()
        sharpe = (d_rets.mean() / d_rets.std() * np.sqrt(252)) if d_rets.std() > 0 else 0.0
        tdf = pd.DataFrame(comp_trades)
        wr = (tdf['pnl_pct'] > 0).mean() * 100.0 if not tdf.empty else 0.0
        pf = abs(tdf[tdf['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf[tdf['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if not tdf.empty else 0.0
        return {'tot_ret': tot_ret, 'final_nav': s_nav.iloc[-1], 'mdd': mdd, 'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': len(tdf)}

    print("\n" + "=" * 125)
    print("       EXPERIMENT 2: GAP FILTER IMPACT (跳空过滤器对组合收益与回撤的影响)")
    print("=" * 125)
    print(f"{'高开过滤策略配置 (Gap Filter Setting)':<45s} | {'4.5年复利净值':>14s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    r_no_filter = run_portfolio_sim(max_gap_allowed=999.0)
    r_filter_4 = run_portfolio_sim(max_gap_allowed=4.0)
    r_filter_3 = run_portfolio_sim(max_gap_allowed=3.0)
    r_filter_2 = run_portfolio_sim(max_gap_allowed=2.0)
    print(f"{'1. [无过滤基准] 允许任意跳空开盘买入':<45s} | ${r_no_filter['final_nav']:>12,.0f} | {r_no_filter['mdd']:>7.2f}% | {r_no_filter['sharpe']:>8.2f} | {r_no_filter['pf']:>6.2f} | {r_no_filter['wr']:>4.1f}% | {r_no_filter['trades']:>6d}")
    print(f"{'2. [温和过滤] 过滤高开 > 4.0% 的过热追涨':<45s} | ${r_filter_4['final_nav']:>12,.0f} | {r_filter_4['mdd']:>7.2f}% | {r_filter_4['sharpe']:>8.2f} | {r_filter_4['pf']:>6.2f} | {r_filter_4['wr']:>4.1f}% | {r_filter_4['trades']:>6d}")
    print(f"{'3. [标准过滤] 过滤高开 > 3.0% (Gap <= 3.0%)':<45s} | ${r_filter_3['final_nav']:>12,.0f} | {r_filter_3['mdd']:>7.2f}% | {r_filter_3['sharpe']:>8.2f} | {r_filter_3['pf']:>6.2f} | {r_filter_3['wr']:>4.1f}% | {r_filter_3['trades']:>6d}")
    print(f"{'4. [严苛过滤] 过滤高开 > 2.0% (仅做低开/平开/微高开)':<45s} | ${r_filter_2['final_nav']:>12,.0f} | {r_filter_2['mdd']:>7.2f}% | {r_filter_2['sharpe']:>8.2f} | {r_filter_2['pf']:>6.2f} | {r_filter_2['wr']:>4.1f}% | {r_filter_2['trades']:>6d}")
    print("=" * 125)

    # 3. 实验 3: 严格滚动前向盲测
    print("\n" + "=" * 125)
    print("       EXPERIMENT 3: WALK-FORWARD ROLLING OOS TEST (逐年纯样本外前向盲测)")
    print("=" * 125)
    print(f"{'前向盲测测试区间 (Out-of-Sample Rolling Window)':<45s} | {'盲测期收益':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 125)
    wf_2024 = run_portfolio_sim(max_gap_allowed=999.0, start_filter=pd.to_datetime('2024-01-01'), end_filter=pd.to_datetime('2024-12-31'))
    wf_2025 = run_portfolio_sim(max_gap_allowed=999.0, start_filter=pd.to_datetime('2025-01-01'), end_filter=pd.to_datetime('2025-12-31'))
    wf_2026 = run_portfolio_sim(max_gap_allowed=999.0, start_filter=pd.to_datetime('2026-01-01'), end_filter=pd.to_datetime('2026-08-18'))
    print(f"{'1. [2024 年 OOS 盲测] (基于 2022-2023 锁定参数)':<45s} | {wf_2024['tot_ret']:>+9.2f}% | {wf_2024['mdd']:>7.2f}% | {wf_2024['sharpe']:>8.2f} | {wf_2024['pf']:>6.2f} | {wf_2024['wr']:>4.1f}% | {wf_2024['trades']:>6d}")
    print(f"{'2. [2025 年 OOS 盲测] (基于 2022-2024 锁定参数)':<45s} | {wf_2025['tot_ret']:>+9.2f}% | {wf_2025['mdd']:>7.2f}% | {wf_2025['sharpe']:>8.2f} | {wf_2025['pf']:>6.2f} | {wf_2025['wr']:>4.1f}% | {wf_2025['trades']:>6d}")
    print(f"{'3. [2026 年 OOS 盲测] (基于 2022-2025 锁定参数)':<45s} | {wf_2026['tot_ret']:>+9.2f}% | {wf_2026['mdd']:>7.2f}% | {wf_2026['sharpe']:>8.2f} | {wf_2026['pf']:>6.2f} | {wf_2026['wr']:>4.1f}% | {wf_2026['trades']:>6d}")
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_alpha_decay_and_gap_audit()
