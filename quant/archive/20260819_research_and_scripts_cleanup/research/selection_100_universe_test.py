# -*- coding: utf-8 -*-
"""
Phase 4: 100 标的宏观宇宙全量选股能力与 IC 大审计
=================================================
数据集: d:/XNLH/data/us_market_100_universe.db (93 只美股核心资产, 4 年日线 + 2 年 1H)
测试维度:
1. 7 大行业资金流雷达在 100 标的宇宙中的宏观捕捉能力
2. 全市场 93 标的截面 5-Day / 10-Day IC 与 Rank IC
3. 选出的 Top 3 / Top 5 篮子未来 5日/10日 收益分布 vs 93 标的全市场基准
"""

import sys
import os
import json
import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr, pearsonr
from datetime import datetime, timedelta

TAXONOMY_PATH = 'd:/XNLH/quant/data/expanded_100_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_market_100_universe.db'

def run_100_universe_audit():
    with open(TAXONOMY_PATH, 'r', encoding='utf-8') as f:
        tax = json.load(f)['sectors']
        
    con = sqlite3.connect(DB_PATH)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna()
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna()
    
    dates = piv_close.index[25:]
    all_tickers = [c for c in piv_close.columns if c not in ['QQQ', 'SPY', 'SOXX', 'SMH', 'GLD', 'SLV', 'USO', 'IWM', 'EEM']]
    
    qqq_close = piv_close['QQQ']
    qqq_ema20 = qqq_close.ewm(span=20).mean()
    
    print("=" * 115)
    print("       PHASE 4: 100-ASSET MACRO UNIVERSE WALK-FORWARD AUDIT (2022 - 2026)")
    print("=" * 115)
    print(f"Total Evaluated Trading Days : {len(dates)} days ({dates[0].strftime('%Y-%m-%d')} to {dates[-1].strftime('%Y-%m-%d')})")
    print(f"Active Stock Universe        : {len(all_tickers)} individual tickers across 7 macro sectors\n")
    
    daily_ic_5d, daily_rank_ic_5d = [], []
    daily_ic_10d, daily_rank_ic_10d = [], []
    
    top3_fwd_5d, top5_fwd_5d, universe_fwd_5d = [], [], []
    top3_fwd_10d, top5_fwd_10d, universe_fwd_10d = [], [], []
    
    for i, cur_date in enumerate(dates):
        if i + 10 >= len(dates):
            break
            
        # 1. 大盘顺势门控
        if qqq_close.loc[cur_date] < qqq_ema20.loc[cur_date]:
            continue
            
        sub_c = piv_close.loc[:cur_date]
        sub_v = piv_vol.loc[:cur_date]
        
        qqq_3d_ret = (sub_c['QQQ'].iloc[-1] / sub_c['QQQ'].iloc[-4] - 1.0) * 100.0
        
        # 2. 7 大行业资金流雷达打分
        sector_scores = []
        for sec_id, sec_data in tax.items():
            s_tickers = [t for t in sec_data['tickers'] if t in sub_c.columns]
            if not s_tickers:
                continue
            rets_3d = [(sub_c[t].iloc[-1] / sub_c[t].iloc[-4] - 1.0) * 100.0 for t in s_tickers]
            med_ret = np.median(rets_3d)
            rel_mom = med_ret - qqq_3d_ret
            breadth = sum(1 for r in rets_3d if r > qqq_3d_ret) / len(rets_3d)
            vol_exp = sub_v[s_tickers].iloc[-1].sum() / (sub_v[s_tickers].iloc[-6:-1].mean().sum() + 1e-8)
            
            s_score = (np.clip(rel_mom/4.0, -2.5, 2.5) * 50.0) + ((breadth - 0.5) * 60.0) + (np.clip(vol_exp - 1.0, -1.0, 1.5) * 20.0)
            sector_scores.append({'sec_id': sec_id, 'score': s_score, 'tickers': s_tickers})
            
        sector_scores.sort(key=lambda x: x['score'], reverse=True)
        winning_sec_tickers = set()
        for s in sector_scores[:2]:
            winning_sec_tickers.update(s['tickers'])
            
        # 3. 个股多因子综合打分 (全市场 93 标的截面打分)
        stock_scores = {}
        for t in all_tickers:
            c = sub_c[t]
            v = sub_v[t]
            
            # 5D RS
            ret_5d = (c.iloc[-1] / c.iloc[-6] - 1.0) * 100.0
            qqq_5d = (sub_c['QQQ'].iloc[-1] / sub_c['QQQ'].iloc[-6] - 1.0) * 100.0
            rs_5d = ret_5d - qqq_5d
            
            # 20D EMA Trend
            ema20 = c.ewm(span=20).mean().iloc[-1]
            trend_dist = (c.iloc[-1] / ema20 - 1.0) * 100.0
            
            # Volume surge
            vol_surge = v.iloc[-1] / (v.iloc[-6:-1].mean() + 1e-8)
            
            # Sector Boost
            sec_boost = 15.0 if t in winning_sec_tickers else 0.0
            
            sc = sec_boost + (rs_5d * 0.35) + (np.clip(trend_dist, -5.0, 10.0) * 0.25) + (min(vol_surge, 3.0) * 0.25 * 5.0)
            stock_scores[t] = sc
            
        # 4. 计算未来 5日 / 10日 收益
        d5 = dates[i + 5]
        d10 = dates[i + 10]
        
        fwd_5d = {}
        fwd_10d = {}
        for t in all_tickers:
            p0 = piv_close.loc[cur_date, t]
            p5 = piv_close.loc[d5, t]
            p10 = piv_close.loc[d10, t]
            r5 = (p5 / p0 - 1.0) * 100.0
            r10 = (p10 / p0 - 1.0) * 100.0
            fwd_5d[t] = r5
            fwd_10d[t] = r10
            universe_fwd_5d.append(r5)
            universe_fwd_10d.append(r10)
            
        # 5. IC 与 Rank IC
        sc_arr = [stock_scores[t] for t in all_tickers]
        r5_arr = [fwd_5d[t] for t in all_tickers]
        r10_arr = [fwd_10d[t] for t in all_tickers]
        
        if np.std(sc_arr) > 1e-4 and np.std(r5_arr) > 1e-4:
            ic5, _ = pearsonr(sc_arr, r5_arr)
            ric5, _ = spearmanr(sc_arr, r5_arr)
            daily_ic_5d.append(ic5)
            daily_rank_ic_5d.append(ric5)
            
        if np.std(sc_arr) > 1e-4 and np.std(r10_arr) > 1e-4:
            ic10, _ = pearsonr(sc_arr, r10_arr)
            ric10, _ = spearmanr(sc_arr, r10_arr)
            daily_ic_10d.append(ic10)
            daily_rank_ic_10d.append(ric10)
            
        # 6. Top 3 & Top 5 统计
        ranked_t = sorted(stock_scores.keys(), key=lambda x: stock_scores[x], reverse=True)
        for t in ranked_t[:3]:
            top3_fwd_5d.append(fwd_5d[t])
            top3_fwd_10d.append(fwd_10d[t])
        for t in ranked_t[:5]:
            top5_fwd_5d.append(fwd_5d[t])
            top5_fwd_10d.append(fwd_10d[t])

    # 统计核心指标
    m_ic5 = np.mean(daily_ic_5d)
    m_ric5 = np.mean(daily_rank_ic_5d)
    ric_ir_5 = (m_ric5 / (np.std(daily_rank_ic_5d) + 1e-8)) * np.sqrt(252)
    pos_ic_pct = (np.array(daily_ic_5d) > 0).mean() * 100.0
    
    m_ic10 = np.mean(daily_ic_10d)
    m_ric10 = np.mean(daily_rank_ic_10d)
    
    print("=" * 115)
    print("           100-ASSET EXPANDED UNIVERSE ALPHA AUDIT (IC / RANK IC REPORT)")
    print("=" * 115)
    print(f"  * 5-Day Mean IC (Pearson)      : {m_ic5:>+6.4f}  (机构线: >0.03 有效, >0.05 优秀)")
    print(f"  * 5-Day Mean Rank IC (Spearman): {m_ric5:>+6.4f}  (全市场 93 标的截面单调性)")
    print(f"  * 5-Day Rank IC IR             :  {ric_ir_5:>+5.2f}  (信息比率: >1.0 具备超强稳定性)")
    print(f"  * Positive IC Days Ratio       :  {pos_ic_pct:>4.1f}%  (选股正相关交易日比例)")
    print(f"  * 10-Day Mean Rank IC          : {m_ric10:>+6.4f}")
    
    print("\n" + "=" * 115)
    print("          FORWARD RETURN DISTRIBUTION: 100-ASSET UNIVERSE vs SELECTED BASKETS")
    print("=" * 115)
    print(f"{'Performance Metric':<32s} | {'Top 3 Selected Basket':<24s} | {'Top 5 Selected Basket':<24s} | {'93-Asset Benchmark'}")
    print("-" * 115)
    
    t3_m5 = np.mean(top3_fwd_5d)
    t5_m5 = np.mean(top5_fwd_5d)
    uni_m5 = np.mean(universe_fwd_5d)
    t3_w5 = (np.array(top3_fwd_5d) > 0).mean() * 100.0
    t5_w5 = (np.array(top5_fwd_5d) > 0).mean() * 100.0
    uni_w5 = (np.array(universe_fwd_5d) > 0).mean() * 100.0
    
    t3_m10 = np.mean(top3_fwd_10d)
    t5_m10 = np.mean(top5_fwd_10d)
    uni_m10 = np.mean(universe_fwd_10d)
    t3_w10 = (np.array(top3_fwd_10d) > 0).mean() * 100.0
    t5_w10 = (np.array(top5_fwd_10d) > 0).mean() * 100.0
    uni_w10 = (np.array(universe_fwd_10d) > 0).mean() * 100.0
    
    print(f"{'Forward 5-Day Mean Return':<32s} | {t3_m5:>+22.2f}% | {t5_m5:>+22.2f}% | {uni_m5:>+20.2f}%")
    print(f"{'Forward 5-Day Win Rate (胜率)':<32s} | {t3_w5:>21.1f}% | {t5_w5:>21.1f}% | {uni_w5:>19.1f}%")
    print(f"{'Forward 5-Day Alpha Spread (超额)':<32s} | {t3_m5 - uni_m5:>+22.2f}% | {t5_m5 - uni_m5:>+22.2f}% | {'Benchmark':>20s}")
    print("-" * 115)
    print(f"{'Forward 10-Day Mean Return':<32s} | {t3_m10:>+22.2f}% | {t5_m10:>+22.2f}% | {uni_m10:>+20.2f}%")
    print(f"{'Forward 10-Day Win Rate (胜率)':<32s} | {t3_w10:>21.1f}% | {t5_w10:>21.1f}% | {uni_w10:>19.1f}%")
    print(f"{'Forward 10-Day Alpha Spread (超额)':<32s} | {t3_m10 - uni_m10:>+22.2f}% | {t5_m10 - uni_m10:>+22.2f}% | {'Benchmark':>20s}")
    print("=" * 115)

if __name__ == '__main__':
    run_100_universe_audit()
