# -*- coding: utf-8 -*-
"""
Phase 3: 因子消融与 Alpha 来源拆解 (Factor Ablation Study)
=========================================================
回答核心问题: 选股模块的 Alpha 到底由谁贡献？
设计 4 组阶梯消融实验:
- Version A: 纯大盘门控 (仅 QQQ > EMA20 过滤, 股票等权随机)
- Version B: 大盘门控 + 行业资金流雷达 (Sector Radar)
- Version C: 大盘门控 + 行业雷达 + 隔夜跳空 (Overnight Gap)
- Version D: 完整模型 (大盘 + 行业 + 跳空 + 盘前放量 + ATR区间门控)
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

from selection.taxonomy import UniverseTaxonomy
from selection.sector_radar import SectorRadar

DEFAULT_US_DB = 'd:/XNLH/data/us_cash_market_2y.db'

def run_factor_ablation_study():
    con = sqlite3.connect(DEFAULT_US_DB)
    df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
    con.close()
    df_1d['date'] = pd.to_datetime(df_1d['date'])
    
    piv_close = df_1d.pivot(index='date', columns='ticker', values='close').dropna()
    piv_high = df_1d.pivot(index='date', columns='ticker', values='high').dropna()
    piv_low = df_1d.pivot(index='date', columns='ticker', values='low').dropna()
    piv_vol = df_1d.pivot(index='date', columns='ticker', values='volume').dropna()
    
    dates = piv_close.index[25:]
    tickers = [c for c in piv_close.columns if c not in ['QQQ', 'SPY', 'SOXX', 'GLD', 'SLV', 'USO']]
    
    taxonomy = UniverseTaxonomy()
    sector_radar = SectorRadar(taxonomy=taxonomy, db_path=DEFAULT_US_DB)
    
    qqq_close = piv_close['QQQ']
    qqq_ema20 = qqq_close.ewm(span=20).mean()
    
    print("=" * 115)
    print("       PHASE 3: FACTOR ABLATION & ALPHA SOURCE DISSECTION (4 YEARS, 2022 - 2026)")
    print("=" * 115)
    print(f"Evaluating {len(dates)} Trading Days across 4 Factor Configurations...\n")
    
    # 容器
    records = {'A': {'ic': [], 'ric': [], 'top3_ret': []},
               'B': {'ic': [], 'ric': [], 'top3_ret': []},
               'C': {'ic': [], 'ric': [], 'top3_ret': []},
               'D': {'ic': [], 'ric': [], 'top3_ret': []}}
               
    for i, cur_date in enumerate(dates):
        if i + 5 >= len(dates):
            break
            
        date_plus_5 = dates[i + 5]
        
        # 计算未来 5 日收益
        fwd_5d = {}
        for t in tickers:
            p_now = piv_close.loc[cur_date, t]
            p_5d = piv_close.loc[date_plus_5, t]
            fwd_5d[t] = (p_5d / p_now - 1.0) * 100.0
            
        ret_5d_list = [fwd_5d[t] for t in tickers]
        
        # 1. 基础特征提取
        sub_c = piv_close.loc[:cur_date]
        sub_h = piv_high.loc[:cur_date]
        sub_l = piv_low.loc[:cur_date]
        sub_v = piv_vol.loc[:cur_date]
        
        # 行业雷达结果
        sector_ranks = sector_radar.evaluate_at_date(cur_date)
        winning_sec_tickers = set()
        if sector_ranks:
            for s in sector_ranks[:2]:
                winning_sec_tickers.update(s['member_tickers'])
                
        # -------------------------------------------------------------
        # Config A: 纯大盘门控 (随机打分)
        # -------------------------------------------------------------
        if qqq_close.loc[cur_date] >= qqq_ema20.loc[cur_date]:
            np.random.seed(i)
            scores_a = {t: np.random.randn() for t in tickers}
            sc_list_a = [scores_a[t] for t in tickers]
            ic_a, _ = pearsonr(sc_list_a, ret_5d_list)
            ric_a, _ = spearmanr(sc_list_a, ret_5d_list)
            records['A']['ic'].append(ic_a)
            records['A']['ric'].append(ric_a)
            top3_a = sorted(tickers, key=lambda x: scores_a[x], reverse=True)[:3]
            records['A']['top3_ret'].extend([fwd_5d[t] for t in top3_a])
            
        # -------------------------------------------------------------
        # Config B: 大盘门控 + 行业资金雷达
        # -------------------------------------------------------------
        if qqq_close.loc[cur_date] >= qqq_ema20.loc[cur_date]:
            scores_b = {}
            for t in tickers:
                sec_boost = 10.0 if t in winning_sec_tickers else 0.0
                scores_b[t] = sec_boost + np.random.randn() * 0.1
            sc_list_b = [scores_b[t] for t in tickers]
            if np.std(sc_list_b) > 1e-4:
                ic_b, _ = pearsonr(sc_list_b, ret_5d_list)
                ric_b, _ = spearmanr(sc_list_b, ret_5d_list)
                records['B']['ic'].append(ic_b)
                records['B']['ric'].append(ric_b)
            top3_b = sorted(tickers, key=lambda x: scores_b[x], reverse=True)[:3]
            records['B']['top3_ret'].extend([fwd_5d[t] for t in top3_b])
            
        # -------------------------------------------------------------
        # Config C: 大盘门控 + 行业雷达 + 隔夜跳空 (Gap)
        # -------------------------------------------------------------
        if qqq_close.loc[cur_date] >= qqq_ema20.loc[cur_date]:
            scores_c = {}
            for t in tickers:
                sec_boost = 10.0 if t in winning_sec_tickers else 0.0
                gap = (sub_c[t].iloc[-1] / sub_c[t].iloc[-2] - 1.0) * 100.0
                scores_c[t] = sec_boost + gap * 2.0
            sc_list_c = [scores_c[t] for t in tickers]
            if np.std(sc_list_c) > 1e-4:
                ic_c, _ = pearsonr(sc_list_c, ret_5d_list)
                ric_c, _ = spearmanr(sc_list_c, ret_5d_list)
                records['C']['ic'].append(ic_c)
                records['C']['ric'].append(ric_c)
            top3_c = sorted(tickers, key=lambda x: scores_c[x], reverse=True)[:3]
            records['C']['top3_ret'].extend([fwd_5d[t] for t in top3_c])
            
        # -------------------------------------------------------------
        # Config D: 完整模型 (大盘 + 行业 + 跳空 + 放量 + ATR门控)
        # -------------------------------------------------------------
        if qqq_close.loc[cur_date] >= qqq_ema20.loc[cur_date]:
            scores_d = {}
            for t in tickers:
                c_s = sub_c[t]
                h_s = sub_h[t]
                l_s = sub_l[t]
                v_s = sub_v[t]
                
                # ATR
                tr = pd.concat([h_s - l_s, (h_s - c_s.shift(1)).abs(), (l_s - c_s.shift(1)).abs()], axis=1).max(axis=1)
                atr_pct = (tr.rolling(20).mean().iloc[-1] / c_s.iloc[-1]) * 100.0
                if atr_pct < 1.5 or atr_pct > 9.5:
                    scores_d[t] = -999.0
                    continue
                    
                sec_boost = 10.0 if t in winning_sec_tickers else 0.0
                gap = (c_s.iloc[-1] / c_s.iloc[-2] - 1.0) * 100.0
                vol_s = v_s.iloc[-1] / (v_s.iloc[-6:-1].mean() + 1e-8)
                
                scores_d[t] = sec_boost + (gap * 1.5) + (min(vol_s, 3.0) * 2.0)
                
            sc_list_d = [scores_d[t] for t in tickers]
            valid_d = [s for s in sc_list_d if s > -900]
            if len(valid_d) >= 3 and np.std(sc_list_d) > 1e-4:
                ic_d, _ = pearsonr(sc_list_d, ret_5d_list)
                ric_d, _ = spearmanr(sc_list_d, ret_5d_list)
                records['D']['ic'].append(ic_d)
                records['D']['ric'].append(ric_d)
            top3_d = sorted(tickers, key=lambda x: scores_d[x], reverse=True)[:3]
            records['D']['top3_ret'].extend([fwd_5d[t] for t in top3_d if scores_d[t] > -900])

    print("=" * 115)
    print("                    FACTOR ABLATION SHOWDOWN REPORT (4-YEAR BENCHMARK)")
    print("=" * 115)
    print(f"{'Factor Configuration Model':<35s} | {'Mean IC':<10s} | {'Mean Rank IC':<14s} | {'Top 3 Fwd 5D Mean':<18s} | {'Win Rate %'}")
    print("-" * 115)
    
    configs = [
        ('A. Regime Only (QQQ > EMA20)', 'A'),
        ('B. Regime + Sector Radar', 'B'),
        ('C. Regime + Sector + Gap', 'C'),
        ('D. Full Model (+ Vol Surge + ATR)', 'D')
    ]
    
    for label, k in configs:
        m_ic = np.mean(records[k]['ic']) if records[k]['ic'] else 0.0
        m_ric = np.mean(records[k]['ric']) if records[k]['ric'] else 0.0
        t3_ret = np.mean(records[k]['top3_ret']) if records[k]['top3_ret'] else 0.0
        wr = (np.array(records[k]['top3_ret']) > 0).mean() * 100.0 if records[k]['top3_ret'] else 0.0
        print(f"{label:<35s} | {m_ic:>+8.4f} | {m_ric:>+12.4f} | {t3_ret:>+16.2f}% | {wr:>8.1f}%")
    print("=" * 115)

if __name__ == '__main__':
    run_factor_ablation_study()
