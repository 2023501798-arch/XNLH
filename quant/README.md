# XNLH AlphaOS — Institutional Quantitative Trading Platform

> Version: V4.0 (Locked & Validated Production Build)  
> Timeframe: 6H Perpetual Futures (BTC, HYPE, ZEC)  
> Operational Mode: Live Hands-Off Observation & Weekly Expectancy Audit

---

## 🏛️ 1. 项目架构图 (Repository Architecture)

```text
d:\XNLH\quant\
├── README.md                           # 本项目主文档与目录指引
├── SYSTEM_MANUAL.md                    # 系统补充操作说明书与日常运维规范
├── requirements.txt                    # Python 依赖清单
│
├── alpha_os/                           # 核心编排调度器 (AlphaOS Orchestrator)
│   ├── run.py                          # 主入口 (单进程 fcntl.flock 锁)
│   └── heartbeat.py                    # 系统心跳与健康检查
│
├── backtest/                           # 离线回测引擎 (SLTPEngine)
│   ├── engine.py                       # 核心 SL/TP 双轨回测匹配引擎
│   └── compare_live_vs_backtest.py     # 实盘 vs 回测 1对1 自动化精度对账
│
├── analysis/                           # 机构级定量研究与工具库
│   ├── generate_research_tearsheet.py  # Expectancy 期望与出场归因分析
│   ├── rolling_expectancy_tracker.py   # Rolling 100/200 笔滚动期望追踪
│   ├── market_regime_analysis.py       # 市场状态 (Regime) 矩阵分析
│   ├── bootstrap_and_markov_analysis.py# Block Bootstrap 蒙特卡洛与马尔可夫矩阵
│   ├── sensitivity_and_attack_suite.py # 主动攻击测试与 42 组敏感性高原矩阵
│   └── edge_drift_and_freeze_audit.py  # 300 笔不重叠切片 Edge Drift 时间序列
│
├── research/                           # 机构级研究归档目录
│   ├── EXPERIMENT_SOP.md               # 实验四步法 (Rule A ~ Rule D) 标准流程
│   └── EXP_001_ALPHA_EDGE_AUDIT/       # 实验编号 001 归档报告
│       ├── Decision.md                 # 研发锁仓决议 (手离参数承诺)
│       ├── expectancy_and_bootstrap_report.md
│       └── attack_and_sensitivity_report.md
│
├── tests/                              # 自动化单元测试集 (PyTest)
│   └── test_regime_no_lookahead.py     # No-Lookahead 前视无泄漏单元测试 (Passed)
│
├── dashboard/                          # 实时全功能运维看板 (Flask / Terminal V4)
│   ├── app.py                          # 看板后端 API (Basic Auth + WebSockets)
│   └── templates/
│       └── terminal_v4.html            # 前端 Terminal V4 交互界面
│
└── trading/                            # 实盘挂载与风控防护
    ├── engine.py                       # 实盘下单与持仓挂载引擎
    └── risk.py                         # 5% 硬止损 & 移动止损 & 熔断风控
```

---

## ⚡ 2. 中央控制台调度 (Central Control Hub: `python control.py`)

系统提供了一键式交互中央控制台 [control.py](file:///d:/XNLH/quant/control.py)，无需记忆复杂脚本路径，直接在终端中运行：

```bash
# 1. 启动交互式中央控制台菜单
python control.py

# 2. 或直接带参数一键运行指定功能：
python control.py audit        # 运行实盘 vs 回测 1对1 精度对账
python control.py rolling      # 运行 Rolling 100/200 笔期望与 PF 追踪
python control.py bootstrap    # 运行 Block Bootstrap 10,000 次抽样
python control.py attack       # 运行 敏感性高原与主动攻击测试
python control.py test         # 运行 No-Lookahead 单元测试
```

---

## 📌 3. 研发锁仓与毕业标准 (Governance & Freeze Rules)

根据 [Decision.md](file:///d:/XNLH/quant/research/EXP_001_ALPHA_EDGE_AUDIT/Decision.md) 决议：
- **手离参数承诺**：在实盘运行满 300 ~ 500 笔之前，坚决不上调或下调策略参数。
- **改参 SOP**：遵循 [EXPERIMENT_SOP.md](file:///d:/XNLH/quant/research/EXPERIMENT_SOP.md)，无 `Hypothesis.md` 严禁改动生产代码。
- **系统补充说明书**：参见 [SYSTEM_MANUAL.md](file:///d:/XNLH/quant/SYSTEM_MANUAL.md)。

---

> **Status**: ONLINE (LIVE) — Locked & Maintained by XNLH Quant Team
