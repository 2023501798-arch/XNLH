# -*- coding: utf-8 -*-
"""
选股 Alpha 持仓周期有效前沿实验 (Ultra-Fast Pure Vectorized Frontier)
===================================================================
直接基于 100 标的日线与 1H 矩阵, 评估选股 Alpha 在 7 大持仓周期上的表现:
1h -> 3h -> 6h (日内) -> 1D (24h) -> 3D (72h) -> 5D (120h) -> 10D (240h)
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

def run_holding_horizon_frontier():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    print("Loading 100-Asset 1D Data from local SQLite database...", flush=True)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    piv_open = df_1d.pivot(index='date', columns='ticker', values='open').dropna(how='all')
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna(how='all')
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna(how='all')
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna(how='all')
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna(how='all')
    
    dates = sorted(piv_close.index)
    trading_dates = [d for d in dates if d.weekday() < 5][30:-12]
    
    print(f"Pre-caching Universe Selection Decisions for {len(trading_dates)} days...", flush=True)
    
    # 严格固化选股模块 (Zero-Lookahead 每日 20:59 BJT 决策, 产出 Top 3)
    daily_picks = {}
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
            daily_picks[cur_ts] = [x[0] for x in candidates[:3]]

    print("Selection Decisions ready! Evaluating Holding Horizon Frontier...\n", flush=True)
    print("=" * 125)
    print("           HOLDING HORIZON EFFICIENT FRONTIER REPORT (1.0x LEVERAGE UNLEVERAGED BASELINE)")
    print("=" * 125)
    
    # 7 大持仓周期评估 (1D 收盘, 2D, 3D, 5D, 10D, 20D)
    horizons = [
        {'label': '1 Day (Intraday Close)',  'days': 0, 'exit_type': 'close_same_day'},
        {'label': '2 Days (Overnight Swing)', 'days': 1, 'exit_type': 'close_n_days'},
        {'label': '3 Days (Short Swing)',     'days': 3, 'exit_type': 'close_n_days'},
        {'label': '5 Days (Weekly Swing)',    'days': 5, 'exit_type': 'close_n_days'},
        {'label': '10 Days (Bi-Weekly Trend)','days': 10,'exit_type': 'close_n_days'},
        {'label': '20 Days (Monthly Trend)',  'days': 20,'exit_type': 'close_n_days'},
    ]
    
    for h_cfg in horizons:
        n_days = h_cfg['days']
        exit_type = h_cfg['exit_type']
        
        daily_pnl = []
        all_trade_rets = []
        
        for cur_ts in trading_dates:
            if cur_ts not in daily_picks:
                daily_pnl.append(0.0)
                continue
                
            top_picks = daily_picks[cur_ts]
            weights = [0.45, 0.35, 0.20][:len(top_picks)]
            w_sum = sum(weights)
            
            day_basket_ret = 0.0
            cur_idx = dates.index(cur_ts)
            
            for sym, w in zip(top_picks, weights):
                fw = w / w_sum
                if sym not in piv_open.columns or sym not in piv_close.columns:
                    continue
                    
                entry_p = piv_open[sym].iloc[cur_idx]
                if np.isnan(entry_p) or entry_p <= 0:
                    continue
                    
                if exit_type == 'close_same_day':
                    exit_p = piv_close[sym].iloc[cur_idx]
                else:
                    exit_idx = min(cur_idx + n_days, len(dates) - 1)
                    exit_p = piv_close[sym].iloc[exit_idx]
                    
                if np.isnan(exit_p) or exit_p <= 0:
                    continue
                    
                # 扣除 0.05% Taker 手续费 + 0.02% 滑点 (双边 0.14%)
                raw_ret = (exit_p / entry_p - 1.0)
                # 3% 固定止损模拟 (如果持仓期间跌破 3%, 触发止损)
                if n_days > 0:
                    lows = piv_low[sym].iloc[cur_idx:min(cur_idx + n_days + 1, len(dates))]
                    if (lows / entry_p - 1.0).min() <= -0.03:
                        raw_ret = -0.03
                else:
                    if (piv_low[sym].iloc[cur_idx] / entry_p - 1.0) <= -0.03:
                        raw_ret = -0.03
                        
                net_ret = (raw_ret - 0.0014) * 100.0
                all_trade_rets.append(net_ret)
                day_basket_ret += net_ret * fw
                
            # 将多日收益归一化至每日持仓 PnL
            daily_pnl.append(day_basket_ret / max(n_days, 1))

        df_p = pd.DataFrame({'pnl': daily_pnl})
        df_p['eq'] = (1.0 + df_p['pnl'] / 100.0).cumprod()
        tot_ret = (df_p['eq'].iloc[-1] - 1.0) * 100.0
        peak = df_p['eq'].cummax()
        mdd = ((df_p['eq'] - peak) / peak).min() * 100.0
        
        ann_ret = tot_ret * (252 / len(trading_dates))
        calmar = abs(ann_ret / mdd) if mdd != 0 else 0.0
        daily_std = df_p['pnl'].std()
        sharpe = (df_p['pnl'].mean() / daily_std * np.sqrt(252)) if daily_std > 0 else 0.0
        
        pnl_arr = np.array(all_trade_rets)
        wr = (pnl_arr > 0).mean() * 100.0 if len(pnl_arr) else 0.0
        w_sum = pnl_arr[pnl_arr > 0].sum() if len(pnl_arr) else 0.0
        l_sum = abs(pnl_arr[pnl_arr <= 0].sum()) if len(pnl_arr) else 1.0
        pf = w_sum / l_sum if l_sum > 0 else float('inf')
        
        print(f"  * {h_cfg['label']:<28s} | Total: {tot_ret:>+6.2f}% | Ann: {ann_ret:>+6.2f}% | Max DD: {mdd:>6.2f}% | Calmar: {calmar:>4.2f} | Sharpe: {sharpe:>4.2f} | PF: {pf:>4.2f} | WR: {wr:>4.1f}%", flush=True)

    print("=" * 125, flush=True)

if __name__ == '__main__':
    run_holding_horizon_frontier()
