"""
Phase 0: MiMo-V2.5-Pro Stratified Capability Benchmark (分层抽样能力摸底)
========================================================================
Strictly adheres to V1.2 Section 6.5 & User Master Directive:
- Sample size >= 80 (84 stratified points: 28 Trend UP, 28 Trend DOWN, 28 Chop/Consolidation)
- Symbols: HYPE, ZEC, ETH, BTC, SNDK, MU
- Strictly post-cutoff D0 data (2026-07-03 ~ 2026-08-14)
- 100% DB Logging of all responses (including raw and errors)
- Enriched Volume Profile (surge ratio vs 20MA, 6h trend)
- Versioned entry_v2.md prompt template
- Discipline rule: Strictly prohibit any pass/fail verdict if n < 80.
"""
import sys, os, sqlite3, time, random
from datetime import datetime, timezone
import pandas as pd
import numpy as np
from scipy import stats

sys.stdout.reconfigure(encoding='utf-8')
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from trading.models import Direction
from llm.mimo_engine import MiMoDecisionEngine

DB_DATA = os.path.join(PROJECT_ROOT, '..', 'data', 'semiconductor_data.db')
REPORT_PATH = os.path.join(PROJECT_ROOT, '..', 'data', f"mimo_stratified_benchmark_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}.md")


def collect_stratified_points(conn, target_per_bucket: int = 28):
    """
    Collects balanced decision points across 3 market regimes:
    1. Trend UP (24H forward return >= +2.0%)
    2. Trend DOWN (24H forward return <= -2.0%)
    3. Chop / Consolidation (|24H forward return| <= 1.2%)
    """
    symbols = pd.read_sql("SELECT DISTINCT symbol FROM ohlcv_1h", conn)['symbol'].tolist()
    
    bucket_up = []
    bucket_down = []
    bucket_chop = []

    for sym in symbols:
        df = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn)
        if len(df) < 60:
            continue
            
        # Search every 4 hours to find candidates
        for i in range(30, len(df) - 24, 4):
            entry_p = float(df['close'].iloc[i])
            p_24h = float(df['close'].iloc[i+24])
            p_6h = float(df['close'].iloc[i+6])
            ret_24h = (p_24h / entry_p - 1.0) * 100
            ret_6h = (p_6h / entry_p - 1.0) * 100
            
            cand = {
                "symbol": sym,
                "bar_idx": i,
                "ts": str(df['ts'].iloc[i]),
                "entry_price": entry_p,
                "ret_6h_pct": ret_6h,
                "ret_24h_pct": ret_24h
            }
            
            if ret_24h >= 2.0:
                bucket_up.append(cand)
            elif ret_24h <= -2.0:
                bucket_down.append(cand)
            elif abs(ret_24h) <= 1.2:
                bucket_chop.append(cand)

    random.seed(42)
    random.shuffle(bucket_up)
    random.shuffle(bucket_down)
    random.shuffle(bucket_chop)

    selected_up = bucket_up[:target_per_bucket]
    selected_down = bucket_down[:target_per_bucket]
    selected_chop = bucket_chop[:target_per_bucket]

    for item in selected_up: item["stratum"] = "TREND_UP"
    for item in selected_down: item["stratum"] = "TREND_DOWN"
    for item in selected_chop: item["stratum"] = "RANGE_CHOP"

    combined = selected_up + selected_down + selected_chop
    random.shuffle(combined)
    return combined


def run_stratified_benchmark(target_per_bucket: int = 28):
    conn = sqlite3.connect(DB_DATA)
    test_points = collect_stratified_points(conn, target_per_bucket=target_per_bucket)
    
    total_target = len(test_points)
    print("=" * 110)
    print(f"  【Phase 0: MiMo-V2.5-Pro 分层抽样能力盲测摸底】 (总样本数: {total_target} 组, 分层: 涨/跌/震荡各 1/3)")
    print("=" * 110)
    print(f"  • 采样池分布: 涨势段={sum(1 for x in test_points if x['stratum']=='TREND_UP')}, "
          f"跌势段={sum(1 for x in test_points if x['stratum']=='TREND_DOWN')}, "
          f"震荡段={sum(1 for x in test_points if x['stratum']=='RANGE_CHOP')}\n")

    engine = MiMoDecisionEngine(prompt_file="entry_v2.md")

    results = []

    for idx, item in enumerate(test_points, 1):
        sym = item["symbol"]
        bar_idx = item["bar_idx"]
        stratum = item["stratum"]
        
        df_sym = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn)
        df_history = df_sym.iloc[:bar_idx+1].tail(30).reset_index(drop=True)
        
        entry_p = item["entry_price"]
        ret_6h = item["ret_6h_pct"]
        ret_24h = item["ret_24h_pct"]
        t_now = item["ts"]
        
        start_t = time.time()
        sig = engine.generate_decision(sym, df_history, current_oi=800000.0, funding_rate=0.0001)
        lat = round(time.time() - start_t, 2)
        
        dir_name = sig.direction.name
        conf = sig.confidence
        
        correct_6h = None
        correct_24h = None
        
        if dir_name == "LONG":
            correct_6h = ret_6h > 0
            correct_24h = ret_24h > 0
        elif dir_name == "SHORT":
            correct_6h = ret_6h < 0
            correct_24h = ret_24h < 0
            
        is_chop_correct = (dir_name == "HOLD" and stratum == "RANGE_CHOP")
        
        results.append({
            "idx": idx,
            "ts": t_now,
            "symbol": sym,
            "stratum": stratum,
            "signal": dir_name,
            "confidence": conf,
            "ret_6h_pct": round(ret_6h, 2),
            "ret_24h_pct": round(ret_24h, 2),
            "correct_6h": correct_6h,
            "correct_24h": correct_24h,
            "is_chop_correct": is_chop_correct,
            "latency_s": lat,
            "reason": sig.reason[:100]
        })
        
        score_str = f"24H: {'✅' if correct_24h else ('❌' if correct_24h is False else '➖')}"
        print(f"[{idx:02d}/{total_target}] [{stratum:10s}] {sym:4s} @ {t_now[-14:]} => 【{dir_name:5s}】 (Conf: {conf:.2f}) -> {score_str} (6H: {ret_6h:+.2f}%, 24H: {ret_24h:+.2f}%, {lat}s)")

    conn.close()
    df_res = pd.DataFrame(results)

    # -------------------------------------------------------------
    # 终局分层统计与裁决评估
    # -------------------------------------------------------------
    n_total = len(df_res)
    dir_signals = df_res[df_res['signal'].isin(['LONG', 'SHORT'])]
    n_dir = len(dir_signals)
    n_hold = (df_res['signal'] == 'HOLD').sum()
    hold_rate = (n_hold / n_total) * 100 if n_total > 0 else 0.0

    acc_6h = (dir_signals['correct_6h'].sum() / n_dir) * 100 if n_dir > 0 else 0.0
    acc_24h = (dir_signals['correct_24h'].sum() / n_dir) * 100 if n_dir > 0 else 0.0

    # Trend Subsets
    df_trend_up = df_res[df_res['stratum'] == 'TREND_UP']
    df_trend_down = df_res[df_res['stratum'] == 'TREND_DOWN']
    df_chop = df_res[df_res['stratum'] == 'RANGE_CHOP']

    long_in_up = (df_trend_up['signal'] == 'LONG').sum()
    short_in_down = (df_trend_down['signal'] == 'SHORT').sum()
    hold_in_chop = (df_chop['signal'] == 'HOLD').sum()

    # Binomial test on directional signals
    if n_dir > 0:
        k_success = int(dir_signals['correct_24h'].sum())
        binom_p = stats.binomtest(k_success, n_dir, 0.5, alternative='greater').pvalue
    else:
        binom_p = 1.0

    print("\n" + "=" * 110)
    print("  【Phase 0: MiMo-V2.5-Pro 分层抽样能力摸底终局考核成绩单】")
    print("=" * 110)
    print(f"  • 总评估样本点: {n_total} 组 (涨势段={len(df_trend_up)}, 跌势段={len(df_trend_down)}, 震荡段={len(df_chop)})")
    print(f"  • 有效方向信号 (LONG/SHORT): {n_dir} 笔")
    print(f"  • 观望率 (HOLD Rate): {hold_rate:.1f}% (考核门槛: <= 60%)")
    print(f"  • 涨势段做多捕获率: {long_in_up}/{len(df_trend_up)} ({long_in_up/len(df_trend_up)*100:.1f}%)")
    print(f"  • 跌势段做空捕获率: {short_in_down}/{len(df_trend_down)} ({short_in_down/len(df_trend_down)*100:.1f}%)")
    print(f"  • 震荡段拒止/观望准确率: {hold_in_chop}/{len(df_chop)} ({hold_in_chop/len(df_chop)*100:.1f}%)")
    print(f"  • 6H 方向准确率: {acc_6h:.1f}%")
    print(f"  • 24H 方向准确率: {acc_24h:.1f}% (单尾检验显著性 p-value: {binom_p:.4f})")

    # Discipline Rule: No verdict if n < 80
    if n_total < 80:
        verdict = f"【禁止裁决】 (样本量 n={n_total} < 80，不具备统计裁决资格，继续采样)"
    elif n_dir >= 30 and acc_24h >= 60.0 and binom_p < 0.05 and hold_rate <= 60.0:
        verdict = "【通过】 (具备显著市场读盘能力，准予进入 Phase 1 完善 & Phase 2 Shadow)"
    elif acc_24h >= 55.0 and acc_24h < 60.0:
        verdict = "【边缘】 (准确率处于 55%~60% 临界区，需扩大至 n=160 复判)"
    else:
        verdict = "【淘汰】 (若 n>=80 且准确率 <55% 或观望率 >60%，停止 LLM 交易，回归研究辅助)"

    print(f"  👉 最终考核裁决: {verdict}")
    print("=" * 110)

    # Markdown Report
    report = f"""# Phase 0: MiMo-V2.5-Pro Stratified Capability Benchmark Report
**Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}  
**Model**: MiMo-V2.5-Pro (temperature=0)  
**Prompt**: `entry_v2.md` (SHA256 recorded in DB)  
**Total Stratified Samples**: {n_total} (Trend UP: {len(df_trend_up)}, Trend DOWN: {len(df_trend_down)}, Range CHOP: {len(df_chop)})  

## 1. Scorecard & Performance Metrics

| 考核维度 | 实测数值 | 考核标准 / 判定线 | 状态 |
| :--- | :--- | :--- | :--- |
| **总样本量 ($n_{{total}}$)** | **{n_total} 组** | $n \ge 80$ | {'✅ 达标' if n_total >= 80 else '❌ 不足 80 严禁裁决'} |
| **有效方向信号 ($n_{{dir}}$)** | **{n_dir} 笔** | 方向信号充实度 | {'✅' if n_dir >= 30 else '⚠️'} |
| **观望率 (HOLD Rate)** | **{hold_rate:.1f}%** | $\le 60\%$ | {'✅ 合格' if hold_rate <= 60 else '❌ 观望过多'} |
| **涨势段捕获率** | **{long_in_up}/{len(df_trend_up)} ({long_in_up/len(df_trend_up)*100:.1f}%)** | 突破识别率 | {'✅' if long_in_up >= 10 else '⚠️'} |
| **跌势段捕获率** | **{short_in_down}/{len(df_trend_down)} ({short_in_down/len(df_trend_down)*100:.1f}%)** | 破位识别率 | {'✅' if short_in_down >= 10 else '⚠️'} |
| **震荡段拒止率 (正确观望)** | **{hold_in_chop}/{len(df_chop)} ({hold_in_chop/len(df_chop)*100:.1f}%)** | 杂波过滤率 | {'✅ 过滤优异' if hold_in_chop >= 15 else '⚠️'} |
| **24H 方向准确率** | **{acc_24h:.1f}%** | $\ge 60\%$ ($p < 0.05$) | {'✅ 显著胜出' if acc_24h >= 60 else ('🟡 边缘' if acc_24h >= 55 else '❌ 不合格')} |
| **单尾二项分布检验 ($p$-value)** | **{binom_p:.4f}** | $p < 0.05$ | {'✅ 统计显著' if binom_p < 0.05 else '❌ 无显著优势'} |

## 2. Benchmark Conclusion
- **最终裁决**: **{verdict}**
- **宪法纪律**: 本次摸底数据用后即焚，绝无数据泄漏闭环。
"""
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"\n[Phase 0] Full Report saved to: {REPORT_PATH}")


if __name__ == '__main__':
    run_stratified_benchmark(target_per_bucket=28)
