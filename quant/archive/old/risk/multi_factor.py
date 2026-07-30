"""
多因子组合框架

将多个独立 alpha 信号组合成一个统一信号。
支持:
- 等权组合
- IC 加权组合
- 信号冲突处理

用法:
    from risk.multi_factor import MultiFactorCombiner
    combiner = MultiFactorCombiner()
    combiner.add('ret_6h', signal=1, ic=0.043, weight=None)
    combiner.add('trend_20_100', signal=1, ic=0.208)
    combined = combiner.combine()
"""

import numpy as np
from typing import Dict, List, Optional
from dataclasses import dataclass


@dataclass
class FactorSignal:
    """单个因子的信号"""
    name: str
    signal: int          # 1=做多, -1=做空, 0=无信号
    ic: float = 0.0      # IC 值 (用于加权)
    weight: float = 0.0  # 最终权重
    confidence: float = 0.0


class MultiFactorCombiner:
    """多因子信号组合器"""

    def __init__(self, mode: str = 'ic_weighted', min_agreement: float = 0.5):
        """
        Args:
            mode: 'equal' (等权) / 'ic_weighted' (IC加权)
            min_agreement: 最低一致度 (0.5 = 至少一半因子同方向)
        """
        self.mode = mode
        self.min_agreement = min_agreement
        self.factors: List[FactorSignal] = []

    def add(self, name: str, signal: int, ic: float = 0.0,
            weight: float = None):
        """添加一个因子信号"""
        self.factors.append(FactorSignal(
            name=name,
            signal=signal,
            ic=abs(ic) if ic else 0,
            weight=weight if weight else 0,
        ))

    def combine(self) -> Dict:
        """
        组合所有因子信号

        Returns:
            dict: direction, confidence, agreement, details
        """
        if not self.factors:
            return {'direction': 0, 'confidence': 0, 'agreement': 0}

        # 过滤有信号的因子
        active = [f for f in self.factors if f.signal != 0]
        if not active:
            return {'direction': 0, 'confidence': 0, 'agreement': 0, 'active': 0}

        # 计算权重
        if self.mode == 'equal':
            for f in active:
                f.weight = 1.0 / len(active)
        elif self.mode == 'ic_weighted':
            total_ic = sum(f.ic for f in active)
            if total_ic > 0:
                for f in active:
                    f.weight = f.ic / total_ic
            else:
                for f in active:
                    f.weight = 1.0 / len(active)

        # 加权信号
        weighted_signal = sum(f.signal * f.weight for f in active)

        # 一致度 (同方向的因子占比)
        positive = sum(1 for f in active if f.signal > 0)
        negative = sum(1 for f in active if f.signal < 0)
        agreement = max(positive, negative) / len(active)

        # 方向
        if weighted_signal > 0:
            direction = 1
        elif weighted_signal < 0:
            direction = -1
        else:
            direction = 0

        # 信心度 = 一致度 * |加权信号|
        confidence = agreement * abs(weighted_signal)

        # 一致度检查
        if agreement < self.min_agreement:
            direction = 0  # 不够一致，不开仓

        return {
            'direction': direction,
            'confidence': round(confidence, 4),
            'agreement': round(agreement, 4),
            'weighted_signal': round(weighted_signal, 4),
            'active_factors': len(active),
            'total_factors': len(self.factors),
            'details': [
                {'name': f.name, 'signal': f.signal, 'weight': round(f.weight, 3)}
                for f in active
            ],
        }

    def reset(self):
        """清空信号"""
        self.factors = []


class FactorPortfolio:
    """因子组合管理"""

    def __init__(self):
        self.factors = {}  # name -> {'ic': float, 'weight': float, 'active': bool}

    def register(self, name: str, ic: float, weight: float = None):
        """注册一个因子"""
        self.factors[name] = {
            'ic': abs(ic),
            'weight': weight if weight else abs(ic),
            'active': True,
        }

    def get_weights(self) -> Dict[str, float]:
        """获取所有活跃因子的归一化权重"""
        active = {k: v for k, v in self.factors.items() if v['active']}
        if not active:
            return {}

        total = sum(v['weight'] for v in active.values())
        if total == 0:
            n = len(active)
            return {k: 1/n for k in active}

        return {k: v['weight'] / total for k, v in active.items()}

    def deactivate(self, name: str):
        """停用一个因子"""
        if name in self.factors:
            self.factors[name]['active'] = False

    def activate(self, name: str):
        """启用一个因子"""
        if name in self.factors:
            self.factors[name]['active'] = True

    def summary(self) -> str:
        """打印因子组合摘要"""
        weights = self.get_weights()
        lines = ['Factor Portfolio:']
        for name, w in sorted(weights.items(), key=lambda x: -x[1]):
            f = self.factors[name]
            status = 'ACTIVE' if f['active'] else 'INACTIVE'
            lines.append(f'  {name}: weight={w:.3f}, IC={f["ic"]:.4f} [{status}]')
        return '\n'.join(lines)
