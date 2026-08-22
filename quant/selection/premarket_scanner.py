# -*- coding: utf-8 -*-
"""
盘前异动与隔夜跳空扫描器 (Premarket Gap & Volume Scanner)
======================================================
运行时刻: 美股开盘前 31 分钟 (夏令时 12:59 UTC / 冬令时 13:59 UTC)
核心特征:
1. 隔夜跳空幅度 (Overnight Gap %): (P_13:00 - Close_yesterday) / Close_yesterday
2. 盘前放量倍率 (Premarket Volume Surge): 00:00~13:00 成交量 / 过去 5 天同时间段均量
3. 均线顺势基准: P_13:00 > 昨日 EMA20
4. 波动率健康区间: 1.5% <= ATR% <= 9.5%   (P# 修复 (2026-08-22 回炉): 门控上界文档与 stock_ranker 代码门控 9.5 对齐)
"""

import pandas as pd
import numpy as np
from datetime import timedelta

class PremarketScanner:
    @staticmethod
    def scan_symbol(df_sym, cur_date, scan_cutoff_utc):
        """
        在指定开盘前时刻扫描单只标的的盘前异动状态 (严格零前视)
        """
        df_hist = df_sym[df_sym['ts'] <= scan_cutoff_utc]
        if len(df_hist) < 48:
            return None
            
        df_yesterday = df_hist[df_hist['ts'].dt.date < cur_date]
        if len(df_yesterday) < 24:
            return None
            
        prev_close = df_yesterday['close'].iloc[-1]
        ema20_yesterday = df_yesterday['close'].ewm(span=20).mean().iloc[-1]
        
        df_today_pre = df_hist[df_hist['ts'].dt.date == cur_date]
        if df_today_pre.empty:
            return None
            
        cur_price = df_today_pre['close'].iloc[-1]
        pre_volume = df_today_pre['volume'].sum()
        
        # 过去 5 天 00:00 - 13:00 UTC 的基准成交量
        past_days = [cur_date - timedelta(days=i) for i in range(1, 8)]
        past_pre_vols = []
        for p_day in past_days:
            df_p = df_hist[df_hist['ts'].dt.date == p_day]
            if not df_p.empty:
                past_pre_vols.append(df_p[df_p['ts'].dt.hour <= 13]['volume'].sum())
                
        baseline_vol = float(np.mean(past_pre_vols)) if len(past_pre_vols) else 1.0
        vol_surge = float(pre_volume / (baseline_vol + 1e-8))
        
        gap_pct = float((cur_price / prev_close - 1.0) * 100.0)
        is_above_ema20 = bool(cur_price > ema20_yesterday)
        trend_dist_pct = float((cur_price / ema20_yesterday - 1.0) * 100.0)
        
        # P# 修复 (2026-08-22 回炉): 原 rolling(20) 施于 1H 序列只是 20 小时而非 20 日 — 先重采样日线 (open=first/high=max/low=min/close=last) 再算 TR
        df_1d = df_yesterday.set_index('ts').resample('1D').agg(
            {'open': 'first', 'high': 'max', 'low': 'min', 'close': 'last'}).dropna()
        h = df_1d['high']
        l = df_1d['low']
        c = df_1d['close']
        tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
        # P# 修复 (2026-08-22 回炉): 分母改为最近一根日线的 prev_close (即日线 close.shift(1) 末值)
        atr_pct = float((tr.rolling(20).mean().iloc[-1] / c.shift(1).iloc[-1]) * 100.0)
        
        return {
            'cur_price': cur_price,
            'prev_close': prev_close,
            'gap_pct': round(gap_pct, 2),
            'vol_surge': round(vol_surge, 2),
            'is_above_ema20': is_above_ema20,
            'trend_dist_pct': round(trend_dist_pct, 2),
            'atr_pct': round(atr_pct, 2)
        }
