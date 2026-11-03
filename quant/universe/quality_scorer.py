"""
Asset Quality Scorer v2 — 二维评分体系
=======================================
1. Quality Score (Q): 0~100, 评估"这个标的现在到底好不好"
2. Quality Trend (G): slope(Q_{t-k:t}), 评估"正在变好还是变坏"
3. Lifecycle State: Q × G 二维分类

Lifecycle:
  EMERGING  — 中分 + 强正趋势 (从下往上, 开始改善)
  RISING    — 中高分 + 正趋势 (最值得关注 ⭐)
  MATURE    — 高分 + 平坦 (已经很强, 进入成熟)
  DECAYING  — 高/中高分 + 负趋势 (从上往下, 正在衰退)
  WEAK      — 低分 + 负趋势 (淘汰)

核心理念: 不选"当前最强"，选"处在最有利生命周期位置"的。
"""
import numpy as np
from typing import Optional, List
from datetime import datetime, timezone

from .models import AssetQualityScore, RollingEval
from .config import (
    SCORE_WEIGHTS, SCORE_RANGES,
    TREND_LOOKBACK, TREND_THRESHOLDS,
    LIFECYCLE_THRESHOLDS,
    CONFIDENCE,
)
from .db import (
    get_latest_eval, save_quality_score, get_all_symbols,
    get_latest_scores, get_score_history, get_conn,
)


def _normalize(value: float, low: float, high: float) -> float:
    """将值映射到 0~100"""
    if high == low:
        return 50.0
    norm = (value - low) / (high - low) * 100
    return max(0.0, min(100.0, norm))


def _calc_stability(evals: list) -> float:
    """计算 30/60/90D 一致度"""
    if len(evals) < 3:
        return 0.0

    pfs = [e['pf'] for e in evals]
    exps = [e['expectancy'] for e in evals]

    pf_above = sum(1 for p in pfs if p > 1.0)
    pf_below = sum(1 for p in pfs if p < 1.0)
    dir_consistency = max(pf_above, pf_below) / len(pfs)

    pf_mean = np.mean(pfs)
    pf_std = np.std(pfs)
    cv = pf_std / pf_mean if pf_mean != 0 else 1.0
    numerical_stability = max(0, 1 - cv)

    exp_positive = sum(1 for e in exps if e > 0)
    exp_negative = sum(1 for e in exps if e < 0)
    exp_consistency = max(exp_positive, exp_negative) / len(exps)

    stability = 0.4 * dir_consistency + 0.3 * numerical_stability + 0.3 * exp_consistency
    return float(stability)


def _calc_correlation(symbol: str, production_symbols: list) -> float:
    """计算与当前生产组合的相关性 (0=独立, 1=完全重复)"""
    if not production_symbols:
        return 0.0

    import sqlite3, os
    import pandas as pd
    from .config import _STOCK_PERP_DB_PATH

    if not os.path.exists(_STOCK_PERP_DB_PATH):
        return 0.0

    conn = sqlite3.connect(_STOCK_PERP_DB_PATH)
    cursor = conn.cursor()
    tables = [r[0] for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]

    from quant.hl.symbols import get_symbol_resolver
    resolver = get_symbol_resolver()

    def _get_sym_rows(s):
        hl_s = resolver.to_hl_symbol(s)
        cl_s = resolver.from_hl_symbol(s)
        cands = list(dict.fromkeys([hl_s, s, cl_s, f"{cl_s}USDT"]))
        placeholders = ','.join(['?' for _ in cands])
        if 'ohlcv_1h' in tables:
            return cursor.execute(
                f"SELECT ts, close FROM ohlcv_1h WHERE symbol IN ({placeholders}) ORDER BY ts",
                cands).fetchall()
        elif 'ohlcv' in tables:
            return cursor.execute(
                f"SELECT ts, close FROM ohlcv WHERE symbol IN ({placeholders}) AND interval='1h' ORDER BY ts",
                cands).fetchall()
        return []

    # 按时间戳加载目标标的的 close, 确保时间对齐
    target_rows = _get_sym_rows(symbol)

    if not target_rows:
        conn.close()
        return 0.0

    # 用 DataFrame 确保按时间戳对齐
    target_df = pd.DataFrame(target_rows, columns=['ts', 'close'])
    target_df['ret'] = target_df['close'].pct_change()
    target_df = target_df.set_index('ts')

    max_corr = 0.0
    for prod_sym in production_symbols:
        prod_rows = _get_sym_rows(prod_sym)

        if not prod_rows or len(prod_rows) < 10:
            continue

        prod_df = pd.DataFrame(prod_rows, columns=['ts', 'close'])
        prod_df['ret'] = prod_df['close'].pct_change()
        prod_df = prod_df.set_index('ts')

        # inner join 确保只比较同一时间点的收益率
        merged = target_df[['ret']].join(prod_df[['ret']], rsuffix='_prod', how='inner')
        merged = merged.dropna()

        if len(merged) < 10:
            continue

        t = merged['ret'].values
        p = merged['ret_prod'].values

        if np.std(t) == 0 or np.std(p) == 0:
            continue

        corr = float(np.corrcoef(t, p)[0, 1])
        if abs(corr) > max_corr:
            max_corr = abs(corr)

    conn.close()
    return max_corr


# ===== Quality Trend (质量变化趋势) =====

def _calc_quality_trend(symbol: str, current_score: float, eval_date: str, *, db_path=None) -> tuple:
    """计算质量趋势 G_t = slope(Q_{t-k:t})

    用最近 N 次评估的 quality_score 做线性回归,
    斜率 = 每次评估的平均分数变化。

    Returns:
        (trend, trend_scores_str)
    """
    if db_path is None:
        history = get_score_history(symbol, limit=TREND_LOOKBACK)
    else:
        from contextlib import closing
        with closing(get_conn(db_path)) as conn:
            history = [dict(row) for row in conn.execute(
                'SELECT * FROM asset_scores WHERE symbol=? AND eval_date<? ORDER BY eval_date DESC LIMIT ?',
                (symbol, eval_date, TREND_LOOKBACK))]

    if len(history) < 2:
        # 历史不足, 用当前分做基准, 趋势为 0
        return 0.0, f"{current_score:.1f}"

    # 历史是 DESC (最新在前), 翻转为 ASC
    scores = [h['quality_score'] for h in reversed(history)]
    # 加上当前分
    scores.append(current_score)

    if len(scores) < 2:
        return 0.0, f"{current_score:.1f}"

    # 线性回归斜率
    x = np.arange(len(scores), dtype=float)
    y = np.array(scores, dtype=float)

    if np.std(x) == 0:
        return 0.0, '→'.join(f"{s:.0f}" for s in scores)

    slope = np.polyfit(x, y, 1)[0]

    # 格式化分数序列
    trend_str = '→'.join(f"{s:.0f}" for s in scores)

    return float(slope), trend_str


# ===== Lifecycle 分类 (7 状态) =====

def _classify_lifecycle(quality_score: float, quality_trend: float,
                         n_evals: int = 0) -> tuple:
    """根据 Q, G, 评估次数 分类生命周期状态 (7 状态)

    NEW       — 评估次数 < MIN_EVALS_FOR_TREND, 无法判断趋势
    EMERGING  — 低分 + 上升 (质量在改善)
    RISING    — 中高分 + 上升 (最有利交易位置) ⭐
    MATURE    — 高分 + 平坦 (质量高且稳定)
    DECAYING  — 高/中高分 + 下降 (优势减弱)
    WEAK      — 低分 + 下降/平坦 (不适合交易)
    QUARANTINE — 由状态机单独管理, 此函数不返回

    核心定义:
      Lifecycle 不是"预测涨跌", 而是"v2.0 条件交易优势正在增强/减弱"。
      RISING = "越来越像适合 v2.0 交易的资产"
      DECAYING = "v2.0 在该资产上的条件交易优势正在减弱"

    Returns:
        (lifecycle, reason)
    """
    from .config import MIN_EVALS_FOR_TREND

    # NEW: 评估次数不足, 无法算 Trend
    if n_evals < MIN_EVALS_FOR_TREND:
        return 'NEW', f"Q={quality_score:.0f} evals={n_evals}(<{MIN_EVALS_FOR_TREND}) → 数据不足, 新标的/WARM-UP"

    thresholds = LIFECYCLE_THRESHOLDS
    trend_t = TREND_THRESHOLDS

    is_high = quality_score >= thresholds['high_score']
    # 注意: is_mid 和 is_low 必须覆盖 [0, high_score) 全域
    # 当前配置 low_score == mid_score == 45, 无 gap.
    # 如果将来修改 low_score != mid_score, 可能出现 [low_score, mid_score) 的 gap,
    # 会落入最后的 return 'WEAK' 默认分支. 修改时请确保 low_score <= mid_score.
    is_mid = thresholds['mid_score'] <= quality_score < thresholds['high_score']
    is_low = quality_score < thresholds['low_score']

    is_strong_up = quality_trend >= trend_t['strong_positive']
    is_up = quality_trend >= trend_t['positive']
    is_flat = trend_t['negative'] < quality_trend < trend_t['positive']
    is_down = quality_trend <= trend_t['negative']

    if is_high and (is_strong_up or is_up):
        return 'RISING', f"Q={quality_score:.0f}(高) G={quality_trend:+.1f}(↑) → 高分+上升=最强状态⭐"

    if is_high and is_flat:
        return 'MATURE', f"Q={quality_score:.0f}(高) G={quality_trend:+.1f}(→) → 高分+平坦=成熟稳定"

    if is_high and is_down:
        return 'DECAYING', f"Q={quality_score:.0f}(高) G={quality_trend:+.1f}(↓) → 高分+下降=优势减弱"

    if is_mid and (is_strong_up or is_up):
        return 'RISING', f"Q={quality_score:.0f}(中) G={quality_trend:+.1f}(↑) → 中分+上升=候选进入区⭐"

    if is_mid and is_flat:
        return 'MATURE', f"Q={quality_score:.0f}(中) G={quality_trend:+.1f}(→) → 中分+平坦=稳定"

    if is_mid and is_down:
        return 'DECAYING', f"Q={quality_score:.0f}(中) G={quality_trend:+.1f}(↓) → 中分+下降=走弱"

    if is_low and (is_up or is_strong_up):
        return 'EMERGING', f"Q={quality_score:.0f}(低) G={quality_trend:+.1f}(↑) → 低分但正在改善=涌现"

    if is_low and (is_flat or is_down):
        return 'WEAK', f"Q={quality_score:.0f}(低) G={quality_trend:+.1f}(↓/→) → 低分+恶化=淘汰"

    return 'WEAK', f"Q={quality_score:.0f} G={quality_trend:+.1f} → 默认弱"


# ===== Confidence (置信度) =====

def _calc_confidence(symbol: str, evals: list) -> tuple:
    """计算评分置信度 (0~1)

    因子:
    1. 交易数量 — 少于 min_trades → 低
    2. 数据覆盖天数 — 少于 min_days → 低
    3. inf PF 惩罚 — PF=inf (全赢无亏损) → 扣 0.3
    4. 单笔异常交易 — 单笔盈亏占比 > threshold → 低
    """
    cfg = CONFIDENCE
    reasons = []
    confidence = 1.0

    # 找 30D 窗口的评估结果
    e30 = next((e for e in evals if e['window'] == '30D'), None)
    if not e30:
        return 0.5, "无30D窗口数据"

    n_trades = int(e30.get('trades', e30.get('n_trades', 0)) or 0)
    # 修复: n_days 从未在 rolling_eval 表中提供, 用 window 字段推断
    # 30D 窗口 = 30 天, 60D = 60 天, 90D = 90 天
    window_str = str(e30.get('window', '30D'))
    try:
        n_days = int(window_str.replace('D', ''))
    except (ValueError, AttributeError):
        n_days = 30
    pf = float(e30.get('pf', 0) or 0)

    # 1. 交易数量
    if n_trades < cfg['min_trades']:
        confidence *= 0.6
        reasons.append(f"交易数{n_trades}<{cfg['min_trades']}")
    elif n_trades >= cfg['good_trades']:
        confidence *= 1.0  # 不扣
    else:
        # 10~30 笔: 线性插值 0.6~1.0
        ratio = (n_trades - cfg['min_trades']) / (cfg['good_trades'] - cfg['min_trades'])
        confidence *= 0.6 + 0.4 * ratio

    # 2. 数据覆盖天数
    if n_days < cfg['min_days']:
        confidence *= 0.7
        reasons.append(f"覆盖{n_days}d<{cfg['min_days']}d")

    # 3. inf PF 惩罚
    if pf > 999 or pf == float('inf'):
        confidence *= (1.0 - cfg['inf_pf_penalty'])
        reasons.append("PF=inf(全赢无亏)")

    # 4. 单笔异常交易 (仅当 trades 是 list 时检查; rolling_eval 表存的是 int)
    trades = e30.get('trades', [])
    if isinstance(trades, list) and len(trades) >= 2:
        total_abs_pnl = sum(abs(t.get('pnl', 0)) for t in trades)
        if total_abs_pnl > 0:
            max_abs_pnl = max(abs(t.get('pnl', 0)) for t in trades)
            if max_abs_pnl / total_abs_pnl > cfg['single_trade_threshold']:
                confidence *= 0.7
                reasons.append(f"单笔占比{max_abs_pnl/total_abs_pnl:.0%}>{cfg['single_trade_threshold']:.0%}")

    confidence = max(0.3, min(1.0, confidence))
    reason_str = "; ".join(reasons) if reasons else "充分置信"
    return round(confidence, 2), reason_str


# ===== 主计算函数 =====

def compute_quality_score(
    symbol: str,
    evals: list,
    production_symbols: list = None,
    eval_date: str = None,
    *, db_path=None,
) -> AssetQualityScore:
    """计算单个标的的 Asset Quality Score + Trend + Lifecycle"""
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    # 提取各窗口指标
    e30 = next((e for e in evals if e['window'] == '30D'), None)
    e60 = next((e for e in evals if e['window'] == '60D'), None)
    e90 = next((e for e in evals if e['window'] == '90D'), None)

    pf_30 = float(e30['pf']) if e30 else 0.0
    pf_60 = float(e60['pf']) if e60 else 0.0
    pf_90 = float(e90['pf']) if e90 else 0.0
    exp_30 = float(e30['expectancy']) if e30 else 0.0
    exp_60 = float(e60['expectancy']) if e60 else 0.0
    exp_90 = float(e90['expectancy']) if e90 else 0.0
    mae_30 = float(e30['mae']) if e30 else 0.0
    mfe_30 = float(e30['mfe']) if e30 else 0.0
    decay = float(e30['decay_score']) if e30 else 0.0

    # 因子 1: PF
    # P# 修复 (2026-08-22 回炉): 区分"30D 有真实交易但 PF=0"(实测全亏, 必须尊重 0 分)
    #   与"trades==0"(无数据, 才允许回退 pf_60); 原逻辑把前者也回退到 pf_60, 掩盖近期恶化。
    e30_trades = int(e30.get('trades', 0) or 0) if e30 else 0
    if e30_trades > 0 and pf_30 == 0:
        pf_primary = 0  # 有交易且 PF 实测为 0 → 保持 0 分, 不回退 pf_60
    else:
        # 其余情形沿用原链: trades==0 时 pf_30 必为 0 缺数据, 经此回退 pf_60;
        # pf_30>=999 视为 inf 哨兵仍回退 (行为不变)
        pf_primary = pf_30 if pf_30 > 0 and pf_30 < 999 else (pf_60 if pf_60 > 0 else 0)
    pf_norm = _normalize(pf_primary, SCORE_RANGES['pf'][0], SCORE_RANGES['pf'][1])

    # 因子 2: Expectancy
    exp_norm = _normalize(exp_30, SCORE_RANGES['expectancy'][0], SCORE_RANGES['expectancy'][1])

    # 因子 3: Stability
    stability = _calc_stability(evals) if len(evals) >= 3 else 0.0
    stability_norm = _normalize(stability, SCORE_RANGES['stability'][0], SCORE_RANGES['stability'][1])

    # 因子 4: Recent Alpha
    recent_alpha_norm = _normalize(decay, SCORE_RANGES['recent_alpha'][0], SCORE_RANGES['recent_alpha'][1])

    # 因子 5: MFE/MAE
    mfe_mae_ratio = abs(mfe_30 / mae_30) if mae_30 != 0 else (3.0 if mfe_30 > 0 else 0.0)
    mfe_mae_norm = _normalize(mfe_mae_ratio, SCORE_RANGES['mfe_mae'][0], SCORE_RANGES['mfe_mae'][1])

    # 因子 6: Diversification
    correlation = _calc_correlation(symbol, production_symbols or []) if production_symbols else 0.0
    diversification_norm = _normalize(1.0 - correlation, SCORE_RANGES['diversification'][0], SCORE_RANGES['diversification'][1])

    # 加权综合 Quality Score
    quality_score = (
        SCORE_WEIGHTS['pf'] * pf_norm
        + SCORE_WEIGHTS['expectancy'] * exp_norm
        + SCORE_WEIGHTS['stability'] * stability_norm
        + SCORE_WEIGHTS['recent_alpha'] * recent_alpha_norm
        + SCORE_WEIGHTS['mfe_mae'] * mfe_mae_norm
        + SCORE_WEIGHTS['diversification'] * diversification_norm
    )

    # 可解释性 breakdown
    breakdown = (
        f"PF={pf_primary:.2f}→{pf_norm:.0f}({SCORE_WEIGHTS['pf']*100:.0f}%) "
        f"Exp={exp_30:+.2f}%→{exp_norm:.0f}({SCORE_WEIGHTS['expectancy']*100:.0f}%) "
        f"Stab={stability:.2f}→{stability_norm:.0f}({SCORE_WEIGHTS['stability']*100:.0f}%) "
        f"Alpha={decay:+.2f}→{recent_alpha_norm:.0f}({SCORE_WEIGHTS['recent_alpha']*100:.0f}%) "
        f"MFE/MAE={mfe_mae_ratio:.2f}→{mfe_mae_norm:.0f}({SCORE_WEIGHTS['mfe_mae']*100:.0f}%) "
        f"Div={1.0-correlation:.2f}→{diversification_norm:.0f}({SCORE_WEIGHTS['diversification']*100:.0f}%)"
    )

    # ===== Quality Trend =====
    if db_path is None:
        quality_trend, trend_scores = _calc_quality_trend(symbol, quality_score, eval_date)
    else:
        quality_trend, trend_scores = _calc_quality_trend(symbol, quality_score, eval_date, db_path=db_path)

    # 评估次数: 直接查 asset_scores 表获取真实评估次数
    # (之前用 trend_scores 字符串分割, 但 backfill_evals 用 '>' 分隔,
    #  quality_scorer 用 '→' 分隔, 格式不一致导致计数错误)
    conn_eval = get_conn() if db_path is None else get_conn(db_path)
    if db_path is None:
        n_evals_row = conn_eval.execute(
            'SELECT COUNT(DISTINCT eval_date) as n FROM asset_scores WHERE symbol=?', (symbol,)
        ).fetchone()
    else:
        n_evals_row = conn_eval.execute(
            'SELECT COUNT(DISTINCT eval_date) as n FROM asset_scores WHERE symbol=? AND eval_date<?',
            (symbol, eval_date)
        ).fetchone()
    conn_eval.close()
    n_evals = n_evals_row['n'] if n_evals_row else 1
    if not n_evals or n_evals < 1:
        n_evals = len(trend_scores.split('→')) if trend_scores else 1

    # ===== Lifecycle (7 状态, 含 NEW) =====
    lifecycle, lifecycle_reason = _classify_lifecycle(quality_score, quality_trend, n_evals=n_evals)

    # ===== Confidence =====
    confidence, confidence_reason = _calc_confidence(symbol, evals)

    # ===== Final Score = Q * Confidence =====
    final_score = round(quality_score * confidence, 1)

    return AssetQualityScore(
        symbol=symbol, eval_date=eval_date,
        pf_30d=pf_30, pf_60d=pf_60, pf_90d=pf_90,
        expectancy_30d=exp_30, expectancy_60d=exp_60, expectancy_90d=exp_90,
        stability=stability, mae_30d=mae_30, mfe_30d=mfe_30,
        decay_score=decay, correlation=correlation,
        pf_norm=pf_norm, expectancy_norm=exp_norm, stability_norm=stability_norm,
        recent_alpha_norm=recent_alpha_norm, mfe_mae_norm=mfe_mae_norm,
        diversification_norm=diversification_norm,
        quality_score=round(quality_score, 1),
        quality_trend=round(quality_trend, 2),
        trend_scores=trend_scores,
        lifecycle=lifecycle,
        lifecycle_reason=lifecycle_reason,
        confidence=confidence,
        confidence_reason=confidence_reason,
        final_score=final_score,
        score_breakdown=breakdown,
    )


def run_scoring(eval_date: str = None):
    """对所有标的计算 Quality Score + Trend + Lifecycle"""
    if eval_date is None:
        eval_date = datetime.now(timezone.utc).strftime('%Y-%m-%d')

    all_symbols = get_all_symbols()
    production_symbols = [s['symbol'] for s in get_all_symbols() if s['state'] == 'PRODUCTION']

    print(f"=== Asset Quality Scorer v2 (Q + Trend + Lifecycle) ===")
    print(f"Date: {eval_date}")
    print(f"Symbols: {len(all_symbols)}")
    print(f"Production pool: {len(production_symbols)} symbols")
    print()

    scored = 0
    for sym_info in all_symbols:
        symbol = sym_info['symbol']
        state = sym_info['state']

        evals = get_latest_eval(symbol)
        if not evals:
            continue

        score = compute_quality_score(symbol, evals, production_symbols, eval_date)
        score.state = state
        save_quality_score(score)
        scored += 1

    # 打印生命周期分布
    all_scores = get_latest_scores()
    lifecycle_dist = {}
    for s in all_scores:
        lc = s.get('lifecycle', 'UNKNOWN')
        lifecycle_dist[lc] = lifecycle_dist.get(lc, 0) + 1

    print(f"Scored: {scored}/{len(all_symbols)}")
    print(f"\nLifecycle distribution:")
    for lc in ['RISING', 'MATURE', 'EMERGING', 'NEW', 'DECAYING', 'WEAK', 'QUARANTINE', 'UNKNOWN']:
        cnt = lifecycle_dist.get(lc, 0)
        if cnt:
            print(f"  {lc:<10s}: {cnt:>3d} {'#' * cnt}")

    return scored


if __name__ == '__main__':
    run_scoring()
