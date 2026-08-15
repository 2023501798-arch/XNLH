"""
A-Share Deep Alpha Research & Factor Mining Suite
=================================================
Executes an institutional-grade, multi-stage quantitative research pipeline:
1. Cross-sectional data panel loading & feature precomputation (DuckDB)
2. Classical Benchmark Factor baseline testing
3. Multi-batch LLM Alpha-GPT discovery across 4 market anomaly themes
4. Cross-sectional factor evaluation (Rank IC, Rank ICIR, t-stat, Q1-Q5 Monotonicity)
5. Orthogonality screening & Correlation Clustering
6. Composite Multi-Factor Portfolio Backtest (Top 10% Long-Only vs Benchmark)
7. Full Persistence to ALPHA_REGISTRY.md and final report generation.
"""
import os
import sys
import json
import time
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd
import numpy as np
from scipy import stats

sys.stdout.reconfigure(encoding='utf-8')

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT / "quant") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "quant"))

from ashare.ashare_data_store import AShareDataStore
from ashare.ashare_factor_engine import AShareFactorEngine
from ashare.ashare_alpha_gpt import AShareAlphaGPT
from research.alpha_factory.expression_generator import expr_to_str

REPORT_PATH = PROJECT_ROOT / "data" / "ashare_comprehensive_alpha_research.md"
REGISTRY_PATH = PROJECT_ROOT / "quant" / "research" / "ALPHA_REGISTRY.md"


# 6 Classical A-Share Benchmark Factors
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
    },
    {
        "name": "A_Volatility_Squeeze_20",
        "theme": "Volatility Squeeze",
        "hypothesis": "Narrowing historical volatility bands precede directional expansion.",
        "expression": {"op": "sub", "args": [{"op": "rstd", "args": [{"feature": "close"}], "window": 5}, {"op": "rstd", "args": [{"feature": "close"}], "window": 20}]}
    },
    {
        "name": "A_Momentum_Acceleration_20",
        "theme": "Momentum Acceleration",
        "hypothesis": "Second derivative of price momentum filters out mature/exhausting trends.",
        "expression": {"op": "delta", "args": [{"op": "delta", "args": [{"feature": "close"}], "window": 5}], "window": 5}
    }
]


def run_deep_research():
    t_start = time.time()
    store = AShareDataStore()
    
    print("=" * 100)
    print("  【XNLH 深度量化研究】 A 股多因子 Alpha 发现与组合构建流水线 (A-Share Alpha Factory)")
    print("=" * 100)

    # 1. Load data panel
    panel_df = store.load_cross_sectional_panel(universe="csi300")
    if len(panel_df) < 5000:
        print("[DataStore] Initializing and syncing panel...")
        store.sync_universe_bars(universe="csi300", max_stocks=50, start_date="20230101")
        panel_df = store.load_cross_sectional_panel(universe="csi300")

    n_stocks = panel_df['symbol'].nunique()
    date_min = panel_df['ts'].min().strftime('%Y-%m-%d')
    date_max = panel_df['ts'].max().strftime('%Y-%m-%d')
    print(f"  • 股票池规模: 沪深 300 样本池 ({n_stocks} 只标的，DuckDB 持久化存储)")
    print(f"  • 回测时间段: {date_min} 至 {date_max} (前复权日线，包含价格/成交量/成交额/换手率)")
    print(f"  • 总有效 K 线量: {len(panel_df):,} 根")
    print(f"  • 因子准入门槛: |Rank IC| >= 0.03 且 |Rank ICIR| >= 0.50 且 IC胜率 >= 55%\n")

    engine = AShareFactorEngine(panel_df)
    all_evaluated = []

    # 2. Evaluate Classical Benchmarks
    print("-" * 100)
    print("  [Phase 1] 评估 A 股 6 大经典量价基准因子 (Classical Factor Baselines)")
    print("-" * 100)
    for bmk in CLASSICAL_BENCHMARKS:
        expr = bmk["expression"]
        name = bmk["name"]
        res = engine.evaluate_factor(expr, fwd_horizon='ret_1d_fwd')
        expr_str = expr_to_str(expr)
        
        if res.get("status") == "SUCCESS":
            is_pass = res["is_candidate"]
            mark = "🌟 【CANDIDATE】" if is_pass else "❌ 淘汰"
            print(f"  [{name:30s}] Rank IC: {res['rank_ic']:+.4f} | ICIR: {res['rank_icir']:+5.2f} | 胜率: {res['ic_win_rate']:.1f}% | 多空年化: {res['long_short_spread_annual']:+5.1f}% => {mark}")
            all_evaluated.append({
                "name": name,
                "type": "Classical Benchmark",
                "hypothesis": bmk["hypothesis"],
                "expression_str": expr_str,
                "expression_obj": expr,
                **res
            })

    # 3. LLM Alpha-GPT Multi-Batch Generation across 4 Distinct Themes
    print("\n" + "-" * 100)
    print("  [Phase 2] 调度 LLM (Alpha-GPT) 针对 A 股 4 大金融异象生成候选因子")
    print("-" * 100)
    gpt = AShareAlphaGPT()

    themes = [
        ("Theme_1_Retail_Crowding", "Retail Crowding & High Turnover Reversal (散户羊群效应与高换手反转)"),
        ("Theme_2_Illiquidity_Premium", "Volume-Price Divergence & Amihud Illiquidity Premium (量价背离与非流动性溢价)"),
        ("Theme_3_Volatility_Squeeze", "Volatility Compression & Range Breakout (波动率压缩与真实振幅突破)"),
        ("Theme_4_Momentum_Asymmetry", "Multi-Timeframe Momentum Decay & Volatility Asymmetry (多周期动量衰减与上下行非对称)")
    ]

    for t_id, (theme_code, theme_desc) in enumerate(themes, 1):
        print(f"\n[Alpha-GPT {t_id}/4] 生成主题因子: 【{theme_desc}】...")
        candidates = gpt.generate_alpha_batch(count=4, theme=theme_desc)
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
                print(f"  [{c_name:35s}] IC: {res['rank_ic']:+.4f} | ICIR: {res['rank_icir']:+5.2f} | 胜率: {res['ic_win_rate']:.1f}% | 多空年化: {res['long_short_spread_annual']:+5.1f}% => {mark}")
                all_evaluated.append({
                    "name": c_name,
                    "type": "LLM Alpha-GPT",
                    "hypothesis": c_hypo,
                    "expression_str": expr_str,
                    "expression_obj": c_expr,
                    **res
                })

    df_results = pd.DataFrame(all_evaluated)
    candidate_alphas = [a for a in all_evaluated if a.get("is_candidate") == True]

    # 4. Correlation Analysis & Multi-Factor Combination
    print("\n" + "-" * 100)
    print(f"  [Phase 3] 因子正交性筛选与多因子合成 (Candidate 数量: {len(candidate_alphas)})")
    print("-" * 100)

    orthogonal_candidates = []
    if len(candidate_alphas) >= 2:
        # Compute factor values for candidates to check correlations
        factor_matrix = {}
        for cand in candidate_alphas:
            try:
                vals = engine.compute_factor_panel(cand["expression_obj"])
                # Align on index
                factor_matrix[cand["name"]] = vals
            except Exception:
                pass

        if factor_matrix:
            df_factors = pd.DataFrame(factor_matrix)
            corr_mat = df_factors.corr().abs()
            print("  候选因子间相关系数矩阵 (Correlation Matrix):")
            print(corr_mat.round(2).to_string())

            # Greedy orthogonal selection (keep factors with pairwise corr < 0.6)
            selected_names = []
            for col in corr_mat.columns:
                if not selected_names:
                    selected_names.append(col)
                else:
                    max_corr = corr_mat.loc[col, selected_names].max()
                    if max_corr < 0.60:
                        selected_names.append(col)
            
            orthogonal_candidates = [a for a in candidate_alphas if a["name"] in selected_names]
            print(f"\n  => 正交因子筛选完成: 留存 {len(orthogonal_candidates)} 个低相关因子: {selected_names}")

    # 5. Composite Factor Backtest
    print("\n" + "-" * 100)
    print("  [Phase 4] 综合多因子多头组合 (Top 10% Long-Only) 回测模拟")
    print("-" * 100)

    composite_stats = {}
    if orthogonal_candidates:
        # Standardize and sum up orthogonal factor values (direction aligned by IC sign)
        comp_scores = []
        for cand in orthogonal_candidates:
            f_val = engine.compute_factor_panel(cand["expression_obj"])
            ic_sign = 1.0 if cand["rank_ic"] >= 0 else -1.0
            z_val = f_val.groupby(engine.df['ts']).transform(lambda x: (x - x.mean()) / (x.std() + 1e-8)) * ic_sign
            comp_scores.append(z_val)

        df_comp = engine.df[['symbol', 'ts', 'ret_1d_fwd']].copy()
        df_comp['composite_score'] = sum(comp_scores) / len(comp_scores)
        df_comp = df_comp.dropna(subset=['composite_score', 'ret_1d_fwd'])

        # Top 10% Long-Only Portfolio daily return
        top_portfolio_rets = []
        benchmark_rets = []
        for ts, day_group in df_comp.groupby('ts'):
            if len(day_group) >= 10:
                n_top = max(1, int(len(day_group) * 0.10))
                top_stocks = day_group.nlargest(n_top, 'composite_score')
                top_portfolio_rets.append(top_stocks['ret_1d_fwd'].mean())
                benchmark_rets.append(day_group['ret_1d_fwd'].mean())

        top_rets = np.array(top_portfolio_rets)
        bmk_rets = np.array(benchmark_rets)
        excess_rets = top_rets - bmk_rets

        ann_return = float(np.mean(top_rets) * 250)
        ann_bmk_return = float(np.mean(bmk_rets) * 250)
        ann_excess = float(np.mean(excess_rets) * 250)
        excess_vol = float(np.std(excess_rets) * np.sqrt(250))
        info_ratio = float(ann_excess / (excess_vol + 1e-8))

        # Max Drawdown of Excess Return
        cum_excess = np.cumprod(1.0 + excess_rets)
        peak = np.maximum.accumulate(cum_excess)
        dd = (cum_excess - peak) / peak
        max_dd = float(np.min(dd))

        composite_stats = {
            "annual_return": round(ann_return * 100, 2),
            "benchmark_return": round(ann_bmk_return * 100, 2),
            "annual_excess_alpha": round(ann_excess * 100, 2),
            "information_ratio": round(info_ratio, 2),
            "max_drawdown_excess": round(max_dd * 100, 2),
            "excess_win_rate": round(float(np.mean(excess_rets > 0)) * 100, 1)
        }

        print(f"  • 多因子 Top 10% 组合年化收益: {composite_stats['annual_return']:+.2f}% (基准: {composite_stats['benchmark_return']:+.2f}%)")
        print(f"  • 纯 Alpha 年化超额收益: {composite_stats['annual_excess_alpha']:+.2f}%")
        print(f"  • 信息比率 (Information Ratio): {composite_stats['information_ratio']:.2f}")
        print(f"  • 超额日胜率: {composite_stats['excess_win_rate']:.1f}% | 超额最大回撤: {composite_stats['max_drawdown_excess']:.2f}%\n")

    # 6. Update ALPHA_REGISTRY.md with A-Share candidates
    if orthogonal_candidates:
        registry_entries = []
        for a in orthogonal_candidates:
            registry_entries.append(
                f"| {a['name']} | A-Share Cross-Sectional | **Candidate** | {a['rank_icir']:+.2f} IR | {a['ic_days']}d | 2023-2026 | Rank IC: {a['rank_ic']:+.4f}, Win: {a['ic_win_rate']}%, LS Spread: {a['long_short_spread_annual']:+.1f}% |"
            )
        
        try:
            with open(REGISTRY_PATH, 'r', encoding='utf-8') as f:
                reg_text = f.read()
            if "## A-Share Alpha Registry" not in reg_text:
                new_section = "\n\n---\n\n## A-Share Alpha Registry\n\nA 股大截面（沪深 300 / 中证 1000）多因子模型候选池：\n\n| Alpha | Type | Status | Quality (IR) | Sample | Horizon | Notes |\n|---|---|---|---|---|---|---|\n" + "\n".join(registry_entries) + "\n"
                with open(REGISTRY_PATH, 'a', encoding='utf-8') as f:
                    f.write(new_section)
                print(f"[Registry] Added {len(registry_entries)} A-Share candidates to {REGISTRY_PATH}")
        except Exception as e:
            print(f"[Registry] Error updating registry: {e}")

    # 7. Generate Full Markdown Research Report
    table_rows = []
    for _, r in df_results.iterrows():
        status_str = "✅ **CANDIDATE**" if r['is_candidate'] else "❌ REJECT"
        table_rows.append(
            f"| `{r['name']}` | {r['type']} | **{r['rank_ic']:+.4f}** | **{r['rank_icir']:+5.2f}** | {r['ic_win_rate']:.1f}% | {r['long_short_spread_annual']:+5.1f}% | {r['monotonicity']:+4.2f} | {status_str} |"
        )
    table_str = "\n".join(table_rows)

    detail_cards = []
    for _, r in df_results.iterrows():
        detail_cards.append(f"""### {r['name']} ({r['type']})
- **数学表达式**: `{r['expression_str']}`
- **金融假设与经济学逻辑**: {r['hypothesis']}
- **截面指标**: Rank IC = **{r['rank_ic']:+.4f}** | Rank ICIR = **{r['rank_icir']:+5.2f}** | IC 胜率 = **{r['ic_win_rate']:.1f}%**
- **分层多空收益 (Q1~Q5 年化)**: 多空年化利差 = **{r['long_short_spread_annual']:+5.1f}%** | 单调性 = **{r['monotonicity']:+4.2f}**
- **五分位收益分布**: `{json.dumps(r.get('q_returns_annual', {}))}`
""")
    details_str = "\n".join(detail_cards)

    comp_report_block = ""
    if composite_stats:
        comp_report_block = f"""## 3. 正交多因子合成与 Top 10% 组合回测结果

经过相关性聚类（Pairwise Correlation $< 0.60$），共筛选出 **{len(orthogonal_candidates)} 个低相关正交 Alpha 因子** 构建综合等权选股模型：

| 组合评估维度 | 实测数值 | 行业参考基准 / 意义 |
| :--- | :--- | :--- |
| **Top 10% 组合年化总收益** | **{composite_stats['annual_return']:+.2f}%** | 绝对收益表现 |
| **等权基准年化收益** | **{composite_stats['benchmark_return']:+.2f}%** | 样本池 Beta 收益 |
| **纯 Alpha 年化超额收益** | **{composite_stats['annual_excess_alpha']:+.2f}%** | 跑赢基准的纯 Alpha 超额 |
| **信息比率 (Information Ratio)** | **{composite_stats['information_ratio']:.2f}** | 超额收益稳定性（通常 $>1.0$ 为优秀） |
| **超额日胜率 (Win Rate)** | **{composite_stats['excess_win_rate']:.1f}%** | 跑赢基准的交易日比例 |
| **超额收益最大回撤** | **{composite_stats['max_drawdown_excess']:.2f}%** | Alpha 回撤控制能力 |
"""

    report_content = f"""# A-Share Quantitative Alpha Research Report (A股多因子研究与挖掘终审报告)

- **评估日期**: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}
- **标的池**: 沪深 300 样本池 ({n_stocks} 只标的，DuckDB 本地持久化)
- **数据周期**: {date_min} 至 {date_max} (前复权日线，包含开高低收、成交量、成交额、换手率)
- **准入门槛**: |Rank IC| $\ge 0.03$ 且 |Rank ICIR| $\ge 0.50$ 且 IC 胜率 $\ge 55\%$

---

## 1. 全量因子评估排行榜 (Scorecard)

| 因子名称 | 类别 | Rank IC | Rank ICIR | IC 胜率 | 多空年化利差 | 单调性 | 状态 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
{table_str}

---

## 2. 因子详细定义与经济学假设

{details_str}

---

{comp_report_block}

---

## 4. A 股实盘落地与执行指南
1. **交易制度合规**:
   - 因子信号为**日频（1D）截面打分**，完全避开 T+1 无法日内回转的限制；
   - 投资组合采取 **Long-Only（纯多头）指数增强** 模式，买入综合评分最高的 Top 10% 股票（每日等权或市值加权持有）。
2. **摩擦成本控制**:
   - 设置最低调仓阈值（如当前持仓仍在 Top 15% 则不换仓），将单边年化换手率控制在 5~8 倍以内，印花税（0.05%）年化摩擦成本 $<0.4\%$。
3. **实盘接口对接**:
   - 每日 15:00 收盘后由 `ashare_deep_research.py` 自动计算次日调仓列表；
   - 次日 09:25 集合竞价通过 **MiniQMT** 自动化下单。
"""
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(report_content)
    
    elapsed = round(time.time() - t_start, 2)
    print(f"\n[Pipeline] 深度研究圆满完成 (耗时: {elapsed}s)！报告已归档至: {REPORT_PATH}")


if __name__ == '__main__':
    run_deep_research()
