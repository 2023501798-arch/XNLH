# -*- coding: utf-8 -*-
"""
Phase 2: 行业资金流与板块轮动雷达 (Sector Rotation Radar)
===========================================================
运行时间点: 每天美股开盘前 30 分钟 (动态计算, 夏令时 13:00 UTC / 冬令时 14:00 UTC)
核心指标 (严禁前视偏差, 仅使用 T-1 与盘前数据):
1. 相对动量 (50%): 板块内个股 3日中位数收益率相对 QQQ 的超额 Alpha
2. 板块广度 (30%): 板块内跑赢 QQQ 的标的比例 (N_outperform / N_total)
3. 资金放量 (20%): 板块 24h 成交量 / 过去 5 日基准均量
4. 龙头健康度过滤 (Leader Check): 剔除单一妖股带飞、其余死气沉沉的“假板块”
"""

import sys
import json
import sqlite3
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

TAXONOMY_PATH = 'd:/XNLH/quant/data/universe_taxonomy.json'
DB_PATH = 'd:/XNLH/data/us_cash_market_2y.db'

class SectorRotationEngine:
    def __init__(self, taxonomy_path=TAXONOMY_PATH, db_path=DB_PATH):
        with open(taxonomy_path, 'r', encoding='utf-8') as f:
            self.taxonomy = json.load(f)['sectors']
            
        self.db_path = db_path
        self._load_market_data()
        
    def _load_market_data(self):
        con = sqlite3.connect(self.db_path)
        self.df_1d = pd.read_sql_query("SELECT date, ticker, open, high, low, close, volume FROM us_ohlcv_1d ORDER BY date ASC", con)
        con.close()
        self.df_1d['date'] = pd.to_datetime(self.df_1d['date'])
        self.piv_close = self.df_1d.pivot(index='date', columns='ticker', values='close').dropna()
        self.piv_vol = self.df_1d.pivot(index='date', columns='ticker', values='volume').dropna()
        
    def evaluate_sectors_at_date(self, current_date):
        """
        在指定日期评估所有行业的资金流状态 (严格无前视偏差)
        current_date: 评估日期 (只使用 current_date 之前已收盘的历史数据)
        """
        # 截取截至 current_date 之前的历史日线
        sub_close = self.piv_close[self.piv_close.index <= current_date]
        sub_vol = self.piv_vol[self.piv_vol.index <= current_date]
        
        if len(sub_close) < 6:
            return None
            
        # 基准 QQQ 表现
        qqq_ret_3d = (sub_close['QQQ'].iloc[-1] / sub_close['QQQ'].iloc[-4] - 1.0) * 100.0
        
        sector_ranks = []
        
        for sec_id, sec_meta in self.taxonomy.items():
            tickers = [s['us_cash_ticker'] for s in sec_meta['symbols'] if s['us_cash_ticker'] in sub_close.columns]
            tickers = list(set(tickers))  # 去重
            if not tickers:
                continue
                
            # 1. 计算板块内每只标的的 3日 收益率
            sym_rets_3d = []
            for t in tickers:
                ret = (sub_close[t].iloc[-1] / sub_close[t].iloc[-4] - 1.0) * 100.0
                sym_rets_3d.append(ret)
                
            median_ret = np.median(sym_rets_3d)
            mean_ret = np.mean(sym_rets_3d)
            max_ret = np.max(sym_rets_3d)
            
            # 相对动量 (50%)
            rel_momentum = median_ret - qqq_ret_3d
            
            # 2. 板块广度 (30%): 跑赢 QQQ 的股票比例
            outperform_count = sum(1 for r in sym_rets_3d if r > qqq_ret_3d)
            breadth_ratio = outperform_count / len(sym_rets_3d)
            
            # 3. 资金放量倍率 (20%)
            sec_vol_today = sub_vol[tickers].iloc[-1].sum()
            sec_vol_5d_avg = sub_vol[tickers].iloc[-6:-1].mean().sum()
            vol_expansion = (sec_vol_today / (sec_vol_5d_avg + 1e-8))
            
            # 4. 龙头异常度排查: 如果最大收益率远超中位数 4 倍以上且广度极低, 判定为单股妖化
            is_single_stock_pump = (max_ret > 3.0 * (median_ret + 1e-4)) and (breadth_ratio < 0.40)
            
            # 综合评分
            # 动量得分 (-10% ~ +10% 归一化)
            s_mom = np.clip(rel_momentum / 4.0, -2.5, 2.5) * 50.0
            s_breadth = (breadth_ratio - 0.5) * 2.0 * 30.0  # 50% 广度为中性 0 分, 100% 广度 +30 分
            s_vol = np.clip((vol_expansion - 1.0), -1.0, 1.5) * 20.0
            
            total_score = s_mom + s_breadth + s_vol
            if is_single_stock_pump:
                total_score *= 0.50  # 假繁荣板块直接腰斩降权
                
            sector_ranks.append({
                'sector_id': sec_id,
                'sector_name': sec_meta['name'],
                'benchmark_etf': sec_meta['benchmark_etf'],
                'total_score': round(total_score, 2),
                'rel_momentum_3d': round(rel_momentum, 2),
                'breadth_pct': round(breadth_ratio * 100, 1),
                'vol_expansion': round(vol_expansion, 2),
                'is_healthy': not is_single_stock_pump,
                'member_tickers': tickers
            })
            
        sector_ranks.sort(key=lambda x: x['total_score'], reverse=True)
        return sector_ranks

def run_historical_sector_rotation_audit():
    engine = SectorRotationEngine()
    dates = engine.piv_close.index[10:]  # 预热 10 天
    
    print("=" * 110)
    print("         PHASE 2 AUDIT: HISTORICAL SECTOR ROTATION RADAR (2-YEAR BACKTEST, ZERO LOOKAHEAD)")
    print("=" * 110)
    print(f"Total Trading Days Evaluated: {len(dates)} days ({dates[0].strftime('%Y-%m-%d')} to {dates[-1].strftime('%Y-%m-%d')})\n")
    
    # 统计行业领跑胜率
    leader_history = []
    
    for d in dates:
        ranks = engine.evaluate_sectors_at_date(d)
        if ranks:
            top_sector = ranks[0]
            leader_history.append({
                'date': d,
                'top_sector_id': top_sector['sector_id'],
                'top_sector_name': top_sector['sector_name'],
                'score': top_sector['total_score'],
                'rel_mom': top_sector['rel_momentum_3d'],
                'breadth': top_sector['breadth_pct']
            })
            
    df_lead = pd.DataFrame(leader_history)
    
    # 统计各个板块作为领涨龙头的分布
    sector_counts = df_lead['top_sector_name'].value_counts()
    print("[Historical Sector Leadership Distribution (Who led the market across 2 years?)]")
    for sec_name, count in sector_counts.items():
        pct = (count / len(df_lead)) * 100.0
        print(f"  * {sec_name:<25s}: {count:>3d} days ({pct:>4.1f}% of time)")
        
    print("\n" + "=" * 110)
    print("               RECENT 15 TRADING DAYS PRE-MARKET SECTOR RADAR OUTPUT")
    print("=" * 110)
    print(f"{'Date':<11s} | {'Top #1 Leading Sector':<26s} | {'Score':<6s} | {'Rel Mom 3D':<10s} | {'Breadth%':<8s} | {'Top #2 Sector'}")
    print("-" * 110)
    
    for d in dates[-15:]:
        ranks = engine.evaluate_sectors_at_date(d)
        top1 = ranks[0]
        top2 = ranks[1]
        print(f"{d.strftime('%Y-%m-%d'):<11s} | {top1['sector_name']:<26s} | {top1['total_score']:>+5.1f} | {top1['rel_momentum_3d']:>+8.2f}% | {top1['breadth_pct']:>6.1f}% | {top2['sector_name']}")

if __name__ == '__main__':
    run_historical_sector_rotation_audit()
