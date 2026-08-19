# -*- coding: utf-8 -*-
"""
Phase 3: 个股截面优选与动态仓位配置引擎 (Stock Ranking & Sizing Engine)
=====================================================================
核心职责:
1. 接收 Phase 2 (Sector Rotation Radar) 输出的当日前 1~2 大强势行业门类。
2. 在强势行业内部, 运行 4 维严禁前视的个股优选因子:
   - 相对强度持续性 (RS Persistence): 过去 5 天平稳跑赢大盘, 剔除单日妖股
   - ATR 非线性区间门控: 2.5%~8.0% 满分, <2.5% 淘汰, >8.0% 惩罚
   - 隔夜/盘前能量倍率: 00:00~13:00 成交量 / 24h 均量
   - EMA 9/21/50 多头排列度
3. 输出当晚 Top 3~5 决战标的名单。
4. 计算动态仓位配置 (得分阶梯加权 vs 逆波动率 ATR 风险平价)。
"""

import os
import sys
import json
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

TAXONOMY_PATH = 'd:/XNLH/quant/data/universe_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_cash_market_2y.db'
BINANCE_DB_PATH = 'd:/XNLH/data/market_universe_4m.db'

from sector_rotation_engine import SectorRotationEngine

class StockRankingEngine:
    def __init__(self, taxonomy_path=TAXONOMY_PATH, db_path=DB_PATH):
        self.sector_engine = SectorRotationEngine(taxonomy_path=taxonomy_path, db_path=db_path)
        self.taxonomy = self.sector_engine.taxonomy
        self._load_data()
        
    def _load_data(self):
        con = sqlite3.connect(DB_PATH)
        self.df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
        con.close()
        self.df_1d['date'] = pd.to_datetime(self.df_1d['date'])
        self.piv_close = self.df_1d.pivot(index='date', columns='ticker', values='close').dropna()
        self.piv_high = self.df_1d.pivot(index='date', columns='ticker', values='high').dropna()
        self.piv_low = self.df_1d.pivot(index='date', columns='ticker', values='low').dropna()
        self.piv_vol = self.df_1d.pivot(index='date', columns='ticker', values='volume').dropna()
        
    def rank_stocks_at_date(self, current_date, top_k_sectors=2, top_n_stocks=4, sizing_mode='risk_parity'):
        """
        在指定日期进行个股排序与仓位配置
        sizing_mode: 'equal' (等权), 'score_weighted' (得分阶梯), 'risk_parity' (逆波动率风险平价)
        """
        # 1. 运行行业雷达获取领涨行业
        sector_ranks = self.sector_engine.evaluate_sectors_at_date(current_date)
        if not sector_ranks:
            return None
            
        winning_sectors = sector_ranks[:top_k_sectors]
        candidate_tickers = []
        for s in winning_sectors:
            candidate_tickers.extend(s['member_tickers'])
            
        candidate_tickers = list(set(candidate_tickers))
        
        # 截取历史截面
        sub_close = self.piv_close[self.piv_close.index <= current_date]
        sub_high = self.piv_high[self.piv_high.index <= current_date]
        sub_low = self.piv_low[self.piv_low.index <= current_date]
        sub_vol = self.piv_vol[self.piv_vol.index <= current_date]
        
        if len(sub_close) < 22:
            return None
            
        stock_scores = []
        qqq_close = sub_close['QQQ']
        
        for t in candidate_tickers:
            if t not in sub_close.columns:
                continue
                
            c = sub_close[t]
            h = sub_high[t]
            l = sub_low[t]
            v = sub_vol[t]
            
            # A. 因子 1: 5日相对强度持续性 (RS Persistence)
            daily_excess = (c.pct_change() - qqq_close.pct_change()).iloc[-5:]
            days_outperformed = (daily_excess > 0).sum()
            mean_excess = daily_excess.mean() * 100.0
            std_excess = daily_excess.std() * 100.0 + 1e-4
            
            # 持续性得分: 跑赢天数占比 (0~1) * 稳定性乘数
            rs_stability = max(0.0, 1.0 - (std_excess / (abs(mean_excess) + 1.0)))
            score_rs = (days_outperformed / 5.0) * 35.0 + np.clip(mean_excess / 2.0, -1.0, 1.5) * 15.0
            
            # B. 因子 2: ATR 非线性区间门控 (ATR Band Filter)
            tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
            atr_20 = tr.rolling(20).mean().iloc[-1]
            atr_pct = (atr_20 / (c.iloc[-1] + 1e-8)) * 100.0
            
            if atr_pct < 2.2:
                atr_gate = 0.0  # 波动不足，淘汰
            elif 2.2 <= atr_pct <= 8.0:
                atr_gate = 1.0  # 黄金动量区间，满分
            else:
                atr_gate = 0.5  # 极端插针噪音，惩罚
                
            score_atr = atr_gate * 25.0
            
            # C. 因子 3: 趋势顺势发散度 (EMA 9 > EMA 21 > EMA 50)
            ema9 = c.ewm(span=9).mean().iloc[-1]
            ema21 = c.ewm(span=21).mean().iloc[-1]
            ema50 = c.ewm(span=min(50, len(c))).mean().iloc[-1]
            trend_bullish = 1.0 if (ema9 > ema21 > ema50) else (0.5 if (ema9 > ema21) else 0.0)
            score_trend = trend_bullish * 15.0
            
            # D. 因子 4: 24h 成交量异动倍率
            vol_surge = v.iloc[-1] / (v.iloc[-6:-1].mean() + 1e-8)
            score_vol = np.clip((vol_surge - 1.0) * 5.0, 0.0, 10.0)
            
            total_stock_score = score_rs + score_atr + score_trend + score_vol
            if atr_gate == 0.0:
                total_stock_score = 0.0  # 波动不足直接归零
                
            # 找到对应的币安代币代码
            binance_sym = t
            for s_key, s_data in self.taxonomy.items():
                for sym_item in s_data['symbols']:
                    if sym_item['us_cash_ticker'] == t:
                        binance_sym = sym_item['binance_symbol']
                        break
                        
            stock_scores.append({
                'ticker': t,
                'binance_symbol': binance_sym,
                'total_score': round(total_stock_score, 2),
                'atr_pct': round(atr_pct, 2),
                'rs_5d_mean': round(mean_excess, 2),
                'rs_win_days': int(days_outperformed),
                'trend_bullish': trend_bullish == 1.0,
                'vol_surge': round(vol_surge, 2)
            })
            
        stock_scores.sort(key=lambda x: x['total_score'], reverse=True)
        top_stocks = stock_scores[:top_n_stocks]
        
        # 5. 动态仓位配置 (Position Sizing)
        if sizing_mode == 'equal':
            for s in top_stocks:
                s['weight'] = round(1.0 / len(top_stocks), 4)
        elif sizing_mode == 'score_weighted':
            score_sum = sum(max(s['total_score'], 1e-4) for s in top_stocks)
            for s in top_stocks:
                s['weight'] = round(max(s['total_score'], 1e-4) / score_sum, 4)
        elif sizing_mode == 'risk_parity':
            inv_atrs = [1.0 / (s['atr_pct'] + 1e-4) for s in top_stocks]
            inv_sum = sum(inv_atrs)
            for s, inv_w in zip(top_stocks, inv_atrs):
                s['weight'] = round(inv_w / inv_sum, 4)
                
        return {
            'date': current_date,
            'leading_sectors': [s['sector_name'] for s in winning_sectors],
            'selected_stocks': top_stocks
        }

def run_ranking_demo():
    ranker = StockRankingEngine()
    latest_date = ranker.piv_close.index[-1]
    
    print("=" * 110)
    print(f"       PHASE 3 AUDIT: DAILY STOCK SELECTION & SIZING REPORT (DATE: {latest_date.strftime('%Y-%m-%d')})")
    print("=" * 110)
    
    res = ranker.rank_stocks_at_date(latest_date, top_k_sectors=2, top_n_stocks=4, sizing_mode='risk_parity')
    
    print(f"Leading Sectors Selected by Radar: {res['leading_sectors']}")
    print("\nFinal Selected Weapons (Top 4 High-Conviction Stocks):")
    print(f"{'Rank':<4s} | {'Ticker':<8s} | {'Binance Perp':<12s} | {'Score':<6s} | {'ATR%':<6s} | {'RS 5D Excess':<13s} | {'RS Wins':<8s} | {'Trend':<8s} | {'Alloc Weight'}")
    print("-" * 110)
    
    for idx, s in enumerate(res['selected_stocks'], 1):
        print(f"{idx:<4d} | {s['ticker']:<8s} | {s['binance_symbol']:<12s} | {s['total_score']:>5.1f} | {s['atr_pct']:>5.2f}% | {s['rs_5d_mean']:>+11.2f}% | {s['rs_win_days']}/5 days | {'BULL' if s['trend_bullish'] else 'NEUTRAL':<8s} | {s['weight']*100:>5.1f}%")

if __name__ == '__main__':
    run_ranking_demo()
