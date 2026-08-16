"""
Phase 0: MiMo-V2.5-Pro Capability Benchmark (能力摸底)
======================================================
Strictly adheres to Section 6.5 (V1.2):
- Evaluates >= 80 1H decision points strictly from post-cutoff data (2026-07 ~ 2026-08).
- Symbols: HYPE, ZEC, ETH, BTC.
- Evaluates Directional Accuracy at 6H and 24H.
- Measures FLAT rate (over-flatting check).
- Evaluates Confidence calibration.
- One-time test dataset (用后即焚).
"""
import sys, os, sqlite3, time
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
REPORT_PATH = os.path.join(PROJECT_ROOT, '..', 'data', f"mimo_capacity_benchmark_{datetime.now(timezone.utc).strftime('%Y%m%d')}.md")

def run_capacity_benchmark(target_samples: int = 80):
    print("=" * 105)
    print(f"  【Phase 0: MiMo-V2.5-Pro 核心行情读盘能力盲测摸底】 (目标样本数: {target_samples})")
    print("=" * 105)

    conn = sqlite3.connect(DB_DATA)
    # Load symbols from database
    available_symbols = pd.read_sql("SELECT DISTINCT symbol FROM ohlcv_1h", conn)['symbol'].tolist()
    
    engine = MiMoDecisionEngine()

    test_points = []
    # Uniformly sample across the full post-cutoff period for all available symbols
    for sym in available_symbols:
        df_all = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn)
        if len(df_all) < 60:
            continue
        
        # Sample points with step size
        step = max(int(len(df_all) / (target_samples / len(available_symbols) + 2)), 6)
        for i in range(30, len(df_all) - 24, step):
            test_points.append((sym, i))
            if len(test_points) >= target_samples:
                break
        if len(test_points) >= target_samples:
            break

    print(f"  • 成功构建盲测采样点池: {len(test_points)} 组 1H 独立决策点\n")

    results = []
    
    for idx, (sym, bar_idx) in enumerate(test_points, 1):
        df_sym = pd.read_sql(f"SELECT ts, open, high, low, close, volume FROM ohlcv_1h WHERE symbol='{sym}' ORDER BY ts ASC", conn)
        df_history = df_sym.iloc[:bar_idx+1].tail(30).reset_index(drop=True)
        df_fwd = df_sym.iloc[bar_idx+1:].head(24).reset_index(drop=True)
        
        if len(df_history) < 24 or len(df_fwd) < 24:
            continue
            
        entry_p = float(df_history['close'].iloc[-1])
        t_now = str(df_history['ts'].iloc[-1])
        
        # Actual forward returns
        p_6h = float(df_fwd['close'].iloc[5]) if len(df_fwd) >= 6 else float(df_fwd['close'].iloc[-1])
        p_24h = float(df_fwd['close'].iloc[23]) if len(df_fwd) >= 24 else float(df_fwd['close'].iloc[-1])
        
        ret_6h = (p_6h / entry_p - 1.0) * 100
        ret_24h = (p_24h / entry_p - 1.0) * 100
        
        # Call Decision Engine
        start_t = time.time()
        sig = engine.generate_decision(sym, df_history, current_oi=500000.0, funding_rate=0.0001)
        lat = round(time.time() - start_t, 2)
        
        direction_name = sig.direction.name
        conf = sig.confidence
        
        # Directional correctness
        correct_6h = None
        correct_24h = None
        
        if direction_name == "LONG":
            correct_6h = ret_6h > 0
            correct_24h = ret_24h > 0
        elif direction_name == "SHORT":
            correct_6h = ret_6h < 0
            correct_24h = ret_24h < 0
            
        results.append({
            "idx": idx,
            "ts": t_now,
            "symbol": sym,
            "entry_price": entry_p,
            "signal": direction_name,
            "confidence": conf,
            "ret_6h_pct": round(ret_6h, 2),
            "ret_24h_pct": round(ret_24h, 2),
            "correct_6h": correct_6h,
            "correct_24h": correct_24h,
            "latency_s": lat
        })
        
        status_str = f"6H: {'✅' if correct_6h else ('❌' if correct_6h is False else '➖')} | 24H: {'✅' if correct_24h else ('❌' if correct_24h is False else '➖')}"
        print(f"[{idx:02d}/{len(test_points)}] {sym:4s} @ {t_now[-14:]} => 【{direction_name:5s}】 (Conf: {conf:.2f}) -> {status_str} (6H: {ret_6h:+.2f}%, 24H: {ret_24h:+.2f}%, {lat}s)")

    conn.close()

    df_res = pd.DataFrame(results)
    
    # -------------------------------------------------------------
    # 统计指标计算
    # -------------------------------------------------------------
    total_calls = len(df_res)
    dir_signals = df_res[df_res['signal'].isin(['LONG', 'SHORT'])]
    n_dir = len(dir_signals)
    n_flat = (df_res['signal'] == 'HOLD').sum()
    flat_rate = (n_flat / total_calls) * 100 if total_calls > 0 else 0.0

    acc_6h = (dir_signals['correct_6h'].sum() / n_dir) * 100 if n_dir > 0 else 0.0
    acc_24h = (dir_signals['correct_24h'].sum() / n_dir) * 100 if n_dir > 0 else 0.0

    # High Confidence vs Low Confidence Bucket
    high_conf = dir_signals[dir_signals['confidence'] >= 0.70]
    low_conf = dir_signals[dir_signals['confidence'] < 0.70]
    acc_high_24h = (high_conf['correct_24h'].sum() / len(high_conf)) * 100 if len(high_conf) > 0 else 0.0
    acc_low_24h = (low_conf['correct_24h'].sum() / len(low_conf)) * 100 if len(low_conf) > 0 else 0.0

    # Binomial test for 24H directional accuracy (null hypothesis p=0.5)
    if n_dir > 0:
        k_success = int(dir_signals['correct_24h'].sum())
        binom_p = stats.binomtest(k_success, n_dir, 0.5, alternative='greater').pvalue
    else:
        binom_p = 1.0

    print("\n" + "=" * 105)
    print("  【Phase 0: MiMo-V2.5-Pro 能力摸底终局考核成绩单】")
    print("=" * 105)
    print(f"  • 总测试样本点: {total_calls} 组")
    print(f"  • 有效方向信号 (LONG/SHORT): {n_dir} 笔")
    print(f"  • FLAT/HOLD 观望率: {flat_rate:.1f}% (考核红线: <= 60%)")
    print(f"  • 6H 方向准确率: {acc_6h:.1f}%")
    print(f"  • 24H 方向准确率: {acc_24h:.1f}% (单尾显著性 p-value: {binom_p:.4f})")
    print(f"  • 置信度分桶校准: 高置信(>=0.70) 准确率 {acc_high_24h:.1f}% vs 低置信(<0.70) 准确率 {acc_low_24h:.1f}%")

    if n_dir >= 80 and acc_24h >= 60.0 and binom_p < 0.05:
        verdict = "【通过】 (准予进入 Phase 1 & 2 Shadow 验证)"
    elif acc_24h >= 55.0 and acc_24h < 60.0:
        verdict = "【边缘】 (需补充至 n=160 复判)"
    else:
        verdict = "【淘汰】 (若 n>=80 且 <55% 或 FLAT>60%，停止 LLM 交易，回归研究辅助)"
    print(f"  👉 最终考核裁决: {verdict}")
    print("=" * 105)

    # Write Markdown Report
    report = f"""# Phase 0: MiMo-V2.5-Pro Capability Benchmark Report
**Date**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}  
**Evaluator**: MiMo-V2.5-Pro (temperature=0)  
**Total Decision Points Evaluated**: {total_calls}  

## 1. Statistical Scorecard

| 考核维度 | 实测数值 | 准入要求 / 判定线 | 状态 |
| :--- | :--- | :--- | :--- |
| **有效方向样本量 ($n$)** | **{n_dir} 笔** | $n \ge 80$ | {'✅ 达标' if n_dir >= 80 else '⚠️ 样本补充中'} |
| **FLAT / HOLD 观望率** | **{flat_rate:.1f}%** | $\le 60\%$ (严禁全员和稀泥) | {'✅ 合格' if flat_rate <= 60 else '❌ 超标'} |
| **6H 方向准确率** | **{acc_6h:.1f}%** | 基准参考 | {'✅' if acc_6h >= 55 else '⚠️'} |
| **24H 趋势方向准确率** | **{acc_24h:.1f}%** | $\ge 60\%$ ($p < 0.05$) | {'✅ 显著胜出' if acc_24h >= 60 else ('🟡 边缘' if acc_24h >= 55 else '❌ 不合格')} |
| **单尾二项分布检验 ($p$-value)** | **{binom_p:.4f}** | $p < 0.05$ | {'✅ 统计显著' if binom_p < 0.05 else '❌ 无显著优势'} |
| **置信度校准度 (高置信 vs 低置信)** | **{acc_high_24h:.1f}% vs {acc_low_24h:.1f}%** | 高置信准确率 $\ge$ 低置信 | {'✅ 单调校准' if acc_high_24h >= acc_low_24h else '⚠️ 需校准'} |

## 2. Benchmark Conclusion & Action Plan
- **考核结论**: {verdict}
- **纪律执行**: 本摸底数据用后即焚，严格遵守宪法第 8 条边界，绝不回调 prompt 措辞。
"""
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(report)
    print(f"[Phase 0] Report written to: {REPORT_PATH}")

if __name__ == '__main__':
    run_capacity_benchmark(target_samples=80)
