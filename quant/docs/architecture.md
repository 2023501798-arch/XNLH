# XNLH — Alpha Research Platform 架构图

> 从"写交易脚本"到"量化研究操作系统"
> 最后更新: 2026-07-02

---

## 全局架构

```
┌─────────────────────────────────────────────────────────────────────┐
│                        XNLH Alpha Research Platform                 │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐          │
│  │   Market      │    │   Research   │    │  Production  │          │
│  │   Data        │    │   Engine     │    │  Engine      │          │
│  └──────┬───────┘    └──────┬───────┘    └──────┬───────┘          │
│         │                   │                   │                   │
│         ▼                   ▼                   ▼                   │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐          │
│  │  DuckDB      │    │  Protocol    │    │  Shadow      │          │
│  │  SQLite      │    │  v1.1        │    │  LiveExec    │          │
│  │  ccxt        │    │  7-Layer     │    │  ccxt        │          │
│  └──────────────┘    └──────────────┘    └──────────────┘          │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 研究流程 (Quant Research Protocol v1.1)

```
                        ┌─────────────┐
                        │   Market    │
                        │ Observation │
                        └──────┬──────┘
                               │
                        ┌──────▼──────┐
                        │  Hypothesis │
                        │  (Idea)     │
                        └──────┬──────┘
                               │
                        ┌──────▼──────┐
                        │   Feature   │
                        │ Engineering │
                        └──────┬──────┘
                               │
                        ┌──────▼──────┐
                        │   Feature   │
                        │   Scanner   │
                        │  (auto-scan)│
                        └──────┬──────┘
                               │
                  ┌────────────▼────────────┐
                  │    Quant Research        │
                  │    Protocol v1.1         │
                  │    (7-Layer Validation)  │
                  └────────────┬────────────┘
                               │
              ┌────────────────┼────────────────┐
              │                                 │
     ┌────────▼────────┐              ┌─────────▼────────┐
     │  Continuous      │              │  Event           │
     │  Alpha           │              │  Alpha           │
     │                  │              │                  │
     │  • Walk-Forward  │              │  • Event         │
     │  • Decay         │              │    Bootstrap     │
     │  • Sensitivity   │              │  • LOO           │
     │                  │              │  • Density       │
     └────────┬─────────┘              └─────────┬────────┘
              │                                  │
              └──────────────┬───────────────────┘
                             │
                      ┌──────▼──────┐
                      │  Candidate  │
                      └──────┬──────┘
                             │
                      ┌──────▼──────┐
                      │  Prototype  │
                      └──────┬──────┘
                             │
                      ┌──────▼──────┐
                      │  Backtest   │
                      └──────┬──────┘
                             │
                      ┌──────▼──────┐
                      │   Shadow    │
                      └──────┬──────┘
                             │
                      ┌──────▼──────┐
                      │ Production  │
                      └──────┬──────┘
                             │
                      ┌──────▼──────┐
                      │   Registry  │
                      └─────────────┘
```

---

## 数据流

```
OKX API ──→ ccxt ──→ DuckDB ──→ Feature Scanner ──→ Protocol v1.1
    │                   │                                │
    │                   ▼                                ▼
    │              SQLite ◄──────────────────── Trade Records
    │                   │
    ▼                   ▼
 Shadow ◄── LiveExecutor ◄── Registry
    │
    ▼
 Reports
```

---

## Alpha 生命周期

```
Idea → Research → Candidate → Shadow → Production → Monitoring → Decayed → Archived
  │       │          │          │          │             │
  │    Layer 1-3   Layer 4-6   Layer 7a   Layer 7b     Decay
  │    统计验证    经济+稳健   实时验证   小资金实盘   Monitor
  │
  └──→ Failure Analysis ──→ Archive 或 Conditional Candidate
```

---

## 验证框架

```
Layer 1: Predictive    IC / Stability / Permutation / Correlation
Layer 2: Statistical   t-test / Bootstrap / Wilcoxon / Mann-Whitney / LR / Bayes
Layer 3: Probabilistic 条件概率 / 期望值 / 蒙特卡洛
Layer 4: Economic      PF / Sharpe / MDD / 成本
Layer 5: Mechanism     假设 / Confidence
Layer 6: Robustness    Continuous(WF/Decay) 或 Event(Bootstrap/LOO/Density)
Layer 7: Production    Shadow / 实盘 / Decay Monitor
```

---

## 三个核心资产

```
1. Alpha Library        经过 Protocol 验证的因子集合
2. Validation Library   数学验证器集合 (学一个知识点加一个验证器)
3. Research Protocol    七层验证流程 (即使所有 Alpha 失效, Protocol 不会失效)
```

---

## 目录结构

```
quant/
├── strategies/          策略层 (Signal + Lifecycle)
├── backtest/            回测层 (SLTPEngine)
├── execution/           执行层 (ccxt + LiveExecutor)
├── risk/                风控层 (PositionSizer + DecayMonitor + MultiFactor)
├── db/                  数据库 (SQLite)
├── research/            研究层
│   ├── features/        Feature 计算
│   ├── tests/           验证脚本 (IC/scanner/cluster/stat_validation)
│   ├── prototype/       Prototype 策略
│   ├── PROTOCOL.md      Quant Research Protocol v1.1
│   ├── ALPHA_REGISTRY.md
│   ├── MECHANISM_LIBRARY.md
│   └── RESEARCH_LOG.md
├── validators/          验证器
│   ├── continuous/      Walk-Forward, Decay, Sensitivity
│   └── event/           Event Bootstrap, LOO
├── factor_library/      因子库 (含 Alpha Card)
├── shadow/              Shadow Trading
└── data/                数据层 (DuckDB + SQLite)
```

---

## 学习路线图

```
数学知识 ──→ 验证器 ──→ Protocol 能力

概率论       conditional_probability.py
贝叶斯       bayesian_validation.py
数理统计     bootstrap.py, likelihood_ratio.py
随机过程     regime_detection.py (HMM)
时间序列     stationarity_test.py
机器学习     feature_importance.py
微观结构     order_flow_analysis.py
```

---

## 核心理念

> "学一个数学知识点，写一个验证器。
> 数学不是为了考试，而是为了让平台多一个能力。"

---

## 目标 (1年后)

```
Alpha Registry:
  Research:     120
  Candidate:     18
  Shadow:         6
  Production:     3
  Archived:      93
```
