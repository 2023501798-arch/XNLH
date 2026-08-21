"""
Momentum Selector — 基于历史正期望次数的选股引擎
=====================================================

核心发现 (2026-08-21):
  单期 FinalScore 排序选 Top 5 = -23% PnL (跟随机一样)
  跨期正期望次数 × 平均 Exp 排序选 Top 5 = +563% PnL (事前验证, 14/16 期盈利)

原理:
  不是选"当前分数最高的", 而是选"历史上反复证明能赚钱的"。
  一个标的如果 11/13 次评估都是正期望, 这不是运气, 是结构性优势。

选股逻辑:
  1. 用截至 T 日的所有历史评估数据
  2. 统计每个标的的正期望次数和平均 Exp
  3. 排序键 = 正期望次数 × 平均 Exp (乘积)
  4. 新标的需要至少 min_evals 次评估才能入选
  5. 取 Top N 作为生产池

与旧 FinalScore 排序的区别:
  - FinalScore = 单期快照, 每周变化大, 不稳定 (16 期涉及 40 个不同标的)
  - MomentumScore = 累积表现, 趋于收敛 (16 期收敛到 SOXL/NBIS/WDC/USAR/SNDK)
"""
from datetime import datetime, timezone
from typing import Optional, List
from collections import defaultdict
from .db import get_conn, get_latest_scores, get_score_history
from .config import ROTATION


def compute_momentum_score(symbol: str, eval_date: str = None) -> dict:
    """计算单个标的的动量得分

    返回:
        {
            'symbol': str,
            'n_evals': int,         # 总评估次数
            'n_positive': int,      # 正期望次数
            'n_negative': int,      # 负期望次数
            'positive_rate': float, # 正期望率
            'avg_expectancy': float,# 平均期望值
            'momentum_score': float,# 正期望次数 × 平均 Exp (排序键)
            'recent_expectancy': float, # 最近一次期望值
            'lifecycle': str,       # 当前生命周期
            'qualified': bool,     # 是否达到入选门槛
        }
    """
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    # 从 asset_scores 表读历史数据
    conn = get_conn()
    rows = conn.execute('''
        SELECT symbol, eval_date, expectancy_30d, lifecycle, final_score, quality_score
        FROM asset_scores
        WHERE symbol=? AND eval_date < ?
        ORDER BY eval_date
    ''', (symbol, eval_date)).fetchall()
    conn.close()

    if not rows:
        return {
            'symbol': symbol,
            'n_evals': 0,
            'n_positive': 0,
            'n_negative': 0,
            'positive_rate': 0.0,
            'avg_expectancy': 0.0,
            'momentum_score': 0.0,
            'recent_expectancy': 0.0,
            'lifecycle': 'NEW',
            'qualified': False,
        }

    exps = [float(r['expectancy_30d']) for r in rows if r['expectancy_30d'] is not None]
    n_evals = len(exps)
    n_positive = sum(1 for e in exps if e > 0)
    n_negative = sum(1 for e in exps if e < 0)
    avg_exp = sum(exps) / n_evals if n_evals > 0 else 0.0
    recent_exp = exps[-1] if exps else 0.0

    # 最近一次的 lifecycle
    latest_row = rows[-1]
    lifecycle = latest_row['lifecycle'] if latest_row['lifecycle'] else 'NEW'

    # 动量得分 = 正期望次数 × 平均 Exp
    # 当 avg_exp < 0 时乘积为负, 会在排序中排到正值后面
    # 这是预期行为: 负期望标的 = 总体亏损 = 不应该被选中
    # 样本量不足的高 avg_exp 标的由 min_evals 门槛过滤
    momentum_score = n_positive * avg_exp

    # 入选门槛: 至少 min_evals 次评估
    min_evals = ROTATION.get('momentum_min_evals', 2)
    qualified = n_evals >= min_evals

    return {
        'symbol': symbol,
        'n_evals': n_evals,
        'n_positive': n_positive,
        'n_negative': n_negative,
        'positive_rate': n_positive / n_evals if n_evals > 0 else 0.0,
        'avg_expectancy': round(avg_exp, 4),
        'momentum_score': round(momentum_score, 4),
        'recent_expectancy': round(recent_exp, 4),
        'lifecycle': lifecycle,
        'qualified': qualified,
    }


def select_production_pool(eval_date: str = None, pool_size: int = None) -> List[dict]:
    """选股主函数: 用历史正期望次数排序, 选 Top N 作为生产池

    Args:
        eval_date: 评估日期 (默认今天)
        pool_size: 生产池大小 (默认 config 中的 production_pool_size)

    Returns:
        List[dict]: 排序后的生产池候选列表
    """
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    if pool_size is None:
        pool_size = ROTATION.get('production_pool_size', 5)

    # 读取截至 eval_date 的所有评分
    conn = get_conn()
    all_symbols = conn.execute('''
        SELECT DISTINCT symbol FROM asset_scores WHERE eval_date < ?
    ''', (eval_date,)).fetchall()
    conn.close()

    scores = []
    for row in all_symbols:
        sym = row['symbol']
        ms = compute_momentum_score(sym, eval_date)
        if ms['qualified']:
            # Lifecycle 门禁: 只有 RISING/MATURE/EMERGING 可以进生产池
            # NEW 只进 Shadow, DECAYING/WEAK/QUARANTINE 不允许进生产
            if ms['lifecycle'] not in ('RISING', 'MATURE', 'EMERGING'):
                continue
            scores.append(ms)

    # 按动量得分降序排序
    # n_positive × avg_exp: 正期望次数多 + 平均期望正 = 反复证明能赚钱
    scores.sort(key=lambda x: -x['momentum_score'])

    # 取 Top N
    return scores[:pool_size]


def select_shadow_pool(eval_date: str = None, pool_size: int = None) -> List[dict]:
    """选 Shadow 池: 包括评估次数不足的新标的

    Shadow 池用于积累数据, 不直接交易。
    新标的 (n_evals < min_evals) 在这里积累评估次数。
    """
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    if pool_size is None:
        pool_size = ROTATION.get('shadow_pool_size', 10)

    conn = get_conn()
    all_symbols = conn.execute('''
        SELECT DISTINCT symbol FROM asset_scores WHERE eval_date < ?
    ''', (eval_date,)).fetchall()
    conn.close()

    scores = []
    for row in all_symbols:
        sym = row['symbol']
        ms = compute_momentum_score(sym, eval_date)
        if not ms['qualified'] and ms['n_evals'] > 0:
            scores.append(ms)

    # 按评估次数降序 (越多次越接近可入选)
    scores.sort(key=lambda x: -x['n_evals'])

    return scores[:pool_size]


def run_momentum_selection(eval_date: str = None, pool_size: int = 5) -> dict:
    """执行完整的动量选股流程

    Returns:
        {
            'eval_date': str,
            'production_pool': list,
            'shadow_pool': list,
            'all_candidates': int,
        }
    """
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    prod_pool = select_production_pool(eval_date, pool_size)
    shadow_pool = select_shadow_pool(eval_date)

    # 打印结果
    print(f"\n{'=' * 90}")
    print(f"  Momentum Selector — 动量选股 ({eval_date})")
    print(f"{'=' * 90}")

    print(f"\n  Production Pool ({len(prod_pool)} 标的):")
    print(f"  {'#':>3}  {'标的':14s} {'正次':>4} {'总次':>4} {'正率':>6} {'平均Exp':>9} {'动量分':>8} {'LC':10s}")
    print("-" * 80)
    for i, s in enumerate(prod_pool, 1):
        print(f"  {i:3d}  {s['symbol']:14s} {s['n_positive']:4d} {s['n_evals']:4d} "
              f"{s['positive_rate']:5.0%} {s['avg_expectancy']:+.3f}% "
              f"{s['momentum_score']:+7.2f} {s['lifecycle']:10s}")

    if shadow_pool:
        print(f"\n  Shadow Pool ({len(shadow_pool)} 标的, 积累数据中):")
        for i, s in enumerate(shadow_pool[:5], 1):
            print(f"  {i:3d}  {s['symbol']:14s} evals={s['n_evals']:2d} "
                  f"Exp={s['recent_expectancy']:+.2f}% LC={s['lifecycle']}")

    # 统计
    if prod_pool:
        total_momentum = sum(s['momentum_score'] for s in prod_pool)
        avg_pos_rate = sum(s['positive_rate'] for s in prod_pool) / len(prod_pool)
        print(f"\n  汇总:")
        print(f"    总动量分: {total_momentum:+.2f}")
        print(f"    平均正期望率: {avg_pos_rate:.1%}")

    return {
        'eval_date': eval_date,
        'production_pool': prod_pool,
        'shadow_pool': shadow_pool,
        'all_candidates': len(prod_pool) + len(shadow_pool),
    }


if __name__ == '__main__':
    result = run_momentum_selection()
