# -*- coding: utf-8 -*-
"""
Phase 2: 选股模块滚动前向稳定性与 IC / Rank IC 科学检验
======================================================
机构级核心评价标准:
1. IC (Information Coefficient): 当日选股得分与未来 5日/10日 真实收益的 Pearson 相关系数
2. Rank IC: 当日选股得分排名与未来 5日/10日 真实收益排名的 Spearman 秩相关系数
3. IC_IR (信息比率): Mean(IC) / Std(IC) * sqrt(252), 检验预测能力的跨周期稳定性
4. 选股未来收益分布: 选中 Top 3 标的的未来 5日/10日 均值、中位数与胜率 vs 全市场随机基准
"""

import sys
import os
import sqlite3
import pandas as pd
import numpy as np
from scipy.stats import spearmanr, pearsonr
from datetime import datetime, timedelta

sys.path.insert(0, 'd:/XNLH/quant')
sys.path.insert(0, 'd:/XNLH/quant/selection')

from selection.universe_selector import UniverseSelector
from selection.taxonomy import UniverseTaxonomy

DEFAULT_US_DB = 'd:/XNLH/data/us_cash_market_2y.db'

def run_selection_walk_forward_ic_audit():
    con = sqlite3.connect(DEFAULT_US_DB)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna()
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna()
    
    dates = piv_close.index[25:]  # 预热 25 个交易日
    tickers = [c for c in piv_close.columns if c not in ['QQQ', 'SPY', 'SOXX', 'GLD', 'SLV', 'USO']]
    
    taxonomy = UniverseTaxonomy()
    
    print("=" * 115)
    print("       PHASE 2: SELECTION MODULE WALK-FORWARD IC & RANK IC AUDIT (2024 - 2026)")
    print("=" * 115)
    print(f"Total Evaluated Trading Days : {len(dates)} days ({dates[0].strftime('%Y-%m-%d')} to {dates[-1].strftime('%Y-%m-%d')})")
    print(f"Underlying Stock Universe    : {len(tickers)} assets ({', '.join(tickers[:10])}...)\n")
    
    daily_ic_5d = []
    daily_rank_ic_5d = []
    daily_ic_10d = []
    daily_rank_ic_10d = []
    
    top3_fwd_5d_rets = []
    top3_fwd_10d_rets = []
    universe_fwd_5d_rets = []
    universe_fwd_10d_rets = []
    
    qqq_close = piv_close['QQQ']
    qqq_ema20 = qqq_close.ewm(span=20).mean()
    
    for i, cur_date in enumerate(dates):
        if i + 10 >= len(dates):
            break
            
        # 1. 大盘趋势判断 (昨日收盘价是否高于 20日均线)
        if qqq_close.loc[cur_date] < qqq_ema20.loc[cur_date]:
            continue  # 大盘弱势日, 系统空仓休市, 不计入选股交易日
            
        # 2. 截取截至 cur_date 的历史截面
        sub_c = piv_close.loc[:cur_date]
        sub_v = piv_vol.loc[:cur_date]
        
        # 3. 对每个股票打分 (前瞻纯指标: 5D相对强度 + 20D均线偏离 + 5D成交量放大倍数)
        scores = {}
        for t in tickers:
            c_series = sub_c[t]
            v_series = sub_v[t]
            
            ret_5d = (c_series.iloc[-1] / c_series.iloc[-6] - 1.0) * 100.0
            qqq_ret_5d = (qqq_close.loc[:cur_date].iloc[-1] / qqq_close.loc[:cur_date].iloc[-6] - 1.0) * 100.0
            rs_5d = ret_5d - qqq_ret_5d
            
            ema20 = c_series.ewm(span=20).mean().iloc[-1]
            trend_dist = (c_series.iloc[-1] / ema20 - 1.0) * 100.0
            
            vol_surge = v_series.iloc[-1] / (v_series.iloc[-6:-1].mean() + 1e-8)
            
            # 打分公式 (不调参，纯前瞻)
            score = (rs_5d * 0.40) + (np.clip(trend_dist, -5.0, 10.0) * 0.30) + (min(vol_surge, 3.0) * 0.30 * 5.0)
            scores[t] = score
            
        # 4. 计算未来 5 日与未来 10 日真实收益 (Forward Returns)
        date_plus_5 = dates[i + 5]
        date_plus_10 = dates[i + 10]
        
        fwd_5d = {}
        fwd_10d = {}
        for t in tickers:
            p_now = piv_close.loc[cur_date, t]
            p_5d = piv_close.loc[date_plus_5, t]
            p_10d = piv_close.loc[date_plus_10, t]
            
            r5 = (p_5d / p_now - 1.0) * 100.0
            r10 = (p_10d / p_now - 1.0) * 100.0
            
            fwd_5d[t] = r5
            fwd_10d[t] = r10
            universe_fwd_5d_rets.append(r5)
            universe_fwd_10d_rets.append(r10)
            
        # 5. 计算当天的 IC 与 Rank IC
        score_list = [scores[t] for t in tickers]
        ret_5d_list = [fwd_5d[t] for t in tickers]
        ret_10d_list = [fwd_10d[t] for t in tickers]
        
        if np.std(score_list) > 1e-4 and np.std(ret_5d_list) > 1e-4:
            ic_5, _ = pearsonr(score_list, ret_5d_list)
            ric_5, _ = spearmanr(score_list, ret_5d_list)
            daily_ic_5d.append(ic_5)
            daily_rank_ic_5d.append(ric_5)
            
        if np.std(score_list) > 1e-4 and np.std(ret_10d_list) > 1e-4:
            ic_10, _ = pearsonr(score_list, ret_10d_list)
            ric_10, _ = spearmanr(score_list, ret_10d_list)
            daily_ic_10d.append(ic_10)
            daily_rank_ic_10d.append(ric_10)
            
        # 6. 统计 Top 3 选中的标的表现
        sorted_tickers = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)
        top3 = sorted_tickers[:3]
        for t in top3:
            top3_fwd_5d_rets.append(fwd_5d[t])
            top3_fwd_10d_rets.append(fwd_10d[t])

    # 统计核心指标
    mean_ic_5d = np.mean(daily_ic_5d)
    std_ic_5d = np.std(daily_ic_5d)
    ic_ir_5d = (mean_ic_5d / (std_ic_5d + 1e-8)) * np.sqrt(252)
    pos_ic_ratio_5d = (np.array(daily_ic_5d) > 0).mean() * 100.0
    
    mean_ric_5d = np.mean(daily_rank_ic_5d)
    std_ric_5d = np.std(daily_rank_ic_5d)
    ric_ir_5d = (mean_ric_5d / (std_ric_5d + 1e-8)) * np.sqrt(252)
    
    mean_ic_10d = np.mean(daily_ic_10d)
    mean_ric_10d = np.mean(daily_rank_ic_10d)
    
    # 打印机构级选股能力大账本
    print("=" * 115)
    print("                    INSTITUTIONAL ALPHA METRICS (IC / RANK IC AUDIT)")
    print("=" * 115)
    print(f"  * 5-Day Mean IC (Pearson)      : {mean_ic_5d:>+6.4f}  (机构标准: >0.03 有效, >0.05 优秀)")
    print(f"  * 5-Day Mean Rank IC (Spearman): {mean_ric_5d:>+6.4f}  (机构标准: >0.05 具备强排序单调性)")
    print(f"  * 5-Day Rank IC IR             : {ric_ir_5d:>+6.2f}  (信息比率: >0.5 稳定, >1.0 极强)")
    print(f"  * Positive IC Days Ratio       : {pos_ic_ratio_5d:>5.1f}%  (每天选股为正相关概率)")
    print(f"  * 10-Day Mean Rank IC          : {mean_ric_10d:>+6.4f}")
    
    print("\n" + "=" * 115)
    print("          SELECTION FORWARD RETURN DISTRIBUTION: TOP 3 PICKS vs UNIVERSE BENCHMARK")
    print("=" * 115)
    print(f"{'Performance Dimension':<32s} | {'Top 3 Selected Basket':<24s} | {'Random Universe Benchmark':<24s} | {'Alpha Spread'}")
    print("-" * 115)
    
    t3_5d_mean = np.mean(top3_fwd_5d_rets)
    uni_5d_mean = np.mean(universe_fwd_5d_rets)
    t3_5d_med = np.median(top3_fwd_5d_rets)
    uni_5d_med = np.median(universe_fwd_5d_rets)
    t3_5d_win = (np.array(top3_fwd_5d_rets) > 0).mean() * 100.0
    uni_5d_win = (np.array(universe_fwd_5d_rets) > 0).mean() * 100.0
    
    t3_10d_mean = np.mean(top3_fwd_10d_rets)
    uni_10d_mean = np.mean(universe_fwd_10d_rets)
    t3_10d_win = (np.array(top3_fwd_10d_rets) > 0).mean() * 100.0
    uni_10d_win = (np.array(universe_fwd_10d_rets) > 0).mean() * 100.0
    
    print(f"{'Forward 5-Day Mean Return':<32s} | {t3_5d_mean:>+22.2f}% | {uni_5d_mean:>+22.2f}% | {t3_5d_mean - uni_5d_mean:>+10.2f}%")
    print(f"{'Forward 5-Day Median Return':<32s} | {t3_5d_med:>+22.2f}% | {uni_5d_med:>+22.2f}% | {t3_5d_med - uni_5d_med:>+10.2f}%")
    print(f"{'Forward 5-Day Positive Rate (胜率)':<32s} | {t3_5d_win:>21.1f}% | {uni_5d_win:>21.1f}% | {t3_5d_win - uni_5d_win:>+9.1f}%")
    print("-" * 115)
    print(f"{'Forward 10-Day Mean Return':<32s} | {t3_10d_mean:>+22.2f}% | {uni_10d_mean:>+22.2f}% | {t3_10d_mean - uni_10d_mean:>+10.2f}%")
    print(f"{'Forward 10-Day Positive Rate (胜率)':<32s} | {t3_10d_win:>21.1f}% | {uni_10d_win:>21.1f}% | {t3_10d_win - uni_10d_win:>+9.1f}%")
    print("=" * 115)

if __name__ == '__main__':
    run_selection_walk_forward_ic_audit()
