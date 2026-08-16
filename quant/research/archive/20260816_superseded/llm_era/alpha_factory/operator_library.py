"""
Operator Library — 30 个 DSL 算子
===================================
所有表达式的基础构建块。

类别:
- 算术: +, -, *, /
- 时序: delay, delta, ts_rank, decay
- 滚动: rolling_mean, rolling_std, rolling_max, rolling_min, rolling_sum
- 截面: rank, zscore, clip
- 变换: log, sign, abs, square, sqrt
- 交互: corr, cov
"""
import numpy as np
import pandas as pd
from scipy import stats


# ============================================================
# 算术算子
# ============================================================

def add(x, y):
    return x + y

def sub(x, y):
    return x - y

def mul(x, y):
    return x * y

def div(x, y):
    return x / (y + 1e-10)


# ============================================================
# 时序算子
# ============================================================

def delay(x, w):
    """滞后 w 期。"""
    return x.shift(w)

def delta(x, w):
    """w 期变化。"""
    return x.diff(w)

def ts_rank(x, w):
    """时序排名 (过去 w 期)。"""
    return x.rolling(w).apply(lambda s: stats.rankdata(s)[-1] / len(s), raw=True)

def decay_linear(x, w):
    """线性衰减加权。"""
    weights = np.arange(1, w + 1, dtype=float)
    weights /= weights.sum()
    return x.rolling(w).apply(lambda s: np.dot(s[-len(weights):], weights[-len(s):]), raw=True)


# ============================================================
# 滚动算子
# ============================================================

def rolling_mean(x, w):
    return x.rolling(w).mean()

def rolling_std(x, w):
    return x.rolling(w).std()

def rolling_max(x, w):
    return x.rolling(w).max()

def rolling_min(x, w):
    return x.rolling(w).min()

def rolling_sum(x, w):
    return x.rolling(w).sum()

def rolling_rank(x, w):
    """滚动窗口内的排名位置。"""
    return x.rolling(w).apply(lambda s: stats.rankdata(s)[-1] / len(s), raw=True)


# ============================================================
# 截面算子 (单资产时序版本)
# ============================================================

def rank(x):
    """排名 (0-1)。"""
    return x.rank(pct=True)

def zscore(x, w=60):
    """Z-score 标准化。"""
    mean = x.rolling(w).mean()
    std = x.rolling(w).std()
    return (x - mean) / (std + 1e-10)

def clip(x, lower=-3, upper=3):
    """截断极端值。"""
    return x.clip(lower, upper)


# ============================================================
# 变换算子
# ============================================================

def log(x):
    return np.log(x.clip(lower=1e-10))

def sign(x):
    return np.sign(x)

def abs_(x):
    return x.abs()

def square(x):
    return x ** 2

def sqrt_(x):
    return x.abs().apply(np.sqrt)


# ============================================================
# 交互算子
# ============================================================

def corr(x, y, w):
    """滚动相关性。"""
    return x.rolling(w).corr(y)

def cov(x, y, w):
    """滚动协方差。"""
    return x.rolling(w).cov(y)


def neg(x):
    return -x

def max_2(x, y):
    return np.maximum(x, y)

def min_2(x, y):
    return np.minimum(x, y)


# ============================================================
# 算子注册表
# ============================================================

OPERATORS = {
    # 算术 (binary)
    'add': {'fn': add, 'arity': 2, 'category': 'arithmetic'},
    'sub': {'fn': sub, 'arity': 2, 'category': 'arithmetic'},
    'mul': {'fn': mul, 'arity': 2, 'category': 'arithmetic'},
    'div': {'fn': div, 'arity': 2, 'category': 'arithmetic'},
    'max': {'fn': max_2, 'arity': 2, 'category': 'arithmetic'},
    'min': {'fn': min_2, 'arity': 2, 'category': 'arithmetic'},

    # 时序 (unary + window)
    'delay': {'fn': delay, 'arity': 1, 'category': 'temporal', 'has_window': True},
    'delta': {'fn': delta, 'arity': 1, 'category': 'temporal', 'has_window': True},
    'ts_rank': {'fn': ts_rank, 'arity': 1, 'category': 'temporal', 'has_window': True},
    'decay': {'fn': decay_linear, 'arity': 1, 'category': 'temporal', 'has_window': True},
    'decay_linear': {'fn': decay_linear, 'arity': 1, 'category': 'temporal', 'has_window': True},

    # 滚动 (unary + window)
    'rmean': {'fn': rolling_mean, 'arity': 1, 'category': 'rolling', 'has_window': True},
    'rstd': {'fn': rolling_std, 'arity': 1, 'category': 'rolling', 'has_window': True},
    'rmax': {'fn': rolling_max, 'arity': 1, 'category': 'rolling', 'has_window': True},
    'rmin': {'fn': rolling_min, 'arity': 1, 'category': 'rolling', 'has_window': True},
    'rsum': {'fn': rolling_sum, 'arity': 1, 'category': 'rolling', 'has_window': True},
    'rrank': {'fn': rolling_rank, 'arity': 1, 'category': 'rolling', 'has_window': True},

    # 截面 (unary)
    'rank': {'fn': rank, 'arity': 1, 'category': 'cross_sectional'},
    'zscore': {'fn': zscore, 'arity': 1, 'category': 'cross_sectional', 'has_window': True},
    'clip': {'fn': clip, 'arity': 1, 'category': 'cross_sectional'},

    # 变换 (unary)
    'neg': {'fn': neg, 'arity': 1, 'category': 'transform'},
    'log': {'fn': log, 'arity': 1, 'category': 'transform'},
    'sign': {'fn': sign, 'arity': 1, 'category': 'transform'},
    'abs': {'fn': abs_, 'arity': 1, 'category': 'transform'},
    'square': {'fn': square, 'arity': 1, 'category': 'transform'},
    'sqrt': {'fn': sqrt_, 'arity': 1, 'category': 'transform'},

    # 交互 (binary + window)
    'corr': {'fn': corr, 'arity': 2, 'category': 'interaction', 'has_window': True},
    'cov': {'fn': cov, 'arity': 2, 'category': 'interaction', 'has_window': True},
}

WINDOWS = [3, 6, 12, 24, 48]

def get_unary_operators():
    """获取所有一元算子。"""
    return [name for name, op in OPERATORS.items() if op['arity'] == 1]

def get_binary_operators():
    """获取所有二元算子。"""
    return [name for name, op in OPERATORS.items() if op['arity'] == 2]

def get_windowed_operators():
    """获取所有带窗口的算子。"""
    return [name for name, op in OPERATORS.items() if op.get('has_window')]
