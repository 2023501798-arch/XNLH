"""
扩大盲测范围: 从 4/28 开始按周生成 rolling_eval + 预测性验证
==========================================================

问题: 6 个评估日 (8/1~8/20) 样本太少, DECAYING 仅 6 条
方案: 数据从 1/28 开始, 90D 窗口最早到 4/28, 从 4/28 到 8/18 每 7 天一个评估点

每个评估点:
  1. 截断 OHLCV 到 eval_date (模拟"站在 T 日只能看到 T 日之前的数据")
  2. 从截断点算 30D/60D/90D 窗口跑 v2.0 回测
  3. 计算 Q + G + Lifecycle (分位数门槛)
  4. 对未来 5D/10D/20D 跑 v2.0 回测 (用 eval_date 之后的数据)

评估日期: 4/28 ~ 8/18, 每 7 天, 共 17 个评估日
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

from quant.backtest.engine import SLTPEngine
from quant.backtest.presets import DUAL_MODE_V20, DUAL_MODE_V20_SIGNAL
from quant.trading.signal_builder import build_dual_mode_opening_signal
from quant.universe.config import (
    SCORE_WEIGHTS, SCORE_RANGES,
    TREND_THRESHOLDS, LIFECYCLE_THRESHOLDS,
    CONFIDENCE, ROLLING_WINDOWS,
)

STOCK_PERP_DB = str(PROJECT_ROOT / 'selection' / 'stock_perp.db')
UNIVERSE_DB = str(PROJECT_ROOT / 'quant' / 'universe' / 'universe.db')
PREDICTION_HORIZONS = [5, 10, 20]
TREND_LOOKBACK = 5

# 评估日期: 从 4/28 开始每 7 天一个评估点 (数据从 1/28 开始, 90D 窗口最早到 4/28)
# 覆盖 ~16 周, 大幅增加样本量
EVAL_DATES = [
    '2026-04-28', '2026-05-05', '2026-05-12', '2026-05-19',
    '2026-05-26', '2026-06-02', '2026-06-09', '2026-06-16',
    '2026-06-23', '2026-06-30', '2026-07-07', '2026-07-14',
    '2026-07-21', '2026-07-28', '2026-08-04', '2026-08-11',
    '2026-08-18',
]


def _normalize(val, lo, hi):
    if hi == lo:
        return 50.0
    v = (val - lo) / (hi - lo) * 100
    return max(0, min(100, v))


def _calc_stability(pfs):
    if len(pfs) < 2:
        return 0.0
    mean_pf = np.mean(pfs)
    if mean_pf == 0:
        return 0.0
    cv = np.std(pfs) / abs(mean_pf) if mean_pf != 0 else 1.0
    return max(0, 1 - cv)


def calc_quality_score_from_stats(stats_30, stats_60, stats_90):
    """从三个窗口的回测 stats 计算 Quality Score"""
    pf_30 = stats_30.get('PF', 0) if stats_30 else 0
    if pf_30 == float('inf'):
        pf_30 = 999.0
    pf_60 = stats_60.get('PF', 0) if stats_60 else 0
    if pf_60 == float('inf'):
        pf_60 = 999.0
    exp_30 = stats_30.get('Capital_Expectancy%', 0) if stats_30 else 0
    mae_30 = stats_30.get('mae_pct', 0) if stats_30 else 0
    mfe_30 = stats_30.get('mfe_pct', 0) if stats_30 else 0
    decay = stats_30.get('decay_score', 0) if stats_30 else 0

    pf_primary = pf_30 if pf_30 > 0 and pf_30 < 999 else (pf_60 if pf_60 > 0 and pf_60 < 999 else 0)
    pf_norm = _normalize(pf_primary, *SCORE_RANGES['pf'])
    exp_norm = _normalize(exp_30, *SCORE_RANGES['expectancy'])

    pfs = [pf_30, pf_60, stats_90.get('PF', 0) if stats_90 else 0]
    pfs = [p if p != float('inf') else 999.0 for p in pfs]
    stability = _calc_stability(pfs) if len(pfs) >= 3 else 0.0
    stability_norm = _normalize(stability, *SCORE_RANGES['stability'])

    recent_alpha_norm = _normalize(decay, *SCORE_RANGES['recent_alpha'])
    mfe_mae_ratio = abs(mfe_30 / mae_30) if mae_30 != 0 else (3.0 if mfe_30 > 0 else 0.0)
    mfe_mae_norm = _normalize(mfe_mae_ratio, *SCORE_RANGES['mfe_mae'])
    diversification_norm = 80.0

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
    if len(score_history) < 2:
        return 0.0
    scores = score_history
    x = np.arange(len(scores), dtype=float)
    y = np.array(scores, dtype=float)
    if np.std(x) == 0:
        return 0.0
    slope = np.polyfit(x, y, 1)[0]
    return float(slope)


def classify_lifecycle(quality_score, quality_trend, q_median=None, q_p75=None):
    """根据 Q 和 G 分类生命周期
    
    如果提供了 q_median 和 q_p75, 用分位数门槛 (适应不同评估周期的分数分布)
    否则用绝对门槛
    """
    thresholds = LIFECYCLE_THRESHOLDS
    trend_t = TREND_THRESHOLDS
    
    # 用分位数门槛替代绝对门槛
    high_score = q_p75 if q_p75 is not None else thresholds['high_score']
    mid_score = q_median if q_median is not None else thresholds['mid_score']
    low_score = q_median if q_median is not None else thresholds['low_score']
    
    is_high = quality_score >= high_score
    is_mid = mid_score <= quality_score < high_score
    is_low = quality_score < low_score
    
    is_strong_up = quality_trend >= trend_t['strong_positive']
    is_up = quality_trend >= trend_t['positive']
    is_flat = trend_t['flat'] <= quality_trend < trend_t['positive']
    is_down = quality_trend < trend_t['negative']

    if is_high and (is_strong_up or is_up):
        return 'RISING'
    if is_high and is_flat:
        return 'MATURE'
    if is_high and is_down:
        return 'DECAYING'
    if is_mid and (is_strong_up or is_up):
        return 'RISING'
    if is_mid and is_flat:
        return 'MATURE'
    if is_mid and is_down:
        return 'DECAYING'
    if is_low and (is_strong_up or is_up):
        return 'EMERGING'
    if is_low and (is_flat or is_down):
        return 'WEAK'
    return 'UNKNOWN'


def calc_confidence(n_trades, pf):
    cfg = CONFIDENCE
    confidence = 1.0
    if n_trades < cfg['min_trades']:
        confidence *= 0.6
    elif n_trades >= cfg['good_trades']:
        confidence *= 1.0
    else:
        ratio = (n_trades - cfg['min_trades']) / (cfg['good_trades'] - cfg['min_trades'])
        confidence *= 0.6 + 0.4 * ratio
    if pf > 999 or pf == float('inf'):
        confidence *= (1.0 - cfg['inf_pf_penalty'])
    return round(max(0.3, min(1.0, confidence)), 2)


def run_window_backtest(symbol, ohlcv_df, start_ts_ms, end_ts_ms):
    """在指定时间窗口跑 v2.0 回测, 返回 stats dict"""
    df = ohlcv_df.copy()
    df = df[(df['ts'] >= start_ts_ms) & (df['ts'] < end_ts_ms)]
    if len(df) < 10:
        return None

    # Warmup: 取 start 之前 200 bars
    warmup_df = ohlcv_df[ohlcv_df['ts'] < start_ts_ms].tail(200)
    full_df = pd.concat([warmup_df, df]).reset_index(drop=True)

    # 预转换 ts → ISO 字符串
    full_df['ts'] = pd.to_datetime(full_df['ts'].astype('int64'), unit='ms', utc=True).astype(str)

    df_sig = build_dual_mode_opening_signal(symbol, full_df, **DUAL_MODE_V20_SIGNAL)
    if df_sig is None or len(df_sig) < 10:
        return None

    d = df_sig.set_index('ts')
    d = d[(d.index >= pd.Timestamp(start_ts_ms, unit='ms', tz='UTC')) &
          (d.index < pd.Timestamp(end_ts_ms, unit='ms', tz='UTC'))]
    if len(d) < 10:
        return None

    engine = SLTPEngine(**DUAL_MODE_V20)
    stats, trades, eq = engine.run(d, d['signal'], sl_prices=d.get('sl_price'))

    # 提取 MAE/MFE
    mae_list = [t.get('mae', 0) for t in trades] if trades else []
    mfe_list = [t.get('mfe', 0) for t in trades] if trades else []
    avg_mae = float(np.mean(mae_list)) * 100 if mae_list else 0.0
    avg_mfe = float(np.mean(mfe_list)) * 100 if mfe_list else 0.0

    # decay score: 前半 vs 后半
    half = len(d) // 2
    decay = 0.0
    if half > 20 and len(trades) >= 4:
        eq_half = eq.iloc[:half]
        eq_rest = eq.iloc[half:]
        if len(eq_half) > 1 and len(eq_rest) > 1:
            slope_old = (eq_half.iloc[-1] / eq_half.iloc[0] - 1) if eq_half.iloc[0] != 0 else 0
            slope_new = (eq_rest.iloc[-1] / eq_rest.iloc[0] - 1) if eq_rest.iloc[0] != 0 else 0
            if abs(slope_old) > 1e-6:
                decay = (slope_new - slope_old) / abs(slope_old)
            elif slope_new > 0:
                decay = 1.0

    pf = stats.get('PF', 0)
    if pf == float('inf'):
        pf = 999.0

    return {
        'trades': stats['Trades'],
        'pf': pf,
        'expectancy': stats['Capital_Expectancy%'],
        'win_rate': stats['WR%'],
        'mdd': stats['MDD%'],
        'mae_pct': avg_mae,
        'mfe_pct': avg_mfe,
        'signal_count': int((d['signal'] != 0).sum()),
        'decay_score': float(decay),
        'total_return': stats['TotalRet%'],
        'sharpe': stats['Sharpe'],
    }


def get_ohlcv(symbol, conn):
    df = pd.read_sql(
        f"SELECT * FROM ohlcv WHERE symbol='{symbol}' AND interval='1h' ORDER BY ts",
        conn)
    if df.empty:
        return df
    df['ts'] = df['ts'].astype('int64')
    for col in ['open', 'high', 'low', 'close', 'volume']:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors='coerce')
    return df


def main():
    print("=" * 100)
    print("  Lifecycle 预测性验证 — 扩大盲测范围")
    print("  评估日期: " + ", ".join(EVAL_DATES))
    print("  核心假设: RISING 的资产未来 v2.0 PF/Expectancy > DECAYING / WEAK")
    print("=" * 100)

    conn = sqlite3.connect(STOCK_PERP_DB)

    # 获取所有标的
    all_symbols = [r[0] for r in conn.execute(
        "SELECT DISTINCT symbol FROM ohlcv WHERE interval='1h' ORDER BY symbol").fetchall()]
    print(f"总标的数: {len(all_symbols)}")

    # 缓存 OHLCV
    ohlcv_cache = {}
    
    # ===== Phase 1: 计算所有标的 × 所有评估日的 Quality Score + Trend =====
    print("\nPhase 1: 计算 Quality Score + Trend (截断式回测)")
    
    # symbol_scores[(symbol, eval_date)] = {quality_score, quality_trend, confidence, final_score, s30, ...}
    symbol_scores = {}
    # score_history_by_symbol[symbol] = [q1, q2, ...] (ASC)
    score_history_by_symbol = {}

    for sym_idx, symbol in enumerate(all_symbols):
        if symbol not in ohlcv_cache:
            ohlcv_cache[symbol] = get_ohlcv(symbol, conn)
        ohlcv = ohlcv_cache[symbol]
        if len(ohlcv) < 200:
            continue

        max_ts = int(ohlcv['ts'].max())
        score_history = []

        for eval_date in EVAL_DATES:
            eval_ts = pd.Timestamp(eval_date, tz='UTC')
            eval_ts_ms = int(eval_ts.timestamp() * 1000)

            if max_ts < eval_ts_ms:
                continue

            # T 日评估: 30D/60D/90D 窗口回测
            stats_windows = {}
            for window_str in ROLLING_WINDOWS:
                days = int(window_str.replace('D', ''))
                window_start_ts_ms = int((eval_ts - timedelta(days=days)).timestamp() * 1000)
                stats = run_window_backtest(symbol, ohlcv, window_start_ts_ms, eval_ts_ms)
                stats_windows[window_str] = stats

            s30 = stats_windows.get('30D')
            s60 = stats_windows.get('60D')
            s90 = stats_windows.get('90D')

            if s30 is None:
                score_history.append(0)
                continue

            q = calc_quality_score_from_stats(s30, s60, s90)
            score_history.append(q)

            trend_window = score_history[-TREND_LOOKBACK:]
            g = calc_quality_trend_from_history(trend_window)

            confidence = calc_confidence(s30['trades'], s30['pf'])
            final_score = round(q * confidence, 1)

            symbol_scores[(symbol, eval_date)] = {
                'quality_score': q,
                'quality_trend': round(g, 2),
                'confidence': confidence,
                'final_score': final_score,
                'eval_ts_ms': eval_ts_ms,
                'max_ts': max_ts,
                'ohlcv': ohlcv,
            }

        score_history_by_symbol[symbol] = score_history

        if (sym_idx + 1) % 20 == 0:
            print(f"  Phase 1 进度: {sym_idx + 1}/{len(all_symbols)} symbols")

    print(f"  Phase 1 完成: {len(symbol_scores)} 条分数记录")

    # ===== Phase 2: 按评估日计算分位数门槛, 分类 Lifecycle, 跑未来回测 =====
    print("\nPhase 2: Lifecycle 分类 + 未来窗口回测 (分位数门槛)")
    
    results = []

    for eval_date in EVAL_DATES:
        # 收集该评估日所有标的的分数
        day_scores = {k: v for k, v in symbol_scores.items() if k[1] == eval_date}
        if not day_scores:
            continue

        all_q = [v['quality_score'] for v in day_scores.values()]
        q_median = float(np.median(all_q))
        q_p75 = float(np.percentile(all_q, 75))
        
        print(f"\n  {eval_date}: N={len(day_scores)}, Q_median={q_median:.1f}, Q_p75={q_p75:.1f}")

        for (symbol, ed), sdata in day_scores.items():
            q = sdata['quality_score']
            g = sdata['quality_trend']
            confidence = sdata['confidence']
            final_score = sdata['final_score']
            eval_ts_ms = sdata['eval_ts_ms']
            max_ts = sdata['max_ts']
            ohlcv = sdata['ohlcv']

            # 用分位数门槛做 Lifecycle 分类
            lifecycle = classify_lifecycle(q, g, q_median=q_median, q_p75=q_p75)

            # 未来窗口回测
            for horizon in PREDICTION_HORIZONS:
                future_end_ms = eval_ts_ms + int(horizon * 86400 * 1000)
                if max_ts < future_end_ms - int(horizon // 2 * 86400 * 1000):
                    continue

                future_stats = run_window_backtest(symbol, ohlcv, eval_ts_ms, future_end_ms)
                if future_stats is None:
                    continue

                pf = future_stats['pf']
                if pf == float('inf'):
                    pf = 999.0

                result = {
                    'symbol': symbol,
                    'eval_date': eval_date,
                    'horizon_days': horizon,
                    'lifecycle': lifecycle,
                    'quality_score': q,
                    'quality_trend': g,
                    'confidence': confidence,
                    'final_score': final_score,
                    'n_trades': future_stats['trades'],
                    'pf': round(pf, 2),
                    'expectancy': round(future_stats['expectancy'], 3),
                    'win_rate': round(future_stats['win_rate'], 1),
                    'sharpe': round(future_stats['sharpe'], 3),
                    'total_return': round(future_stats['total_return'], 2),
                    'mdd': round(future_stats['mdd'], 2),
                }
                results.append(result)

    # 修复: sym_idx 未在 Phase 2 定义, 移除错误的进度打印
    # (原代码 L403 引用 Phase 1 的 sym_idx, 打印错误信息)

    conn.close()
    print(f"\n总验证记录: {len(results)}")

    if not results:
        print("无数据!")
        return

    df = pd.DataFrame(results)

    # ===== 按 Lifecycle × Horizon 分组统计 =====
    print("\n" + "=" * 100)
    print("  Lifecycle 预测性验证报告 (扩大盲测)")
    print("  T 日 Lifecycle -> 未来 N 天 v2.0 实际交易表现")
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

        if not rising.empty and not decaying.empty:
            r_exp = rising['expectancy'].mean()
            d_exp = decaying['expectancy'].mean()
            r_pf = rising['pf'].mean()
            d_pf = decaying['pf'].mean()
            if r_exp > d_exp and r_pf > d_pf:
                print(f"    [PASS] RISING (Exp={r_exp:+.3f}%, PF={r_pf:.2f}) > DECAYING (Exp={d_exp:+.3f}%, PF={d_pf:.2f})")
            elif r_exp > d_exp or r_pf > d_pf:
                print(f"    [PARTIAL] RISING Exp={r_exp:+.3f}% vs DECAYING Exp={d_exp:+.3f}%, RISING PF={r_pf:.2f} vs DECAYING PF={d_pf:.2f}")
            else:
                print(f"    [FAIL] RISING (Exp={r_exp:+.3f}%, PF={r_pf:.2f}) vs DECAYING (Exp={d_exp:+.3f}%, PF={d_pf:.2f})")
        else:
            print(f"    [WARN] 数据不足: RISING={len(rising)}, DECAYING={len(decaying)}")

    # ===== 按评估日期拆分 (看稳定性) =====
    print(f"\n{'=' * 100}")
    print("  按评估日期拆分 (10D 窗口, 看跨周期稳定性)")
    print(f"{'=' * 100}")

    sub_10d = df[df['horizon_days'] == 10]
    for eval_date in EVAL_DATES:
        sub_d = sub_10d[sub_10d['eval_date'] == eval_date]
        if sub_d.empty:
            continue
        rising = sub_d[sub_d['lifecycle'] == 'RISING']
        decaying = sub_d[sub_d['lifecycle'] == 'DECAYING']
        print(f"\n  {eval_date} (N={len(sub_d)}):")
        if not rising.empty:
            print(f"    RISING:   PF={rising['pf'].mean():.2f}  Exp={rising['expectancy'].mean():+.3f}%  N={len(rising)}")
        if not decaying.empty:
            print(f"    DECAYING: PF={decaying['pf'].mean():.2f}  Exp={decaying['expectancy'].mean():+.3f}%  N={len(decaying)}")

    # ===== 保存 =====
    output_path = str(PROJECT_ROOT / 'quant' / 'universe' / 'prediction_validation_expanded.csv')
    df.to_csv(output_path, index=False, encoding='utf-8-sig')
    print(f"\n详细结果已保存: {output_path}")

    # ===== 摘要 =====
    print(f"\n{'=' * 100}")
    print("  摘要统计")
    print(f"{'=' * 100}")
    print(f"  评估日期: {', '.join(EVAL_DATES)}")
    print(f"  总标的数: {df['symbol'].nunique()}")
    print(f"  总验证记录: {len(df)}")
    print(f"  Lifecycle 分布:")
    for lc, cnt in df['lifecycle'].value_counts().items():
        print(f"    {lc}: {cnt}")


if __name__ == '__main__':
    main()
