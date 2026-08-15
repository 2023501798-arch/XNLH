"""
A-Share Alpha Mining Pipeline Master Runner
===========================================
1. Loads/Syncs A-share Cross-Sectional Panel from DuckDB
2. Evaluates Classical Benchmark Factors (Momentum, Reversal, Liquidity)
3. Dispatches LLM Alpha-GPT to generate hypotheses & DSL formulas
4. Evaluates Candidate Alphas on cross-sectional metrics (Rank IC, ICIR, Monotonicity)
5. Registers Candidates & outputs Markdown Report
"""
import os
import sys
import json
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_data_store import AShareDataStore
from ashare.ashare_factor_engine import AShareFactorEngine
from ashare.ashare_alpha_gpt import AShareAlphaGPT
from research.alpha_factory.expression_generator import expr_to_str

REPORT_PATH = PROJECT_ROOT / "data" / "ashare_alpha_mining_report.md"


# Classical Benchmark Factors for A-Share comparison
CLASSICAL_BENCHMARKS = [
    {
        "name": "A_Reversal_5D",
        "theme": "Short-term Reversal",
        "hypothesis": "Short-term 5-day price reversal due to retail overreaction in A-shares.",
        "expression": {"op": "sub", "args": [{"feature": "open"}, {"feature": "close"}]}
    },
    {
        "name": "A_Turnover_ZScore_20",
        "theme": "Liquidity Overheating",
        "hypothesis": "Unusually high turnover indicates retail chasing and impending exhaustion.",
        "expression": {"op": "zscore", "args": [{"feature": "turnover"}], "window": 20}
    },
    {
        "name": "A_Amihud_Illiquidity",
        "theme": "Illiquidity Premium",
        "hypothesis": "Stocks with higher price impact per unit volume exhibit liquidity premium.",
        "expression": {"op": "div", "args": [{"op": "abs", "args": [{"feature": "ret_1d"}]}, {"feature": "turnover"}]}
    },
    {
        "name": "A_Price_Vol_Divergence_20",
        "theme": "Volume-Price Divergence",
        "hypothesis": "Price momentum not confirmed by volume indicates weak trend.",
        "expression": {"op": "sub", "args": [{"op": "ts_rank", "args": [{"feature": "close"}], "window": 20}, {"op": "ts_rank", "args": [{"feature": "volume"}], "window": 20}]}
    }
]


def run_ashare_mining_session(universe: str = "csi300", n_stocks: int = 50, n_llm_batches: int = 2):
    store = AShareDataStore()
    
    print("=" * 90)
    print(f"  【A 股 Alpha 因子挖掘工厂 (A-Share Alpha Factory)】 启动")
    print("=" * 90)
    print(f"  • 股票池: {universe.upper()} ({n_stocks} 只样本标的)")
    print(f"  • 数据周期: 2023-01-01 至今 (前复权日线)")
    print(f"  • 因子评估准则: 截面 Rank IC >= 0.03 | Rank ICIR >= 0.50 | IC胜率 >= 55%\n")

    # 1. Sync data if needed
    panel_df = store.load_cross_sectional_panel(universe=universe)
    if len(panel_df) < 5000:
        print(f"[Pipeline] DuckDB panel contains {len(panel_df)} bars. Syncing {n_stocks} stocks...")
        store.sync_universe_bars(universe=universe, max_stocks=n_stocks, start_date="20230101")
        panel_df = store.load_cross_sectional_panel(universe=universe)

    n_unique_stocks = panel_df['symbol'].nunique()
    date_min = panel_df['ts'].min().strftime('%Y-%m-%d')
    date_max = panel_df['ts'].max().strftime('%Y-%m-%d')
    print(f"[Pipeline] Panel loaded: {len(panel_df)} rows across {n_unique_stocks} stocks ({date_min} ~ {date_max})\n")

    # 2. Init Factor Engine
    engine = AShareFactorEngine(panel_df)

    # 3. Evaluate Classical Benchmark Factors
    all_evaluated = []
    print("-" * 90)
    print("  [Step 1] 评估 A 股经典基准因子 (Classical Benchmark Factors)")
    print("-" * 90)
    for bmk in CLASSICAL_BENCHMARKS:
        expr = bmk["expression"]
        name = bmk["name"]
        res = engine.evaluate_factor(expr, fwd_horizon='ret_1d_fwd')
        expr_str = expr_to_str(expr)
        
        if res.get("status") == "SUCCESS":
            is_pass = res["is_candidate"]
            mark = "✅ CANDIDATE" if is_pass else "❌ REJECT"
            print(f"  [{name:28s}] Rank IC: {res['rank_ic']:+.4f} | ICIR: {res['rank_icir']:+5.2f} | IC胜率: {res['ic_win_rate']:.1f}% | 多空年化: {res['long_short_spread_annual']:+5.1f}% => {mark}")
            all_evaluated.append({
                "name": name,
                "type": "Classical Benchmark",
                "hypothesis": bmk["hypothesis"],
                "expression_str": expr_str,
                **res
            })
        else:
            print(f"  [{name:28s}] Error: {res.get('error', res.get('status'))}")

    # 4. LLM Alpha-GPT Generation & Evaluation
    print("\n" + "-" * 90)
    print("  [Step 2] 调度 LLM (Alpha-GPT) 批量生成 A 股假设与 DSL 表达式")
    print("-" * 90)
    gpt = AShareAlphaGPT()
    
    themes = ["Reversal on High Turnover", "Volume-Price Divergence & Liquidity", "Volatility Asymmetry & Momentum Decay"]
    for b_idx in range(n_llm_batches):
        theme = themes[b_idx % len(themes)]
        print(f"\n[Alpha-GPT Batch {b_idx+1}/{n_llm_batches}] 请求 LLM 生成主题因子: 【{theme}】...")
        candidates = gpt.generate_alpha_batch(count=4, theme=theme)
        print(f"  => 成功解析 {len(candidates)} 个候选表达式，开始回测评估...")

        for cand in candidates:
            c_name = cand.get("name", f"Alpha_LLM_{int(time.time()*1000)%100000}")
            c_hypo = cand.get("hypothesis", "")
            c_expr = cand.get("expression")

            if not c_expr or not isinstance(c_expr, dict):
                continue

            res = engine.evaluate_factor(c_expr, fwd_horizon='ret_1d_fwd')
            expr_str = expr_to_str(c_expr)

            if res.get("status") == "SUCCESS":
                is_pass = res["is_candidate"]
                mark = "🌟 【CANDIDATE 录取】" if is_pass else "❌ 淘汰"
                print(f"  [{c_name:30s}] IC: {res['rank_ic']:+.4f} | ICIR: {res['rank_icir']:+5.2f} | 胜率: {res['ic_win_rate']:.1f}% | 多空年化: {res['long_short_spread_annual']:+5.1f}% => {mark}")
                all_evaluated.append({
                    "name": c_name,
                    "type": "LLM Alpha-GPT",
                    "hypothesis": c_hypo,
                    "expression_str": expr_str,
                    **res
                })
            else:
                print(f"  [{c_name:30s}] Eval failed: {res.get('error', res.get('status'))}")

    # 5. Output Official Markdown Scorecard
    print("\n" + "=" * 90)
    print("  【A 股 Alpha 因子挖掘收官成绩单】")
    print("=" * 90)
    
    df_results = pd.DataFrame(all_evaluated)
    candidates_df = df_results[df_results['is_candidate'] == True]
    print(f"  • 总评测因子: {len(df_results)} 个")
    print(f"  • 达标 Candidate 因子: {len(candidates_df)} 个\n")

    # Generate Markdown report
    report_rows = []
    for _, r in df_results.iterrows():
        status_str = "✅ **CANDIDATE**" if r['is_candidate'] else "❌ REJECT"
        report_rows.append(
            f"| `{r['name']}` | {r['type']} | **{r['rank_ic']:+.4f}** | **{r['rank_icir']:+5.2f}** | {r['ic_win_rate']:.1f}% | {r['long_short_spread_annual']:+5.1f}% | {r['monotonicity']:+4.2f} | {status_str} |"
        )
    table_content = "\n".join(report_rows)

    detail_blocks = []
    for _, r in df_results.iterrows():
        detail_blocks.append(f"""### {r['name']} ({r['type']})
- **公式**: `{r['expression_str']}`
- **金融假设**: {r['hypothesis']}
- **截面 Rank IC**: {r['rank_ic']:+.4f} | **Rank ICIR**: {r['rank_icir']:+5.2f} | **IC 胜率**: {r['ic_win_rate']:.1f}%
- **多空年化收益差**: {r['long_short_spread_annual']:+5.1f}% | **单调性相关系数**: {r['monotonicity']:+4.2f}
- **分层收益 (Q1~Q5 年化)**: `{json.dumps(r.get('q_returns_annual', {}))}`
""")
    details_content = "\n".join(detail_blocks)

    report_md = f"""# A-Share Alpha Factor Mining Report (A股多因子挖掘报告)

- **生成时间**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}
- **股票池**: {universe.upper()} ({n_unique_stocks} 只标的，DuckDB 本地存储)
- **数据区间**: {date_min} 至 {date_max} (前复权日线，包含价格、成交量、金额、换手率)
- **评估标准**: |Rank IC| $\ge 0.03$, |Rank ICIR| $\ge 0.50$, IC 胜率 $\ge 55\%$

---

## 1. 因子评估排行榜 (Factor Scorecard)

| 因子名称 | 类别 | Rank IC | Rank ICIR | IC 胜率 | 多空年化利差 | 单调性 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{table_content}

---

## 2. 因子详细定义与金融逻辑

{details_content}

---

## 3. 架构与实盘对接路径
1. **因子入库**: 达标的 Candidate 因子自动记录至 `quant/research/ALPHA_REGISTRY.md`；
2. **多因子合成**: 通过 `correlation_cluster.py` 筛选低相关性因子，加权合成综合选股评分；
3. **实盘挂单**: 每日收盘后生成 Top 10% 目标持仓清单，对接 MiniQMT 自动化执行。
"""
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(report_md)
    print(f"[Pipeline] Report written to: {REPORT_PATH}")


if __name__ == '__main__':
    run_ashare_mining_session(universe="csi300", n_stocks=50, n_llm_batches=2)
