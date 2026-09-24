---
doc_id: MOD-004
title: 策略—资产适配选股与自适应池轮换
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-11T06:38:00Z
supersedes: null
related:
  - quant/README.md
---

# Universe Engine — 策略—资产适配选股与自适应池轮换

> V3.2 | 2026-09-11 | 策略—资产历史适配度模型定位明确 + 选股插件化解耦架构立项 (T-19) + ER(24) 只读特征入库；官方唯一基线 +9.07%  
> **核心本质**: 选股器不是真空中的“无条件资产质量打分”，而是**资产与特定策略历史适配度**的复合评价体系。

## 一、架构定位与本质模型

```
全市场候选池 (144 标的)
       │
       ▼
┌──────────────────────────────┐
│  rolling_engine.py 历史推演  │  驱动历史 30D/60D/90D 窗口推演 (当前绑定 dual_mode_1h)
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│  AssetScore v2 适配度评价    │  三层: 长期表现主排 (LongTerm) → 近期健康淘汰 (Recent) → ATR 链式重排
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│  自适应动态池 (Top 5)        │  14 天全自动无前视滚动轮换 (查询现役池: xnlh-ctl check 或 xnlh-ops status)
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│  事前门禁 (Gate Check)       │  Breadth Gate (大盘广度) + Holiday Guard (跨市场日历)
└──────────────────────────────┘
```

> **重要架构认知 (2026-09-10 终审)**:
> 1. **选股器本身就是一套复合预测模型**：系统依靠选股适配、门禁过滤与开仓退出规则的组合获得超额收益，不能脱离选股器去孤立评判单标的开仓形态；
> 2. **插件化解耦治理 (T-19)**：当前 `rolling_engine.py` 硬编码了 `dual_mode_1h`，且 `universe.db` 缺失 `strategy_id`。割接后将抽象通用评估接口，使不同策略插件能独立驱动专属资产池选拔。


## 滚动盲测结果

### 官方唯一标准基线 (2026-09-01 排雷收口后锁定)

```bash
python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14
```

| 指标 | 值 |
|------|-----|
| 总收益 | **+9.07%** |
| 资金 | $500 → $545.34 |
| 口径 | 全自动、零前视、含 8 月底死水崩盘期压力测试 |
| 含门禁系统级回测 | +21.22% ($606.10)（= 基线叠加 Breadth Gate 反事实过滤，零误伤；样本内推演——55% depth 线见于 8 月数据后加固，非官方基线，引用须带此标注；见 reports/BREADTH_GATE_20260903.md §四） |

> 09-01 排雷: 成交量门禁 fail-closed 化 + 直连真实 alpha_os.db + 双源断言（DECISIONS/CLAUDE V26.4.7）。
> 任何低于此口径的旧表格数字不得再被引用为"基线"；改门禁/参数必须重跑并更新本表。

### 历史口径: Top 5 / 14D 去重叠 (2026-08-22, 08-27 四道硬门禁锁死前 — 仅存档参考, 非基线)

| 指标 | AssetScore v2 Top 5 | Momentum 基线 | 纯 ATR 基线 |
|------|:---:|:---:|:---:|
| 总收益 | ~~+27.57%~~ | +4.66% | +0.58% |
| MDD | -6.41% | -9.81% | -20.88% |
| Sharpe | 5.842 | 0.795 | -0.003 |
| Calmar | 23.04 | 2.23 | 0.09 |
| 胜负期 | 5胜2负 (7期) | 4/2 (6期) | 3/5 (8期) |
| 交易 | 252 笔 | 219 笔 | 313 笔 |
| 标的 | 18 个 | — | — |

> **U-1 口径修复 (2026-08-22)**: 旧数字 (+42.08% / MDD -8.73% / Sharpe 4.79 / Calmar 11.71 / 469笔)
> 存在窗口重叠复利缺陷 — 相邻评估日间隔 (7/2/1 天) < 14 天窗口, 同批 bar 收益被重复计入。
> 修复后按 max(forward_days, rotation_days)=14 天贪心间隔过滤, 各期窗口互不重叠,
> 年化基数改用实际期间均隔。复现命令:
> `python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14 --capital 500`

### 历史口径: Top 5 / 7D (非冻结, 供参考)

| 指标 | AssetScore v2 Top 5 | Momentum Top 5 (基线) |
|------|:---:|:---:|
| 总收益 | **+29.34%** | +6.85% |
| MDD | -6.18% | -7.39% |
| Sharpe | 8.26 | 1.29 |
| 胜率 | 77% (10/3) | 62% (8/5) |

### ATR 层影响分析 (链式重排 vs 单次冒泡 vs 关闭)

| 配置 | Top 5 / 7D | Top 5 / 14D |
|------|:---:|:---:|
| ATR 链式重排 (for i + while j) | +29.34% | +42.08% |
| ATR 关闭 | +1.16% | +13.90%* |
| ATR 单次冒泡 (限制交换) | — | +9.00% |

> **设计决策 (2026-08-22)**: ATR 链式重排是设计意图, 不是 bug。
> 同档内按 ATR 完整排序, 该到什么分就到什么分。
> 旧名 "tie-breaker (不否决)" 已改为 "ATR 链式重排层"。
>
> *Top 5/14D 关闭 ATR 的数字来自 reorder_range=0 扫描, 仅供参考。

### 三基线对照检验 (Top 5 / 14D, 去重叠口径, 2026-08-22)

> **决定性实验**: 完全不看 L_score, 就选 ATR 百分位最高的 5 个标的。
> 如果纯 ATR 也能跑出接近 v2 的收益, 三层架构的故事就塌了。

| 模式 | 总收益 | MDD | Sharpe | Calmar | 胜负期 | 交易 |
|------|:---:|:---:|:---:|:---:|:---:|:---:|
| **AssetScore v2 (三层+链式重排)** | **+27.57%** | -6.41% | 5.842 | 23.04 | 5/2 (7期) | 252 |
| Momentum (旧版动量) | +4.66% | -9.81% | 0.795 | 2.23 | 4/2 (6期) | 219 |
| 纯 ATR (不看 L_score) | +0.58% | -20.88% | -0.003 | 0.09 | 3/5 (8期) | 313 |

> **结论 (U-1 口径修正后重写, 2026-08-22)**:
> 旧口径下"纯 ATR 只差 2pp、alpha 主要来自 ATR 层"的归因是重叠复利的伪影 —
> 纯 ATR 的 +40.02% 来自密集期次双计放大, 去重叠后仅 +0.58% (3胜5负, 回撤 -20.9%)。
> 诚实的账本下结论更清晰: v2 对两个基线都有真实的大幅优势 (+23pp / +27pp),
> 且风险调整指标全面占优。L_score 质量筛选 + Recent Health 淘汰 + ATR 同档内择强,
> 三层各自贡献真实增量; 单独拿任何一层出来都不构成策略。

## 三层选股逻辑

1. **LongTerm Strength (主排序)**: PF中位数(25%) + 平均Exp(30%) + WinRate(15%) + 正期望率(15%) + 评估次数(10%) + MDD(5%) → 横截面 percentile rank 0~100
2. **Recent Health (只淘汰)**: 30D Exp < -0.5% 或 PF < 0.3 或 趋势 < -0.15 → FAIL
3. **ATR 链式重排层**: L_score 差 ≤5 的标的归为同档, 同档内按 ATR 百分位链式交换 (pct_diff 门槛, for i + while j)

## 模块清单

### 核心模块 (活跃)

| 文件 | 职责 |
|------|------|
| `config.py` | 路径 / 评分权重 / 状态门槛 / v2.0 冻结参数引用 / ASSET_SCORE_V2 配置 / 轮换参数 |
| `models.py` | SymbolInfo / RollingEval / AssetQualityScore / StateTransition |
| `db.py` | SQLite 层: symbols / rolling_eval / asset_scores / state_log |
| `asset_score_v2.py` | 三层选股引擎: LongTerm rank → Recent eliminate → ATR 链式重排 → Top 5 |
| `rolling_engine.py` | 驱动历史 30D/60D/90D 窗口推演 (当前绑定 dual_mode_1h + BREAKOUT_V20，后续走 T-19 插件化解耦) |
| `quality_scorer.py` | Asset Quality Score (0~100) + Trend + Lifecycle (7 状态) |
| `momentum_selector.py` | 旧版动量选股 (registry.py 仍依赖, 保留) |
| `context_features.py` | 市场状态特征库：ATR、前日收益、EMA 距离，以及新集成的纯只读市场效率比 `er_24` (`er_valid`/`er_window`/`er_version`，不改生产，仅留存观察) |
| `registry.py` | 状态机 + 滞后轮换 (用 momentum_score 排序) |
| `taxonomy.py` | 经济因子分类映射 (20 簇 + 144 标的描述) |
| `report.py` | DAILY_UNIVERSE_REPORT (按 Lifecycle 分组) |
| `run_daily.py` | 每日入口 (Pipeline 编排) |

### 回测脚本

| 文件 | 职责 |
|------|------|
| `rolling_backtest.py` | 官方标准 14 天滚动盲测回测 (无前视，支持 `--mode v2 --pool 5 --days 14` 基线复现) |

### 数据

| 文件 | 内容 |
|------|------|
| `universe.db` | SQLite: symbols(144, PRODUCTION=当前池 5) / rolling_eval / asset_scores / state_log / kv (轮换戳+桥接握手+门禁状态) |

## 无前视保障

1. **选股**: 只用 `eval_date < T` 的评估数据 (严格排他)
2. **评估数据**: rolling_eval 表是截断式回测 (只用 T 日之前的 OHLCV)
3. **回测窗口**: `[T, T+forward_days)` — 选股时此窗口数据完全未知
4. **信号生成**: `build_breakout_opening_signal` 只用当前 bar 及历史数据 + warmup 200 bars
5. **回测引擎**: `SLTPEngine` 的 `new_sig = signal.iloc[i-1]` (上一 bar 信号, 本 bar 开盘执行)
6. **参数**: v2.0 冻结参数, 不允许事后调整

## 用法

```bash
# 1. 官方唯一标准滚动盲测基线 (+9.07%, $500 -> $545.34)
python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14

# 2. AssetScore v2 选股推演与打分输出
python -m quant.universe.asset_score_v2

# 3. 每日选股与轮换全流程
python -m quant.universe.run_daily
```
