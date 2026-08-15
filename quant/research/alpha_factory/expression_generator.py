"""
Expression Generator — 自动表达式生成器
=========================================
随机生成因子表达式树，支持:
- 叶节点: 基础特征 (close, ret, vol, etc.)
- 一元节点: rank(x), zscore(x, w), rmean(x, w), etc.
- 二元节点: add(x, y), sub(x, y), corr(x, y, w), etc.

表达式用嵌套 dict 表示:
    {'op': 'rank', 'args': [{'feature': 'ret_6h'}]}
    {'op': 'rmean', 'args': [{'op': 'rank', 'args': [{'feature': 'ret_6h'}]}], 'window': 12}
"""
import random
import numpy as np
from typing import List, Dict, Any, Optional


# ============================================================
# 基础特征
# ============================================================

BASE_FEATURES = [
    'close', 'open', 'high', 'low', 'vol',
    'ret', 'vwap', 'range', 'body',
    'log_ret', 'upper_wick', 'lower_wick',
]

DERIVED_FEATURES = []
for w in [3, 6, 12, 24, 48]:
    DERIVED_FEATURES.extend([
        f'ret_{w}', f'vol_{w}', f'vratio_{w}',
        f'dd_{w}', f'gain_{w}', f'green_{w}', f'range_ratio_{w}',
    ])
DERIVED_FEATURES.extend([
    'rsi', 'ema10_dist', 'ema20_dist', 'ema50_dist',
    'vol_z', 'body_ratio', 'streak',
    'mom_3_12', 'mom_6_24', 'range_pos_20', 'range_pos_50',
])

ALL_FEATURES = BASE_FEATURES + DERIVED_FEATURES


# ============================================================
# 算子定义
# ============================================================

UNARY_OPS = [
    ('rank', False),
    ('log', False),
    ('sign', False),
    ('abs', False),
    ('square', False),
    ('sqrt', False),
    ('delay', True),   # needs window
    ('delta', True),
    # ('ts_rank', True),   # slow: rolling.apply
    # ('decay', True),      # slow: python for loop
    ('rmean', True),
    ('rstd', True),
    ('rmax', True),
    ('rmin', True),
    ('rsum', True),
    # ('rrank', True),      # slow: rolling.apply
    ('zscore', True),
    ('clip', False),
]

BINARY_OPS = [
    ('add', False),
    ('sub', False),
    ('mul', False),
    ('div', False),
    # ('corr', True),   # slow: python for loop
    # ('cov', True),    # slow: python for loop
]

WINDOWS = [3, 6, 12, 24, 48]


# ============================================================
# 表达式生成
# ============================================================

class ExpressionGenerator:
    """随机表达式生成器。"""

    def __init__(self, max_depth=3, features=None):
        self.max_depth = max_depth
        self.features = features or ALL_FEATURES

    def generate(self, depth=0) -> Dict:
        """生成随机表达式树。"""
        if depth >= self.max_depth:
            # 叶节点: 随机选择基础特征
            return {'feature': random.choice(self.features)}

        # 随机选择: 叶节点 / 一元 / 二元
        r = random.random()
        if r < 0.2:
            # 叶节点
            return {'feature': random.choice(self.features)}
        elif r < 0.7:
            # 一元算子
            op, has_window = random.choice(UNARY_OPS)
            expr = {
                'op': op,
                'args': [self.generate(depth + 1)],
            }
            if has_window:
                expr['window'] = random.choice(WINDOWS)
            return expr
        else:
            # 二元算子
            op, has_window = random.choice(BINARY_OPS)
            expr = {
                'op': op,
                'args': [self.generate(depth + 1), self.generate(depth + 1)],
            }
            if has_window:
                expr['window'] = random.choice(WINDOWS)
            return expr

    def generate_batch(self, n=1000) -> List[Dict]:
        """批量生成表达式。"""
        expressions = []
        for _ in range(n):
            expr = self.generate()
            expressions.append(expr)
        return expressions


# ============================================================
# 表达式求值
# ============================================================

from .operator_library import OPERATORS

class ExpressionEvaluator:
    """表达式求值器。"""

    def __init__(self, data: 'pd.DataFrame'):
        self.data = data
        self._cache = {}

    def evaluate(self, expr: Dict) -> 'pd.Series':
        """求值表达式树。"""
        # 叶节点
        if 'feature' in expr:
            feat = expr['feature']
            if feat in self.data.columns:
                return self.data[feat]
            else:
                raise ValueError(f"Unknown feature: {feat}")

        # 算子节点
        op_name = expr['op']
        args = expr['args']
        window = expr.get('window')

        if op_name not in OPERATORS:
            raise ValueError(f"Unknown operator: {op_name}")

        op = OPERATORS[op_name]
        fn = op['fn']

        # 递归求值参数
        evaluated_args = [self.evaluate(a) for a in args]

        # 调用算子
        if window is not None:
            result = fn(*evaluated_args, window)
        else:
            result = fn(*evaluated_args)

        return result


# ============================================================
# 表达式序列化
# ============================================================

def expr_to_str(expr: Any) -> str:
    """将表达式树转为字符串。"""
    if isinstance(expr, (int, float, str)):
        return str(expr)
    if not isinstance(expr, dict):
        return str(expr)

    if 'feature' in expr:
        return str(expr['feature'])

    op = expr.get('op', 'unknown')
    args = expr.get('args', [])
    window = expr.get('window')

    arg_strs = [expr_to_str(a) for a in args]

    if window is not None:
        return f"{op}({', '.join(arg_strs)}, {window})"
    else:
        return f"{op}({', '.join(arg_strs)})"


def expr_complexity(expr: Dict) -> int:
    """计算表达式复杂度（节点数）。"""
    if 'feature' in expr:
        return 1

    total = 1
    for arg in expr['args']:
        total += expr_complexity(arg)
    return total


# ============================================================
# 测试
# ============================================================

if __name__ == '__main__':
    gen = ExpressionGenerator(max_depth=3)

    print("Generated 10 expressions:")
    for i in range(10):
        expr = gen.generate()
        print(f"  {i+1}. {expr_to_str(expr)} (complexity={expr_complexity(expr)})")
