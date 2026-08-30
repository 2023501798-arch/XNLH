# -*- coding: utf-8 -*-
"""
动态仓位配置器 (Position Sizer - 激进 5 槽位满仓版)
=============================================================================
当前生产锁定方案:
1. 激进阶梯配置 ('aggressive_stepped' - 用户指定生产实盘标准):
   - Top 1: 40% NAV
   - Top 2: 30% NAV
   - Top 3: 20% NAV
   - 最大持仓 5 槽位 (max_slots = 5)，资金利用率打满 90%~100%，充分释放大牛股进攻爆发力！
2. 保守阶梯配置 ('conservative_stepped'):
   - Top 1: 30%, Top 2: 25%, Top 3: 20% (留 25% 现金垫)
3. 逆波动率风险平价 ('risk_parity'):
   - 单笔固定承受 1.2% NAV 风险，高波减仓低波加仓
"""

from typing import List, Dict, Any
import numpy as np

class PositionSizer:
    @staticmethod
    def calculate_weights(candidates: List[Dict[str, Any]], 
                          mode: str = 'aggressive_stepped',
                          max_slots: int = 5,
                          leverage: float = 1.0) -> List[Dict[str, Any]]:
        """
        计算每只入选股票分配的资金占总净值 NAV 的比例 (Target Weight)
        
        :param candidates: 包含 {'symbol', 'score', 'atr_pct'} 的排好序的候选列表
        :param mode: 'aggressive_stepped' (默认), 'conservative_stepped', 'risk_parity', 'equal'
        :param max_slots: 最大同时持仓槽位数 (默认 5)
        :param leverage: 杠杆乘数 (默认 1.0)
        :return: 增加 'weight' 字段的候选列表
        """
        if not candidates:
            return []
            
        n = min(len(candidates), max_slots)
        cands = [dict(c) for c in candidates[:n]]
        
        if mode == 'aggressive_stepped':
            # 激进阶梯 5 槽位: Top1 40%, Top2 30%, Top3 20%, Top4 5%, Top5 5%
            ladder = [0.40, 0.30, 0.20, 0.05, 0.05][:n]
            for item, l_w in zip(cands, ladder):
                item['weight'] = round(l_w * leverage, 4)
                
        elif mode == 'conservative_stepped':
            # 保守阶梯: Top1 30%, Top2 25%, Top3 20%
            ladder = [0.30, 0.25, 0.20, 0.10, 0.10][:n]
            for item, l_w in zip(cands, ladder):
                item['weight'] = round(l_w * leverage, 4)
                
        elif mode == 'risk_parity':
            inv_atrs = [1.0 / max(item.get('atr_pct', 3.0), 1.0) for item in cands]
            tot_inv = sum(inv_atrs)
            target_gross_exposure = 0.95 * leverage
            for item, inv_w in zip(cands, inv_atrs):
                item['weight'] = round((inv_w / tot_inv) * target_gross_exposure, 4)
                
        elif mode == 'equal':
            for item in cands:
                item['weight'] = round((1.0 / max_slots) * leverage, 4)
                
        return cands
