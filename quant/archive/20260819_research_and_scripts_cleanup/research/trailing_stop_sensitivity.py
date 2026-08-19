# -*- coding: utf-8 -*-
"""
移动止损参数敏感度实测 (Trailing Stop Sensitivity Analysis: 1.5% to 5.0%)
=======================================================================
对比在 5D 日线波段系统下, 移动止损分别设为 1.5%、2.0%、2.5%、3.0%、3.5%、4.0%、5.0% 的真实表现
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_trailing_stop_sensitivity():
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
    
    ticker_to_sector = {}
    for sec_id, s_data in tax.items():
        for t in s_data['tickers']:
            ticker_to_sector[t] = sec_id
            
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:]
    
    # 预计算每日候选人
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

    def test_tsl(trailing_sl):
        initial_cash = 100000.0
        cash = initial_cash
        positions = {}
        daily_nav = []
        trades = []
        
        for cur_ts in trading_dates:
            cur_idx = dates.index(cur_ts)
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                cur_high = piv_high[sym].iloc[cur_idx]
                cur_low = piv_low[sym].iloc[cur_idx]
                cur_close = piv_close[sym].iloc[cur_idx]
                if np.isnan(cur_close): continue
                if cur_high > pos['highest_p']: pos['highest_p'] = cur_high
                
                is_stopped = False
                exit_price = cur_close
                if (cur_low / pos['highest_p'] - 1.0) <= -trailing_sl:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - trailing_sl)
                elif pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = cur_close
                    
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * (0.0005 + 0.0002)
                    cash += (pos_val - fee_cost)
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    trades.append(trade_pnl_pct)
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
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
                    if sec_counts.get(sec, 0) >= 2: continue
                    open_p = piv_open[sym].iloc[cur_idx]
                    if np.isnan(open_p) or open_p <= 0: continue
                    
                    cur_tot = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    slot_budget = min(cash * 0.95, cur_tot / 5.0)
                    if slot_budget < 1000.0: break
                    fee_cost = slot_budget * (0.0005 + 0.0002)
                    buy_val = slot_budget - fee_cost
                    shares = buy_val / open_p
                    cash -= slot_budget
                    positions[sym] = {'entry_price': open_p, 'hold_count': 0, 'shares': shares, 'highest_p': open_p}
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    avail_slots -= 1
                    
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
        
        tdf = pd.Series(trades)
        wr = (tdf > 0).mean() * 100.0 if len(tdf) else 0.0
        pf = abs(tdf[tdf > 0].sum() / (tdf[tdf <= 0].sum() + 1e-8)) if len(tdf) else 0.0
        return tot_ret, mdd, sharpe, pf, wr, len(tdf), s_nav.iloc[-1]

    tsl_levels = [0.015, 0.020, 0.025, 0.030, 0.035, 0.040, 0.050]
    
    print("=" * 115)
    print("       TRAILING STOP SENSITIVITY TEST (4.5 YEARS, 100 UNIVERSE, 5D SWING)")
    print("=" * 115)
    print(f"{'移动止损阈值 (Trailing Stop)':<30s} | {'4.5年复利净值':>14s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s} | {'交易笔数':>6s}")
    print("-" * 115)
    for tsl in tsl_levels:
        tot_ret, mdd, sharpe, pf, wr, t_count, f_nav = test_tsl(tsl)
        print(f"Trailing Stop {tsl*100:>4.1f}%          | ${f_nav:>12,.0f} | {mdd:>7.2f}% | {sharpe:>8.2f} | {pf:>6.2f} | {wr:>4.1f}% | {t_count:>6d}")
    print("=" * 115, flush=True)

if __name__ == '__main__':
    run_trailing_stop_sensitivity()
