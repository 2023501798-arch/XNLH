"""
Lifecycle 预测性验证脚本 (自包含版)
====================================
核心假设: T 日 Lifecycle = RISING 的资产, 未来 v2.0 交易表现是否真的优于 DECAYING / WEAK?

验证流程:
  T 日 rolling_eval (30D/60D/90D) → 重新计算 Q + G + Lifecycle
       ↓
  未来 5D / 10D / 20D 窗口 → v2.0 回测 → PF / Expectancy / WR / Sharpe
       ↓
  按 Lifecycle 分组: RISING vs MATURE vs EMERGING vs DECAYING vs WEAK

关键设计:
  - 完全自包含, 不依赖 asset_scores 表缓存
  - 直接从 rolling_eval 表计算 Quality Score (复用 quality_scorer 逻辑)
  - 趋势 G = 从 T-k 到 T 的分数序列做线性回归
"""
import sys
import os
import sqlite3
import numpy as np
import pandas as pd
from datetime import datetime, timezone, timedelta
from pathlib import Path

# ===== 路径设置 =====
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'quant'))

# ===== 导入 =====
from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL
from quant.trading.signal_builder import build_dual_mode_opening_signal
from quant.universe.config import (
    SCORE_WEIGHTS, SCORE_RANGES,
    TREND_THRESHOLDS, LIFECYCLE_THRESHOLDS,
    CONFIDENCE,
)

# ===== 配置 =====
STOCK_PERP_DB = str(PROJECT_ROOT / 'selection' / 'stock_perp.db')
UNIVERSE_DB = str(PROJECT_ROOT / 'quant' / 'universe' / 'universe.db')
PREDICTION_HORIZONS = [5, 10, 20]  # 天
EVAL_DATES = ['2026-08-06', '2026-08-13', '2026-08-20']
TREND_LOOKBACK = 5


def _normalize(val, lo, hi):
    """归一化到 0~100"""
    if hi == lo:
        return 50.0
    v = (val - lo) / (hi - lo) * 100
    return max(0, min(100, v))


def _calc_stability(evals):
    """30/60/90D 一致度"""
    pfs = [e['pf'] for e in evals if e.get('pf') is not None]
    if len(pfs) < 2:
        return 0.0
    mean_pf = np.mean(pfs)
    if mean_pf == 0:
        return 0.0
    cv = np.std(pfs) / abs(mean_pf) if mean_pf != 0 else 1.0
    return max(0, 1 - cv)


def calc_quality_score_from_evals(evals):
    """从 rolling_eval 数据计算 Quality Score (复用 quality_scorer 逻辑)"""
    e30 = next((e for e in evals if e['window'] == '30D'), None)
    e60 = next((e for e in evals if e['window'] == '60D'), None)
    e90 = next((e for e in evals if e['window'] == '90D'), None)

    pf_30 = float(e30['pf']) if e30 and e30['pf'] is not None else 0.0
    pf_60 = float(e60['pf']) if e60 and e60['pf'] is not None else 0.0
    exp_30 = float(e30['expectancy']) if e30 and e30['expectancy'] is not None else 0.0
    mae_30 = float(e30['mae']) if e30 and e30['mae'] is not None else 0.0
    mfe_30 = float(e30['mfe']) if e30 and e30['mfe'] is not None else 0.0
    decay = float(e30['decay_score']) if e30 and e30['decay_score'] is not None else 0.0

    # PF (cap inf at 999)
    pf_primary = pf_30 if pf_30 > 0 and pf_30 < 999 else (pf_60 if pf_60 > 0 and pf_60 < 999 else 0)
    pf_norm = _normalize(pf_primary, *SCORE_RANGES['pf'])

    # Expectancy
    exp_norm = _normalize(exp_30, *SCORE_RANGES['expectancy'])

    # Stability
    stability = _calc_stability(evals) if len(evals) >= 3 else 0.0
    stability_norm = _normalize(stability, *SCORE_RANGES['stability'])

    # Recent Alpha
    recent_alpha_norm = _normalize(decay, *SCORE_RANGES['recent_alpha'])

    # MFE/MAE
    mfe_mae_ratio = abs(mfe_30 / mae_30) if mae_30 != 0 else (3.0 if mfe_30 > 0 else 0.0)
    mfe_mae_norm = _normalize(mfe_mae_ratio, *SCORE_RANGES['mfe_mae'])

    # Diversification (简化: 不算相关性, 给满分)
    diversification_norm = 80.0

    # 加权
    quality_score = (
        SCORE_WEIGHTS['pf'] * pf_norm
        + SCORE_WEIGHTS['expectancy'] * exp_norm
        + SCORE_WEIGHTS['stability'] * stability_norm
        + SCORE_WEIGHTS['recent_alpha'] * recent_alpha_norm
        + SCORE_WEIGHTS['mfe_mae'] * mfe_mae_norm
        + SCORE_WEIGHTS['diversification'] * diversification_norm
    )
    return round(quality_score, 1)


def calc_quality_trend_from_history(score_history):
    """从历史分数序列计算趋势 G = slope(Q_{t-k:t})"""
    if len(score_history) < 2:
        return 0.0, '→'.join(f"{s:.0f}" for s in score_history) if score_history else ""

    scores = score_history  # ASC (oldest → newest)
    x = np.arange(len(scores), dtype=float)
    y = np.array(scores, dtype=float)

    if np.std(x) == 0:
        return 0.0, '→'.join(f"{s:.0f}" for s in scores)

    slope = np.polyfit(x, y, 1)[0]
    trend_str = '→'.join(f"{s:.0f}" for s in scores)
    return float(slope), trend_str


def classify_lifecycle(quality_score, quality_trend):
    """根据 Q 和 G 分类生命周期"""
    thresholds = LIFECYCLE_THRESHOLDS
    trend_t = TREND_THRESHOLDS

    is_high = quality_score >= thresholds['high_score']
    is_mid = thresholds['mid_score'] <= quality_score < thresholds['high_score']
    is_low = quality_score < thresholds['low_score']

    is_strong_up = quality_trend >= trend_t['strong_positive']
    is_up = quality_trend >= trend_t['positive']
    is_flat = trend_t['flat'] <= quality_trend < trend_t['positive']
    is_down = quality_trend < trend_t['negative']

    if is_high and (is_strong_up or is_up):
        return 'RISING', f"Q={quality_score:.0f}(高) G={quality_trend:+.1f}(↑) → 高分+上升=最强⭐"
    if is_high and is_flat:
        return 'MATURE', f"Q={quality_score:.0f}(高) G={quality_trend:+.1f}(→) → 高分+平坦=成熟稳定"
    if is_high and is_down:
        return 'DECAYING', f"Q={quality_score:.0f}(≥{thresholds['high_score']}) G={quality_trend:+.1f}(↓) → 高分+下降=衰退"
    if is_mid and (is_strong_up or is_up):
        return 'RISING', f"Q={quality_score:.0f}(中) G={quality_trend:+.1f}(↑) → 中分+上升=候选进入区⭐"
    if is_mid and is_flat:
        return 'MATURE', f"Q={quality_score:.0f}(中) G={quality_trend:+.1f}(→) → 中分+平坦=观察"
    if is_mid and is_down:
        return 'DECAYING', f"Q={quality_score:.0f}(中) G={quality_trend:+.1f}(↓) → 中分+下降=走弱"
    if is_low and (is_strong_up or is_up):
        return 'EMERGING', f"Q={quality_score:.0f}(低) G={quality_trend:+.1f}(↑) → 低分+上升=开始改善"
    if is_low and (is_flat or is_down):
        return 'WEAK', f"Q={quality_score:.0f}(低) G={quality_trend:+.1f}(↓/→) → 低分+下降/平坦=淘汰"
    return 'UNKNOWN', f"Q={quality_score:.0f} G={quality_trend:+.1f}"


def calc_confidence_from_eval(e30):
    """从 30D 窗口评估数据计算置信度"""
    if not e30:
        return 0.5, "无30D窗口数据"

    cfg = CONFIDENCE
    reasons = []
    confidence = 1.0

    n_trades = int(e30.get('trades', 0) or 0)
    pf = float(e30.get('pf', 0) or 0)
    signal_count = int(e30.get('signal_count', 0) or 0)

    # 1. 交易数量 (用 trades 或 signal_count 作为代理)
    trade_count = max(n_trades, signal_count)
    if trade_count < cfg['min_trades']:
        confidence *= 0.6
        reasons.append(f"交易数{trade_count}<{cfg['min_trades']}")
    elif trade_count >= cfg['good_trades']:
        confidence *= 1.0
    else:
        ratio = (trade_count - cfg['min_trades']) / (cfg['good_trades'] - cfg['min_trades'])
        confidence *= 0.6 + 0.4 * ratio

    # 2. inf PF 惩罚
    if pf > 999 or pf == float('inf'):
        confidence *= (1.0 - cfg['inf_pf_penalty'])
        reasons.append("PF=inf(全赢无亏)")

    confidence = max(0.3, min(1.0, confidence))
    reason_str = "; ".join(reasons) if reasons else "充分置信"
    return round(confidence, 2), reason_str


def get_ohlcv(symbol, conn):
    """从 stock_perp.db 获取 1H OHLCV
    ts 列是毫秒级 Unix 时间戳 (整数)
    """
    df = pd.read_sql(
        f"SELECT * FROM ohlcv WHERE symbol='{symbol}' AND interval='1h' ORDER BY ts",
        conn)
    df['ts'] = df['ts'].astype('int64')
    # 数值列也确保是 float
    for col in ['open', 'high', 'low', 'close', 'volume']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def run_v2_backtest(symbol, ohlcv_df, start_ts_ms=None, end_ts_ms=None):
    """在指定时间窗口内运行 v2.0 回测
    
    Args:
        start_ts_ms: 开始时间戳 (毫秒), None = 不限
        end_ts_ms: 结束时间戳 (毫秒), None = 不限
    """
    df = ohlcv_df.copy()
    # ts 是毫秒整数
    if start_ts_ms:
        df = df[df['ts'] >= start_ts_ms]
    if end_ts_ms:
        df = df[df['ts'] < end_ts_ms]
    if len(df) < 50:
        return None, []

    # 信号生成需要 warmup (取 start 之前的 200 bars)
    warmup = 200
    if start_ts_ms:
        warmup_df = ohlcv_df[ohlcv_df['ts'] < start_ts_ms].tail(warmup)
    else:
        warmup_df = ohlcv_df.head(warmup)

    full_df = pd.concat([warmup_df, df]) if len(warmup_df) > 0 else df
    full_df = full_df.reset_index(drop=True)
    
    # 预转换 ts: 毫秒整数 → ISO 字符串 (signal_builder 内部 format='mixed' 能正确解析)
    full_df['ts'] = pd.to_datetime(full_df['ts'].astype('int64'), unit='ms', utc=True).astype(str)

    df_sig = build_dual_mode_opening_signal(symbol, full_df, **DUAL_MODE_V20_SIGNAL)
    if df_sig is None or len(df_sig) < 10:
        return None, []

    d = df_sig.set_index('ts')
    # 只取目标窗口内
    if start_ts_ms:
        d = d[d.index >= pd.Timestamp(start_ts_ms, unit='ms', tz='UTC')]
    if end_ts_ms:
        d = d[d.index < pd.Timestamp(end_ts_ms, unit='ms', tz='UTC')]
    if len(d) < 10:
        return None, []

    engine = SLTPEngine(**DUAL_MODE_V20)
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d.get('sl_price'))
    return stats, trades


def main():
    print("=" * 100)
    print("  Lifecycle 预测性验证")
    print("  核心假设: RISING 的资产未来 v2.0 PF/Expectancy > DECAYING / WEAK")
    print("=" * 100)

    conn_perp = sqlite3.connect(STOCK_PERP_DB)
    conn_universe = sqlite3.connect(UNIVERSE_DB)
    conn_universe.row_factory = sqlite3.Row

    # 获取所有有评估数据的标的
    eval_symbols = [r[0] for r in conn_universe.execute(
        "SELECT DISTINCT symbol FROM rolling_eval ORDER BY symbol").fetchall()]
    print(f"有评估数据的标的: {len(eval_symbols)}")

    # 获取所有评估日期
    all_eval_dates = [r[0] for r in conn_universe.execute(
        "SELECT DISTINCT eval_date FROM rolling_eval ORDER BY eval_date").fetchall()]
    print(f"评估日期: {all_eval_dates}")

    # 缓存 OHLCV
    ohlcv_cache = {}

    # ===== 第一步: 重新计算所有标的 × 所有评估日期的 Q + G + Lifecycle =====
    print("\n第一步: 计算 Quality Score + Trend + Lifecycle (从 rolling_eval)")

    # 对每个标的, 按评估日期排序, 逐个计算
    # 趋势 G = 从 rolling_eval 重建分数序列 → 线性回归
    lifecycle_map = {}  # (symbol, eval_date) -> {quality_score, quality_trend, lifecycle, confidence, final_score}

    for sym_idx, symbol in enumerate(eval_symbols):
        # 获取该标的所有评估日期 (ASC)
        sym_eval_dates = [r[0] for r in conn_universe.execute(
            "SELECT DISTINCT eval_date FROM rolling_eval WHERE symbol=? ORDER BY eval_date",
            (symbol,)).fetchall()]

        if len(sym_eval_dates) == 0:
            continue

        # 逐个评估日期计算
        score_history = []  # ASC

        for eval_date in sym_eval_dates:
            # 获取该日期的 30D/60D/90D 评估
            evals = [dict(r) for r in conn_universe.execute(
                "SELECT * FROM rolling_eval WHERE symbol=? AND eval_date=? ORDER BY window",
                (symbol, eval_date)).fetchall()]

            if not evals:
                continue

            # 计算 Quality Score
            q = calc_quality_score_from_evals(evals)

            # 加入历史序列
            score_history.append(q)

            # 计算趋势 (用最近 TREND_LOOKBACK 个分数)
            trend_window = score_history[-TREND_LOOKBACK:]
            g, trend_str = calc_quality_trend_from_history(trend_window)

            # Lifecycle 分类
            lifecycle, lc_reason = classify_lifecycle(q, g)

            # Confidence
            e30 = next((e for e in evals if e['window'] == '30D'), None)
            confidence, conf_reason = calc_confidence_from_eval(e30)

            # Final Score
            final_score = round(q * confidence, 1)

            lifecycle_map[(symbol, eval_date)] = {
                'quality_score': q,
                'quality_trend': g,
                'lifecycle': lifecycle,
                'lifecycle_reason': lc_reason,
                'confidence': confidence,
                'confidence_reason': conf_reason,
                'final_score': final_score,
                'trend_scores': trend_str,
            }

        if (sym_idx + 1) % 20 == 0:
            print(f"  进度: {sym_idx + 1}/{len(eval_symbols)} symbols")

    print(f"  完成: {len(lifecycle_map)} 条 lifecycle 记录")

    # ===== 第二步: 对每个 (symbol, eval_date), 跑未来 N 天 v2.0 回测 =====
    print("\n第二步: 运行未来窗口 v2.0 回测")

    results = []

    for sym_idx, symbol in enumerate(eval_symbols):
        # 获取 OHLCV (缓存)
        if symbol not in ohlcv_cache:
            ohlcv_cache[symbol] = get_ohlcv(symbol, conn_perp)
        ohlcv = ohlcv_cache[symbol]
        if len(ohlcv) < 100:
            continue

        for eval_date in EVAL_DATES:
            key = (symbol, eval_date)
            if key not in lifecycle_map:
                continue

            lc_data = lifecycle_map[key]
            lifecycle = lc_data['lifecycle']
            quality_score = lc_data['quality_score']
            quality_trend = lc_data['quality_trend']
            confidence = lc_data['confidence']
            final_score = lc_data['final_score']

            eval_ts = pd.Timestamp(eval_date, tz='UTC')
            start_ts_ms = int(eval_ts.timestamp() * 1000)

            for horizon in PREDICTION_HORIZONS:
                end_ts = eval_ts + timedelta(days=horizon)
                end_ts_ms = int(end_ts.timestamp() * 1000)

                # 检查数据覆盖
                max_ts = int(ohlcv['ts'].max())
                if max_ts < end_ts_ms - int(horizon // 2 * 86400 * 1000):
                    continue

                # 运行 v2.0 回测
                stats, trades = run_v2_backtest(symbol, ohlcv, start_ts_ms, end_ts_ms)

                if stats is None:
                    continue

                pf = stats.get('PF', 0)
                if pf == float('inf'):
                    pf = 999.0
                exp = stats.get('Capital_Expectancy%', 0)
                wr = stats.get('WR%', 0)
                sharpe = stats.get('Sharpe', 0)
                total_ret = stats.get('TotalRet%', 0)
                mdd = stats.get('MDD%', 0)
                n_trades = stats.get('Trades', 0)

                result = {
                    'symbol': symbol,
                    'eval_date': eval_date,
                    'horizon_days': horizon,
                    'lifecycle': lifecycle,
                    'quality_score': quality_score,
                    'quality_trend': quality_trend,
                    'confidence': confidence,
                    'final_score': final_score,
                    'n_trades': n_trades,
                    'pf': round(pf, 2),
                    'expectancy': round(exp, 3),
                    'win_rate': round(wr, 1),
                    'sharpe': round(sharpe, 3),
                    'total_return': round(total_ret, 2),
                    'mdd': round(mdd, 2),
                }
                results.append(result)

        if (sym_idx + 1) % 20 == 0:
            print(f"  进度: {sym_idx + 1}/{len(eval_symbols)} symbols, {len(results)} results")

    conn_perp.close()
    conn_universe.close()

    print(f"\n总验证记录: {len(results)}")

    if len(results) == 0:
        print("无数据!")
        return

    # ===== 分析 =====
    df = pd.DataFrame(results)

    # ===== 按 Lifecycle × Horizon 分组统计 =====
    print("\n" + "=" * 100)
    print("  Lifecycle 预测性验证报告")
    print("  T 日 Lifecycle → 未来 N 天 v2.0 实际交易表现")
    print("=" * 100)

    for horizon in PREDICTION_HORIZONS:
        sub = df[df['horizon_days'] == horizon]
        if sub.empty:
            continue

        print(f"\n{'─' * 90}")
        print(f"  未来 {horizon}D 窗口")
        print(f"{'─' * 90}")
        print(f"  {'Lifecycle':<12} {'N':>5} {'PF':>8} {'Exp%':>8} {'WR%':>6} {'Sharpe':>8} {'Ret%':>8} {'MDD%':>8} {'Trades':>8}")
        print(f"  {'─'*12} {'─'*5} {'─'*8} {'─'*8} {'─'*6} {'─'*8} {'─'*8} {'─'*8} {'─'*8}")

        grouped = sub.groupby('lifecycle').agg({
            'symbol': 'count',
            'pf': 'mean',
            'expectancy': 'mean',
            'win_rate': 'mean',
            'sharpe': 'mean',
            'total_return': 'mean',
            'mdd': 'mean',
            'n_trades': 'sum',
        }).rename(columns={'symbol': 'N'})

        lc_order = ['RISING', 'MATURE', 'EMERGING', 'DECAYING', 'WEAK', 'UNKNOWN']
        grouped = grouped.reindex([l for l in lc_order if l in grouped.index])

        for lc, row in grouped.iterrows():
            print(f"  {lc:<12} {int(row['N']):>5} {row['pf']:>8.2f} {row['expectancy']:>+8.3f} "
                  f"{row['win_rate']:>6.1f} {row['sharpe']:>8.3f} {row['total_return']:>+8.2f} "
                  f"{row['mdd']:>8.2f} {int(row['n_trades']):>8}")

    # ===== 核心对比 =====
    print(f"\n{'=' * 100}")
    print("  核心对比: RISING vs MATURE vs DECAYING vs WEAK")
    print(f"{'=' * 100}")

    for horizon in PREDICTION_HORIZONS:
        sub = df[df['horizon_days'] == horizon]
        rising = sub[sub['lifecycle'] == 'RISING']
        mature = sub[sub['lifecycle'] == 'MATURE']
        decaying = sub[sub['lifecycle'] == 'DECAYING']
        weak = sub[sub['lifecycle'] == 'WEAK']

        print(f"\n  未来 {horizon}D:")
        if not rising.empty:
            print(f"    RISING:   PF={rising['pf'].mean():.2f}  Exp={rising['expectancy'].mean():+.3f}%  "
                  f"WR={rising['win_rate'].mean():.1f}%  Sharpe={rising['sharpe'].mean():.3f}  N={len(rising)}")
        if not mature.empty:
            print(f"    MATURE:   PF={mature['pf'].mean():.2f}  Exp={mature['expectancy'].mean():+.3f}%  "
                  f"WR={mature['win_rate'].mean():.1f}%  Sharpe={mature['sharpe'].mean():.3f}  N={len(mature)}")
        if not decaying.empty:
            print(f"    DECAYING: PF={decaying['pf'].mean():.2f}  Exp={decaying['expectancy'].mean():+.3f}%  "
                  f"WR={decaying['win_rate'].mean():.1f}%  Sharpe={decaying['sharpe'].mean():.3f}  N={len(decaying)}")
        if not weak.empty:
            print(f"    WEAK:     PF={weak['pf'].mean():.2f}  Exp={weak['expectancy'].mean():+.3f}%  "
                  f"WR={weak['win_rate'].mean():.1f}%  Sharpe={weak['sharpe'].mean():.3f}  N={len(weak)}")

        # 判定
        if not rising.empty and not decaying.empty:
            r_exp = rising['expectancy'].mean()
            d_exp = decaying['expectancy'].mean()
            r_pf = rising['pf'].mean()
            d_pf = decaying['pf'].mean()
            if r_exp > d_exp and r_pf > d_pf:
                print(f"    [PASS] 验证通过: RISING (Exp={r_exp:+.3f}%, PF={r_pf:.2f}) > DECAYING (Exp={d_exp:+.3f}%, PF={d_pf:.2f})")
            elif r_exp > d_exp or r_pf > d_pf:
                print(f"    [PARTIAL] 部分通过: RISING Exp={r_exp:+.3f}% vs DECAYING Exp={d_exp:+.3f}%, RISING PF={r_pf:.2f} vs DECAYING PF={d_pf:.2f}")
            else:
                print(f"    [FAIL] 验证失败: RISING (Exp={r_exp:+.3f}%, PF={r_pf:.2f}) vs DECAYING (Exp={d_exp:+.3f}%, PF={d_pf:.2f})")
        else:
            print(f"    [WARN] 数据不足: RISING={len(rising)}, DECAYING={len(decaying)}")

    # ===== Quality Score 分位数对比 =====
    print(f"\n{'=' * 100}")
    print("  补充: Quality Score 分位数 vs 未来表现")
    print(f"{'=' * 100}")

    for horizon in PREDICTION_HORIZONS:
        sub = df[df['horizon_days'] == horizon].copy()
        if sub.empty:
            continue

        # 按 quality_score 分 4 组
        sub['q_quartile'] = pd.qcut(sub['quality_score'], 4, labels=['Q1(低)', 'Q2', 'Q3', 'Q4(高)'])
        print(f"\n  未来 {horizon}D, 按 Q 分位数:")
        for q, g in sub.groupby('q_quartile'):
            print(f"    {q}: PF={g['pf'].mean():.2f}  Exp={g['expectancy'].mean():+.3f}%  Sharpe={g['sharpe'].mean():.3f}  N={len(g)}")

    # ===== 保存 =====
    output_path = str(PROJECT_ROOT / 'quant' / 'universe' / 'prediction_validation_results.csv')
    df.to_csv(output_path, index=False, encoding='utf-8-sig')
    print(f"\n详细结果已保存: {output_path}")

    # ===== 摘要 =====
    print(f"\n{'=' * 100}")
    print("  摘要统计")
    print(f"{'=' * 100}")
    print(f"  总标的数: {df['symbol'].nunique()}")
    print(f"  评估日期: {', '.join(EVAL_DATES)}")
    print(f"  预测窗口: {PREDICTION_HORIZONS}")
    print(f"  总验证记录: {len(df)}")
    print(f"  Lifecycle 分布:")
    for lc, cnt in df['lifecycle'].value_counts().items():
        print(f"    {lc}: {cnt}")


if __name__ == '__main__':
    main()
