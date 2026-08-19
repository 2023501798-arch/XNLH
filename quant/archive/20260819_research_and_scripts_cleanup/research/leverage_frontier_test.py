# -*- coding: utf-8 -*-
"""
杠杆边界与压力测试 (Leverage Frontier & Stress Test: 1.0x to 3.0x)
=============================================================================
全面测试在 5D 日线波段系统下, 引入 1.0x、1.5x、2.0x、2.5x、3.0x 杠杆的真实收益与回撤边界:
- 包含借贷利息成本 (Margin Borrow Rate: 6.0% 年化，每日计息)
- 包含 0.05% Taker 手续费 + 0.02% 滑点
- 分别输出 [近4个月 (2026.04~2026.08)] 与 [4.5年全周期 (2021.12~2026.08)] 双重全真大账本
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

def run_leverage_frontier():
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
    
    # 预计算每日零前视盘前选股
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
                candidates.append({'symbol': sym, 'score': score})
                
        if candidates:
            candidates.sort(key=lambda x: x['score'], reverse=True)
            daily_selection_map[cur_ts.date()] = candidates[:3]

    def test_leverage_run(leverage=1.0, start_date_filter=None):
        initial_cash = 10000.0
        cash = initial_cash
        positions = {}
        daily_nav_records = []
        completed_trades = []
        
        sim_dates = [d for d in trading_dates if start_date_filter is None or d >= start_date_filter]
        
        for cur_ts in sim_dates:
            cur_date = cur_ts.date()
            cur_idx = dates.index(cur_ts)
            
            # 每日扣除融资借贷利息 (6.0% 年化)
            borrowed = max(0.0, sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx])) - cash)
            if borrowed > 0:
                daily_interest = borrowed * (0.06 / 252.0)
                cash -= daily_interest
                
            # 1. 检查已有持仓平仓
            closed_syms = []
            for sym, pos in list(positions.items()):
                pos['hold_count'] += 1
                c_high = piv_high[sym].iloc[cur_idx]
                c_low = piv_low[sym].iloc[cur_idx]
                c_close = piv_close[sym].iloc[cur_idx]
                
                if np.isnan(c_close): continue
                if c_high > pos['highest_p']: pos['highest_p'] = c_high
                
                is_stopped = False
                exit_price = c_close
                if (c_low / pos['highest_p'] - 1.0) <= -0.035:
                    is_stopped = True
                    exit_price = pos['highest_p'] * (1.0 - 0.035)
                elif pos['hold_count'] >= 5:
                    is_stopped = True
                    exit_price = c_close
                    
                if is_stopped:
                    pos_val = pos['shares'] * exit_price
                    fee_cost = pos_val * 0.0007
                    net_val = pos_val - fee_cost
                    cash += net_val
                    trade_pnl_pct = (exit_price / pos['entry_price'] - 1.0 - 0.0014) * 100.0
                    completed_trades.append({'symbol': sym, 'pnl_pct': trade_pnl_pct, 'pnl_usd': net_val - (pos['shares'] * pos['entry_price'])})
                    closed_syms.append(sym)
                    
            for s in closed_syms: del positions[s]
                
            # 2. 开仓与杠杆资金分配
            avail_slots = 5 - len(positions)
            if avail_slots > 0 and cur_date in daily_selection_map:
                cands = daily_selection_map[cur_date]
                valid_cands = [c for c in cands if c['symbol'] not in positions]
                
                sec_counts = {}
                for s in positions:
                    sec = ticker_to_sector.get(s, 'unknown')
                    sec_counts[sec] = sec_counts.get(sec, 0) + 1
                    
                filtered_cands = []
                for c in valid_cands:
                    sec = ticker_to_sector.get(c['symbol'], 'unknown')
                    if sec_counts.get(sec, 0) < 2:
                        filtered_cands.append(c)
                        sec_counts[sec] = sec_counts.get(sec, 0) + 1
                        
                if filtered_cands:
                    current_portfolio_nav = cash + sum(pos['shares'] * piv_close[s].iloc[cur_idx] for s, pos in positions.items() if not np.isnan(piv_close[s].iloc[cur_idx]))
                    # 阶梯杠杆预算
                    weights = [0.40 * leverage, 0.30 * leverage, 0.20 * leverage][:len(filtered_cands)]
                    for c, w in zip(filtered_cands[:avail_slots], weights):
                        slot_budget = current_portfolio_nav * w
                        if slot_budget < 100.0: break
                        open_p = piv_open[c['symbol']].iloc[cur_idx]
                        if np.isnan(open_p) or open_p <= 0: continue
                        fee = slot_budget * 0.0007
                        shares = (slot_budget - fee) / open_p
                        cash -= slot_budget
                        positions[c['symbol']] = {'entry_price': open_p, 'shares': shares, 'hold_count': 0, 'highest_p': open_p}
                        
            # 3. 记录每日 NAV
            current_nav = cash
            for sym, pos in positions.items():
                c_p = piv_close[sym].iloc[cur_idx]
                current_nav += pos['shares'] * (c_p if not np.isnan(c_p) and c_p > 0 else pos['entry_price'])
            daily_nav_records.append({'date': cur_ts, 'nav': current_nav})
            
        df_res = pd.DataFrame(daily_nav_records)
        df_res['return_pct'] = (df_res['nav'] / initial_cash - 1.0) * 100.0
        df_res['peak'] = df_res['nav'].cummax()
        df_res['drawdown'] = (df_res['nav'] - df_res['peak']) / df_res['peak'] * 100.0
        tdf_p = pd.DataFrame(completed_trades)
        
        tot_ret = df_res['return_pct'].iloc[-1]
        final_nav = df_res['nav'].iloc[-1]
        mdd = df_res['drawdown'].min()
        ann_ret = tot_ret * (252 / len(sim_dates))
        daily_rets = df_res['nav'].pct_change().dropna()
        sharpe = (daily_rets.mean() / daily_rets.std() * np.sqrt(252)) if daily_rets.std() > 0 else 0.0
        
        t_count = len(tdf_p)
        wr = (tdf_p['pnl_pct'] > 0).mean() * 100.0 if t_count else 0.0
        pf = abs(tdf_p[tdf_p['pnl_pct'] > 0]['pnl_usd'].sum() / (tdf_p[tdf_p['pnl_pct'] <= 0]['pnl_usd'].sum() + 1e-8)) if t_count else 0.0
        
        return {
            'tot_ret': tot_ret, 'final_nav': final_nav, 'mdd': mdd,
            'ann_ret': ann_ret, 'sharpe': sharpe, 'pf': pf, 'wr': wr, 'trades': t_count
        }

    lev_levels = [1.0, 1.5, 2.0, 2.5, 3.0]
    
    # 1. 近4个月杠杆表现
    start_4m = pd.to_datetime('2026-04-18')
    print("=" * 125)
    print("       LEVERAGE FRONTIER TEST: RECENT 4 MONTHS (2026.04.18 ~ 2026.08.18, 6% Borrow Rate)")
    print("=" * 125)
    print(f"{'杠杆配置方案 (Leverage)':<35s} | {'4个月收益':>10s} | {'年化收益':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s} | {'胜率':>5s}")
    print("-" * 125)
    for lev in lev_levels:
        r4 = test_leverage_run(leverage=lev, start_date_filter=start_4m)
        print(f"Leverage {lev:>3.1f}x 杠杆               | {r4['tot_ret']:>+9.2f}% | {r4['ann_ret']:>+9.2f}% | {r4['mdd']:>7.2f}% | {r4['sharpe']:>8.2f} | {r4['pf']:>6.2f} | {r4['wr']:>4.1f}%")
    print("=" * 125)

    # 2. 4.5年全周期杠杆表现
    print("\n" + "=" * 125)
    print("       LEVERAGE FRONTIER TEST: FULL 4.5 YEARS (2021.12 ~ 2026.08, 6% Borrow Rate)")
    print("=" * 125)
    print(f"{'杠杆配置方案 (Leverage)':<35s} | {'4.5年复利净值':>15s} | {'累计收益率':>10s} | {'最大回撤':>8s} | {'夏普比率':>8s} | {'盈亏比':>6s}")
    print("-" * 125)
    for lev in lev_levels:
        r_all = test_leverage_run(leverage=lev, start_date_filter=None)
        print(f"Leverage {lev:>3.1f}x 杠杆               | ${r_all['final_nav']:>13,.0f} | {r_all['tot_ret']:>+9.1f}% | {r_all['mdd']:>7.2f}% | {r_all['sharpe']:>8.2f} | {r_all['pf']:>6.2f}")
    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_leverage_frontier()
