"""
Backfill rolling_eval + asset_scores from prediction_validation_expanded.csv
=============================================================================

问题: universe.db 的 rolling_eval 只有 3 个评估日 (8/6, 8/13, 8/20),
      asset_scores 表为空 (0 条).
      momentum_selector.py 依赖 asset_scores 表做选股, 需要回填.

方案: 用 prediction_validation_expanded.csv (16 评估日, 3793 行) 回填:
  1. CSV 每行 = (symbol, eval_date, horizon_days, lifecycle, expectancy, pf, ...)
  2. 取 horizon_days=5 的行 → 写入 rolling_eval (window='30D')
     horizon_days=10 → window='60D'
     horizon_days=20 → window='90D'
  3. 用 quality_scorer 的逻辑计算 asset_scores
  4. 写入 universe.db

注意: CSV 的 expectancy 是未来窗口回测的期望值,
      不是 rolling_eval 的截断式回测期望值.
      但 rolling_backtest.py 直接从 CSV 读取, 不依赖 DB.
      这个回填的目的是让 momentum_selector.py (从 DB 读) 也能工作.

铁律: 不修改 rolling_backtest.py 的 CSV 数据源.
"""
import sys
import os
import sqlite3
import numpy as np
import pandas as pd
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
_QUANT_DIR = os.path.dirname(_HERE)
_PROJECT_DIR = os.path.dirname(_QUANT_DIR)

if _QUANT_DIR not in sys.path:
    sys.path.insert(0, _QUANT_DIR)
if _PROJECT_DIR not in sys.path:
    sys.path.insert(0, _PROJECT_DIR)

from quant.universe.db import get_conn, init_db
from quant.universe.config import SCORE_WEIGHTS, SCORE_RANGES, CONFIDENCE
from quant.universe.models import RollingEval, AssetQualityScore

CSV_PATH = os.path.join(_HERE, 'prediction_validation_expanded.csv')

# CSV horizon → DB window 映射
HORIZON_TO_WINDOW = {5: '30D', 10: '60D', 20: '90D'}


def backfill_rolling_eval(df):
    """从 CSV 回填 rolling_eval 表"""
    conn = get_conn()
    written = 0

    for horizon, window in HORIZON_TO_WINDOW.items():
        sub = df[df['horizon_days'] == horizon]
        for _, row in sub.iterrows():
            ev = RollingEval(
                symbol=row['symbol'],
                eval_date=row['eval_date'],
                window=window,
                trades=int(row['n_trades']),
                pf=float(row['pf']),
                expectancy=float(row['expectancy']),
                win_rate=float(row['win_rate']),
                mdd=float(row['mdd']),
                mae=0.0,
                mfe=0.0,
                signal_count=int(row['n_trades']),
                decay_score=0.0,
                total_return=float(row['total_return']),
                sharpe=float(row['sharpe']),
            )
            cols = ['symbol', 'eval_date', 'window', 'trades', 'pf', 'expectancy',
                    'win_rate', 'mdd', 'mae', 'mfe', 'signal_count', 'decay_score',
                    'total_return', 'sharpe']
            vals = [str(ev.symbol), str(ev.eval_date), str(ev.window),
                    int(ev.trades), float(ev.pf), float(ev.expectancy),
                    float(ev.win_rate), float(ev.mdd), float(ev.mae),
                    float(ev.mfe), int(ev.signal_count), float(ev.decay_score),
                    float(ev.total_return), float(ev.sharpe)]
            placeholders = ','.join(['?' for _ in vals])
            col_list = ','.join(cols)
            conn.execute(
                f"INSERT OR REPLACE INTO rolling_eval ({col_list}) VALUES ({placeholders})",
                vals)
            written += 1

    conn.commit()
    conn.close()
    print(f"  rolling_eval: {written} rows written")
    return written


def _normalize(value, low, high):
    if high == low:
        return 50.0
    return max(0.0, min(100.0, (value - low) / (high - low) * 100))


def _calc_stability(pfs):
    if len(pfs) < 2:
        return 0.0
    mean_pf = np.mean(pfs)
    if mean_pf == 0:
        return 0.0
    cv = np.std(pfs) / abs(mean_pf) if mean_pf != 0 else 1.0
    return max(0, 1 - cv)


def _calc_confidence(n_trades, pf):
    cfg = CONFIDENCE
    confidence = 1.0
    if n_trades < cfg['min_trades']:
        confidence *= 0.6
    elif n_trades >= cfg['good_trades']:
        confidence *= 1.0
    else:
        ratio = (n_trades - cfg['min_trades']) / max(1, cfg['good_trades'] - cfg['min_trades'])
        confidence *= 0.6 + 0.4 * ratio
    if pf > 999 or pf == float('inf'):
        confidence *= (1.0 - cfg['inf_pf_penalty'])
    return round(max(0.3, min(1.0, confidence)), 2)


def backfill_asset_scores(df):
    """从 CSV 计算 Quality Score + Trend + Lifecycle, 写入 asset_scores 表"""
    conn = get_conn()
    written = 0

    # 预读 symbols 表的状态映射 (修复: 之前 state 硬编码为 'QUALIFIED')
    sym_states = {}
    for r in conn.execute('SELECT symbol, state FROM symbols').fetchall():
        sym_states[r['symbol']] = r['state']

    eval_dates = sorted(df['eval_date'].unique())
    all_symbols = sorted(df['symbol'].unique())

    for symbol in all_symbols:
        sym_df = df[df['symbol'] == symbol].sort_values('eval_date')
        score_history = []

        for eval_date in eval_dates:
            day_df = sym_df[sym_df['eval_date'] == eval_date]
            if day_df.empty:
                # 修复: 之前填 0, 0 在 0-100 分数范围中是极低分, 会拉低趋势
                # 改为跳过 (不加入 score_history)
                continue

            # 获取三个 horizon 的数据
            s30 = day_df[day_df['horizon_days'] == 5]
            s60 = day_df[day_df['horizon_days'] == 10]
            s90 = day_df[day_df['horizon_days'] == 20]

            if s30.empty:
                # 修复: 同上, 不填 0
                continue

            row30 = s30.iloc[0]
            row60 = s60.iloc[0] if not s60.empty else row30
            row90 = s90.iloc[0] if not s90.empty else row30

            pf_30 = float(row30['pf'])
            pf_60 = float(row60['pf'])
            pf_90 = float(row90['pf'])
            exp_30 = float(row30['expectancy'])
            exp_60 = float(row60['expectancy'])
            exp_90 = float(row90['expectancy'])

            # Quality Score
            pf_primary = pf_30 if 0 < pf_30 < 999 else (pf_60 if pf_60 > 0 else 0)
            pf_norm = _normalize(pf_primary, *SCORE_RANGES['pf'])
            exp_norm = _normalize(exp_30, *SCORE_RANGES['expectancy'])

            pfs = [pf_30, pf_60, pf_90]
            pfs = [p if p != float('inf') else 999.0 for p in pfs]
            stability = _calc_stability(pfs)
            stability_norm = _normalize(stability, *SCORE_RANGES['stability'])

            recent_alpha_norm = 50.0  # 无 decay 数据, 中性
            mfe_mae_norm = 50.0  # 无 MFE/MAE, 中性
            diversification_norm = 80.0

            quality_score = (
                SCORE_WEIGHTS['pf'] * pf_norm
                + SCORE_WEIGHTS['expectancy'] * exp_norm
                + SCORE_WEIGHTS['stability'] * stability_norm
                + SCORE_WEIGHTS['recent_alpha'] * recent_alpha_norm
                + SCORE_WEIGHTS['mfe_mae'] * mfe_mae_norm
                + SCORE_WEIGHTS['diversification'] * diversification_norm
            )
            quality_score = round(quality_score, 1)
            score_history.append(quality_score)

            # Quality Trend
            trend_window = score_history[-5:]
            if len(trend_window) >= 2:
                x = np.arange(len(trend_window), dtype=float)
                y = np.array(trend_window, dtype=float)
                if np.std(x) > 0:
                    trend = float(np.polyfit(x, y, 1)[0])
                else:
                    trend = 0.0
            else:
                trend = 0.0

            trend_str = '>'.join(f'{s:.0f}' for s in trend_window)

            # Lifecycle (用 CSV 已有的 lifecycle)
            lifecycle = str(row30.get('lifecycle', 'UNKNOWN'))
            # 修复: n_evals 从 score_history 计算, 不再包含填零值
            n_evals = len(score_history)

            # Confidence
            confidence = _calc_confidence(int(row30['n_trades']), pf_30)

            # Final Score
            final_score = round(quality_score * confidence, 1)

            # 写入 asset_scores
            score_obj = AssetQualityScore(
                symbol=symbol,
                eval_date=eval_date,
                pf_30d=pf_30, pf_60d=pf_60, pf_90d=pf_90,
                expectancy_30d=exp_30, expectancy_60d=exp_60, expectancy_90d=exp_90,
                stability=stability, mae_30d=0.0, mfe_30d=0.0,
                decay_score=0.0, correlation=0.0,
                pf_norm=pf_norm, expectancy_norm=exp_norm, stability_norm=stability_norm,
                recent_alpha_norm=recent_alpha_norm, mfe_mae_norm=mfe_mae_norm,
                diversification_norm=diversification_norm,
                quality_score=quality_score,
                quality_trend=round(trend, 2),
                trend_scores=trend_str,
                lifecycle=lifecycle,
                lifecycle_reason=f'Q={quality_score:.0f} G={trend:+.1f} (CSV backfill)',
                confidence=confidence,
                confidence_reason='CSV backfill',
                final_score=final_score,
                state=sym_states.get(symbol, 'QUALIFIED'),
                score_breakdown=f'PF={pf_primary:.2f} Exp={exp_30:+.2f}% (CSV)',
            )

            cols = ['symbol', 'eval_date',
                    'pf_30d', 'pf_60d', 'pf_90d',
                    'expectancy_30d', 'expectancy_60d', 'expectancy_90d',
                    'stability', 'mae_30d', 'mfe_30d',
                    'decay_score', 'correlation',
                    'pf_norm', 'expectancy_norm', 'stability_norm',
                    'recent_alpha_norm', 'mfe_mae_norm', 'diversification_norm',
                    'quality_score', 'quality_trend', 'trend_scores',
                    'lifecycle', 'lifecycle_reason',
                    'confidence', 'confidence_reason', 'final_score',
                    'state', 'score_breakdown']
            vals = [str(score_obj.symbol), str(score_obj.eval_date),
                    float(score_obj.pf_30d), float(score_obj.pf_60d), float(score_obj.pf_90d),
                    float(score_obj.expectancy_30d), float(score_obj.expectancy_60d), float(score_obj.expectancy_90d),
                    float(score_obj.stability), float(score_obj.mae_30d), float(score_obj.mfe_30d),
                    float(score_obj.decay_score), float(score_obj.correlation),
                    float(score_obj.pf_norm), float(score_obj.expectancy_norm), float(score_obj.stability_norm),
                    float(score_obj.recent_alpha_norm), float(score_obj.mfe_mae_norm), float(score_obj.diversification_norm),
                    float(score_obj.quality_score), float(score_obj.quality_trend), str(score_obj.trend_scores),
                    str(score_obj.lifecycle), str(score_obj.lifecycle_reason),
                    float(score_obj.confidence), str(score_obj.confidence_reason), float(score_obj.final_score),
                    str(score_obj.state), str(score_obj.score_breakdown)]
            placeholders = ','.join(['?' for _ in vals])
            col_list = ','.join(cols)
            conn.execute(
                f"INSERT OR REPLACE INTO asset_scores ({col_list}) VALUES ({placeholders})",
                vals)
            written += 1

    conn.commit()
    conn.close()
    print(f"  asset_scores: {written} rows written")
    return written


def main():
    print("=" * 80)
    print("  Backfill rolling_eval + asset_scores from CSV")
    print("=" * 80)

    if not os.path.exists(CSV_PATH):
        print(f"  ERROR: CSV not found: {CSV_PATH}")
        return

    init_db()

    df = pd.read_csv(CSV_PATH)
    df['eval_date'] = df['eval_date'].astype(str)
    print(f"  CSV: {len(df)} rows, {df['symbol'].nunique()} symbols, "
          f"{df['eval_date'].nunique()} eval dates")
    print(f"  Date range: {df['eval_date'].min()} ~ {df['eval_date'].max()}")
    print()

    print("Step 1: Backfill rolling_eval...")
    n_eval = backfill_rolling_eval(df)

    print("Step 2: Backfill asset_scores...")
    n_scores = backfill_asset_scores(df)

    print()
    print(f"  Done! rolling_eval: {n_eval} rows, asset_scores: {n_scores} rows")

    # 验证
    conn = get_conn()
    eval_count = conn.execute(
        'SELECT COUNT(DISTINCT eval_date) as c FROM rolling_eval').fetchone()['c']
    score_count = conn.execute(
        'SELECT COUNT(DISTINCT eval_date) as c FROM asset_scores').fetchone()['c']
    print(f"\n  Verification:")
    print(f"    rolling_eval eval dates: {eval_count}")
    print(f"    asset_scores eval dates: {score_count}")

    # 显示最新评估日的 Top 10 momentum_score
    from quant.universe.momentum_selector import select_production_pool
    latest_date = max(df['eval_date'])
    pool = select_production_pool(latest_date, pool_size=10)
    print(f"\n  MomentumSelector Top 10 (eval_date={latest_date}):")
    print(f"  {'#':>3}  {'Symbol':14s} {'Pos':>4} {'Evals':>5} {'AvgExp':>9} {'MomScore':>9} {'LC':10s}")
    print("  " + "-" * 70)
    for i, s in enumerate(pool, 1):
        print(f"  {i:3d}  {s['symbol']:14s} {s['n_positive']:4d} {s['n_evals']:5d} "
              f"{s['avg_expectancy']:+.3f}% {s['momentum_score']:+8.2f} {s['lifecycle']:10s}")
    conn.close()


if __name__ == '__main__':
    main()
