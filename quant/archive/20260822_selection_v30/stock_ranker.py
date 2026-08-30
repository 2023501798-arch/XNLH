# -*- coding: utf-8 -*-
"""
个股多因子综合排序器 (Stock Ranker)
==================================
计算维度:
1. 相对强度持续性 (RS Persistence): 5D 跑赢 QQQ 的稳定性
2. ATR 区间门控: 1.5% <= ATR% <= 9.5% 满分, 低波淘汰, 极端噪点降权   (P# 修复 (2026-08-22 回炉): 上界文档与下方代码 atr > 9.5 对齐)
3. 盘前跳空与放量催化: 隔夜跳空 (40%) + 盘前放量 (40%) + 均线发散 (20%)
"""

import numpy as np
import pandas as pd

class StockRanker:
    @staticmethod
    def score_candidate(premarket_info, rs_excess_5d=0.0):
        """
        根据盘前指标与相对强度计算个股综合得分
        """
        gap = premarket_info['gap_pct']
        vol_s = premarket_info['vol_surge']
        trend_d = premarket_info['trend_dist_pct']
        atr = premarket_info['atr_pct']

        # Wave 2.2 修复: NaN 参与比较恒为 False 会静默通过全部门控 — 一票否决
        import math
        if any(isinstance(v, float) and math.isnan(v)
               for v in (gap, vol_s, trend_d, atr)):
            return 0.0

        # 1. 门控过滤
        if atr < 1.5 or atr > 9.5:
            return 0.0
        if not premarket_info['is_above_ema20']:
            return 0.0
        if gap < 0.2:
            return 0.0
            
        # 2. 综合打分
        s_gap = gap * 0.35
        s_vol = min(vol_s, 4.0) * 0.35 * 2.5
        s_trend = np.clip(trend_d, -2.0, 5.0) * 0.15
        s_rs = np.clip(rs_excess_5d, -3.0, 5.0) * 0.15
        
        total_score = s_gap + s_vol + s_trend + s_rs
        return round(float(total_score), 2)
