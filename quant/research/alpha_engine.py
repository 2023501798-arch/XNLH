"""
Alpha Expression Engine v1
==========================
自动生成因子表达式，IC 筛选。

DSL:
    rank(x)         - 截面排名
    ts_rank(x, w)   - 时序排名
    delta(x, w)     - 变化
    delay(x, w)     - 滞后
    corr(x, y, w)   - 相关性
    cov(x, y, w)    - 协方差
    decay(x, w)     - 衰减加权
    mean(x, w)      - 均值
    std(x, w)       - 标准差
    min(x, w)       - 最小值
    max(x, w)       - 最大值
    sum(x, w)       - 求和
    log(x)          - 对数
    sign(x)         - 符号
    abs(x)          - 绝对值
    power(x, n)     - 幂次
    rank(x) * rank(y) - 交互

Operands:
    close, open, high, low, vol, ret, vwap
    各种窗口的滚动统计

用法:
    python research/alpha_engine.py
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import duckdb
import pandas as pd
import numpy as np
from scipy import stats
from itertools import combinations, product
from datetime import datetime
from pathlib import Path
import json
import time


DB_PATH = 'D:/XNLH/data/market_data_server.duckdb'
REPORT_DIR = Path('D:/XNLH/quant/reports/alpha_engine')
REPORT_DIR.mkdir(parents=True, exist_ok=True)


# ============================================================
# DSL Operators
# ============================================================

def rank(x):
    """截面排名 (0-1)。"""
    if isinstance(x, pd.DataFrame):
        return x.rank(axis=1, pct=True)
    return x.rank(pct=True)

def ts_rank(x, w):
    """时序排名 (过去w期)。"""
    return x.rolling(w).apply(lambda s: stats.rankdata(s)[-1] / len(s), raw=True)

def delta(x, w):
    """变化。"""
    return x.diff(w)

def delay(x, w):
    """滞后。"""
    return x.shift(w)

def corr(x, y, w):
    """相关性。"""
    return x.rolling(w).corr(y)

def cov(x, y, w):
    """协方差。"""
    return x.rolling(w).cov(y)

def decay(x, w):
    """衰减加权均值。"""
    weights = np.arange(1, w + 1, dtype=float)
    weights /= weights.sum()
    return x.rolling(w).apply(lambda s: np.dot(s, weights[-len(s):]), raw=True)

def sma(x, w):
    """简单移动平均。"""
    return x.rolling(w).mean()

def std(x, w):
    """标准差。"""
    return x.rolling(w).std()

def min_(x, w):
    """最小值。"""
    return x.rolling(w).min()

def max_(x, w):
    """最大值。"""
    return x.rolling(w).max()

def sum_(x, w):
    """求和。"""
    return x.rolling(w).sum()

def log(x):
    """对数。"""
    return np.log(x.clip(lower=1e-10))

def sign(x):
    """符号。"""
    return np.sign(x)

def abs_(x):
    """绝对值。"""
    return x.abs()

def power(x, n):
    """幂次。"""
    return x ** n

def ts_delta_rank(x, w):
    """时序排名变化。"""
    return ts_rank(x, w) - ts_rank(x.shift(w), w)


# ============================================================
# Expression Generator
# ============================================================

class AlphaEngine:
    """Alpha 表达式生成器。"""

    def __init__(self, symbols=None, bar='1H'):
        self.bar = bar
        self.symbols = symbols
        self.data = None
        self.features = {}

    def load_data(self, max_symbols=10):
        """加载数据。"""
        con = duckdb.connect(DB_PATH, read_only=True)

        # 选数据量最多的币
        counts = con.execute(f"""
            SELECT inst_id, COUNT(*) as cnt
            FROM klines WHERE bar='{self.bar}'
            GROUP BY inst_id
            HAVING cnt >= 1000
            ORDER BY cnt DESC
            LIMIT {max_symbols}
        """).fetchdf()

        symbols = counts['inst_id'].tolist()
        placeholders = ','.join([f"'{s}'" for s in symbols])

        df = con.execute(f"""
            SELECT inst_id, ts, open, high, low, close, vol
            FROM klines WHERE bar='{self.bar}' AND inst_id IN ({placeholders})
            ORDER BY inst_id, ts
        """).fetchdf()
        con.close()

        df['ts'] = pd.to_datetime(df['ts'])
        self.data = df
        self.symbols = symbols

        # 计算基础特征
        self._compute_base_features()

        print(f"Loaded {len(df)} rows, {len(symbols)} symbols")
        return self

    def _compute_base_features(self):
        """计算基础特征 (每个币独立)。"""
        parts = []
        for inst, g in self.data.groupby('inst_id'):
            g = g.sort_values('ts').reset_index(drop=True)
            c = g['close']; h = g['high']; lo = g['low']; v = g['vol']; o = g['open']
            ret = c.pct_change(fill_method=None)
            vwap = (h + lo + c) / 3  # 简化 VWAP

            g['ret'] = ret
            g['vwap'] = vwap
            g['range'] = h - lo
            g['body'] = c - o
            g['log_ret'] = np.log(c / c.shift(1))

            parts.append(g)

        self.data = pd.concat(parts, ignore_index=True)

    def generate_expressions(self, n_windows=[3, 6, 12, 24, 48]):
        """生成表达式。"""
        expressions = []

        # 基础操作数
        operands = ['close', 'open', 'high', 'low', 'vol', 'ret', 'vwap', 'range', 'body', 'log_ret']

        # 单操作数 + 窗口
        for op in operands:
            for w in n_windows:
                expressions.append(f"sma({op}, {w})")
                expressions.append(f"std({op}, {w})")
                expressions.append(f"min_({op}, {w})")
                expressions.append(f"max_({op}, {w})")
                expressions.append(f"sum_({op}, {w})")
                expressions.append(f"delta({op}, {w})")
                expressions.append(f"ts_rank({op}, {w})")
                expressions.append(f"decay({op}, {w})")

                # 组合: 当前值 vs 均值
                expressions.append(f"{op} / sma({op}, {w}) - 1")
                expressions.append(f"{op} - sma({op}, {w})")

                # 组合: 变化率
                expressions.append(f"delta({op}, {w}) / (std({op}, {w}) + 1e-10)")

        # 双操作数
        for op1, op2 in combinations(operands, 2):
            for w in [6, 12, 24]:
                expressions.append(f"corr({op1}, {op2}, {w})")
                expressions.append(f"cov({op1}, {op2}, {w})")

        # 变换
        for op in ['close', 'vol', 'ret']:
            expressions.append(f"log({op})")
            expressions.append(f"sign({op})")
            expressions.append(f"abs_({op})")
            expressions.append(f"power({op}, 2)")

        # 交互
        expressions.append("ret * vol")
        expressions.append("ret * range")
        expressions.append("vol / range")
        expressions.append("body / range")

        self.expressions = expressions
        print(f"Generated {len(expressions)} expressions")
        return self

    def evaluate_expression(self, expr_str, df):
        """评估单个表达式。"""
        try:
            # 安全评估
            result = eval(expr_str, {
                'close': df['close'],
                'open': df['open'],
                'high': df['high'],
                'low': df['low'],
                'vol': df['vol'],
                'ret': df['ret'],
                'vwap': df['vwap'],
                'range': df['range'],
                'body': df['body'],
                'log_ret': df['log_ret'],
                'sma': sma,
                'std': std,
                'min_': min_,
                'max_': max_,
                'sum_': sum_,
                'delta': delta,
                'delay': delay,
                'corr': corr,
                'cov': cov,
                'decay': decay,
                'rank': rank,
                'ts_rank': ts_rank,
                'log': log,
                'sign': sign,
                'abs_': abs_,
                'power': power,
                'np': np,
                'pd': pd,
                'stats': stats,
            })
            return result
        except:
            return None

    def scan_single_symbol(self, symbol, forward_periods=[6, 12, 24]):
        """对单个币扫描所有表达式。"""
        df = self.data[self.data['inst_id'] == symbol].copy()
        df = df.sort_values('ts').reset_index(drop=True)

        # 计算 forward returns
        for fw in forward_periods:
            df[f'fwd_{fw}h'] = df['close'].shift(-fw) / df['close'] - 1

        results = []
        for expr_str in self.expressions:
            values = self.evaluate_expression(expr_str, df)
            if values is None:
                continue
            if isinstance(values, pd.DataFrame):
                continue
            if values.isna().sum() > len(values) * 0.5:
                continue

            for fw in forward_periods:
                fw_col = f'fwd_{fw}h'
                valid = pd.DataFrame({'x': values, 'y': df[fw_col]}).dropna()
                if len(valid) < 200:
                    continue

                ic, p = stats.spearmanr(valid['x'], valid['y'])
                if abs(ic) > 0.01:  # 只记录有意义的
                    results.append({
                        'expression': expr_str,
                        'symbol': symbol,
                        'forward': fw,
                        'ic': ic,
                        'p': p,
                        'n': len(valid),
                    })

        return results

    def scan_all(self, forward_periods=[6, 12, 24]):
        """扫描所有币。"""
        all_results = []
        for i, symbol in enumerate(self.symbols):
            print(f"  Scanning {symbol} ({i+1}/{len(self.symbols)})...")
            results = self.scan_single_symbol(symbol, forward_periods)
            all_results.extend(results)

        self.scan_results = pd.DataFrame(all_results)
        return self

    def aggregate_results(self):
        """聚合结果: 跨币种平均 IC。"""
        if not hasattr(self, 'scan_results') or len(self.scan_results) == 0:
            return pd.DataFrame()

        # 按表达式+forward聚合
        agg = self.scan_results.groupby(['expression', 'forward']).agg(
            mean_ic=('ic', 'mean'),
            std_ic=('ic', 'std'),
            mean_p=('p', 'mean'),
            n_symbols=('symbol', 'nunique'),
            n_total=('n', 'sum'),
        ).reset_index()

        # 计算 IR (IC / std)
        agg['ir'] = agg['mean_ic'] / (agg['std_ic'] + 1e-10)

        # 按 |IC| 排序
        agg = agg.sort_values('mean_ic', key=abs, ascending=False)

        self.agg_results = agg
        return agg


def main():
    """主函数。"""
    print("=" * 80)
    print("ALPHA EXPRESSION ENGINE v1")
    print("=" * 80)

    engine = AlphaEngine()

    print("\n1. Loading data...")
    engine.load_data(max_symbols=10)

    print("\n2. Generating expressions...")
    engine.generate_expressions()

    print(f"\n3. Scanning {len(engine.expressions)} expressions across {len(engine.symbols)} symbols...")
    t0 = time.time()
    engine.scan_all()
    elapsed = time.time() - t0
    print(f"   Done in {elapsed:.0f}s")

    print("\n4. Aggregating results...")
    agg = engine.aggregate_results()

    # 打印 top 30
    print("\n" + "=" * 100)
    print("TOP 30 EXPRESSIONS BY |IC|")
    print("=" * 100)
    header = f"{'Expression':<55} {'Fwd':>4} {'IC':>8} {'IR':>6} {'p':>7} {'N':>4}"
    print(header)
    print("-" * 100)

    for _, row in agg.head(30).iterrows():
        sig = '***' if row['mean_p'] < 0.001 else '**' if row['mean_p'] < 0.01 else '*' if row['mean_p'] < 0.05 else ''
        line = f"{row['expression']:<55} {row['forward']:>4} {row['mean_ic']:>8.4f} {row['ir']:>6.2f} {row['mean_p']:>7.4f} {row['n_symbols']:>4} {sig}"
        print(line)

    # 保存报告
    ts = datetime.now().strftime('%Y%m%d_%H%M')
    report_path = REPORT_DIR / f'scan_{ts}.json'
    agg.head(100).to_json(report_path, orient='records', indent=2)
    print(f"\nReport saved to: {report_path}")

    return agg


if __name__ == '__main__':
    main()
