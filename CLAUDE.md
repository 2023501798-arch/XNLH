# XNLH — Quantitative Trading Platform

> V22.0 | 2026-08-21 | MomentumSelector 选股 + 滚动盲测回测 + Universe 子项目整理

## 项目定位与当前状态

美股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。当前处于 **Real 引擎运行阶段** (525 USDT)，2x 杠杆，标的 SNDK (75%) + SPCX (25%)。Telegram 告警 (@XNLH_bot) 已接通。

**策略版本**: v2.0 (dual_mode_1h)，冻结参数 2026-08-15 (108 组稳健性扫描确认平原中心)。

**选股子项目**:
- `quant/universe/` — **MomentumSelector 动量选股引擎** (核心发现: 正期望次数 × 平均Exp 排序选 Top 10 有效, 滚动盲测 500U→757U +51.54%, MDD -5.24%, 13/15 周盈利)
- `selection/` (板块轮动) + `quant/selection/` (v3.0 选股雷达) — 研究回测阶段，参数未冻结

**历史**: OI 因子策略 (oiv_chg_6h)、LLM 交易引擎、v3.0 金字塔选股架构已全面弃用，相关模块已归档。

## 禁止事项 (铁律)

1. **禁止修改 archive 目录** — 归档目录只读
2. **禁止跳过验证直接上线策略** — 回测 → Shadow → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止恢复 OI/LLM/v3.0 模块** — 已全面弃用，不要从 archive 恢复

## 目录结构 (2026-08-21)

```
XNLH/
├── dca/                     ← DCA 定投系统 (独立项目)
├── options/                 ← 币安欧式期权子项目
│   ├── client.py            ← 期权 API 客户端
│   ├── pricing.py            ← Black-Scholes 定价 + Greeks
│   ├── analysis.py           ← IV 分析 (Smile/Skew/Term/Rank)
│   ├── backtest/             ← 期权回测引擎 (7 文件, 多腿组合)
│   │   ├── engine.py         ← 逐日事件驱动引擎
│   │   ├── strategies.py     ← 7 种策略信号 (回测/实盘共用)
│   │   └── ...               ← position/iv_surface/margin/stats
│   ├── data/                 ← 数据存储
│   ├── HANDOVER.md           ← 交接文档
│   └── README.md             ← 模块导航
├── selection/               ← 板块轮动选股子项目 (研究阶段)
│   ├── config.py            ← 板块映射 + 上市日期 + 风控参数
│   ├── sector_screener.py   ← 板块扫描器 (动量+排名)
│   ├── binance_filter.py    ← 币安可交易性过滤
│   ├── rotation_engine.py   ← 轮动选股引擎
│   ├── backtest.py           ← 双口径回测 (RAW/RISK + 敏感性扫描)
│   ├── stock_perp.db         ← 币安股票永续 1H K线 (144 标的)
│   └── run.py                ← 入口脚本
├── quant/
│   ├── trading/              ← 核心交易引擎 (21 个模块)
│   ├── backtest/             ← 永续合约回测引擎 (SLTPEngine)
│   ├── research/             ← 策略研究 (2 个 v2.0 基准脚本)
│   │   ├── backtest_top3_1h.py
│   │   └── candidate_screener.py
│   ├── universe/             ← MomentumSelector 动量选股引擎 (研究阶段)
│   │   ├── config.py         ← 路径/评分权重/状态门槛/轮换参数
│   │   ├── momentum_selector.py ← 动量选股: 正期望次数 × 平均Exp → Top N
│   │   ├── rolling_backtest.py  ← 标准滚动盲测回测 (无前视)
│   │   ├── rolling_engine.py    ← SLTPEngine 物理同源评估 (30D/60D/90D)
│   │   ├── quality_scorer.py    ← Asset Quality Score (6因子) + Trend + Lifecycle
│   │   ├── registry.py          ← 状态机 + 滞后轮换
│   │   ├── taxonomy.py          ← 经济因子分类 (20 簇 + 144 标的描述)
│   │   ├── validate_prediction_expanded.py ← 16 评估日扩大盲测
│   │   ├── prediction_validation_expanded.csv ← 盲测数据源 (3793 行)
│   │   └── ...                  ← db/models/scanner/report/run_daily
│   ├── selection/            ← v3.0 选股雷达模块 (研究阶段)
│   │   ├── sector_radar.py   ← 行业轮动雷达
│   │   ├── stock_ranker.py   ← 动量能量打分
│   │   ├── position_sizer.py ← 动态仓位配置
│   │   ├── taxonomy.py       ← 行业分类映射
│   │   └── ...               ← universe_selector/premarket_scanner/run_daily_selection
│   ├── dashboard/            ← Web 面板 (Flask + terminal_v6.html)
│   ├── scripts/              ← 运维脚本 (3 个: oos_parity / screener_weekly / shadow_dual_mode)
│   ├── data/                 ← 数据工具 (data_cleaner + master_fetch + market_calendar)
│   ├── docs/                 ← 文档 (6 个活跃)
│   ├── config/               ← 配置
│   ├── tests/                ← 测试
│   ├── archive/              ← 所有历史归档 (只读)
│   └── requirements.txt
└── CLAUDE.md                 ← 本文件
```

## 导航地图

| 文档 | 内容 |
|------|------|
| `quant/docs/SYSTEM_MANUAL.md` | 服务器信息、服务管理、策略参数、信号逻辑 |
| `quant/docs/METHODOLOGY.md` | 回测方法论、验证体系 |
| `quant/docs/ROADMAP.md` | 路线图、需求池、技术债 |
| `quant/docs/DECISIONS.md` | 设计决策记录 + 故障复盘台账 |
| `quant/docs/HYGIENE.md` | 仓库卫生规范 |
| `quant/universe/README.md` | MomentumSelector 模块清单 + 滚动盲测结果 |
| `selection/RESEARCH_NOTES.md` | MomentumSelector 发现 + 事前验证 + 工程化 + 滚动盲测 |
| `options/README.md` | 期权子项目模块架构 + 快速上手 |
| `options/HANDOVER.md` | 期权子项目交接文档 (完整状态) |
| `selection/README.md` | 板块轮动选股子项目 (回测结论 + 已知局限) |
| `quant/selection/MODULE.md` | v3.0 选股雷达模块清单 |

## Agent 快速上手

1. 读 `docs/SYSTEM_MANUAL.md` 了解策略参数和信号逻辑
2. 读 `docs/DECISIONS.md` 了解设计决策历史
3. 运行 `python data/data_cleaner.py status` 查看数据状态

## 上下文地图

```
=== quant (永续合约) ===
改交易参数 → strategy_config.py + backtest/presets.py (两侧同步) → SYSTEM_MANUAL.md → DECISIONS.md
修信号逻辑 → signal_builder.py → alpha_engine.py → engine.py
回测验证   → backtest/ (架构: docs/BACKTEST_ARCHITECTURE.md; 参数: presets.py) → research/ → DECISIONS.md
数据清洗   → data/data_cleaner.py → data/alpha_os.db
改面板     → dashboard/app.py → templates/terminal_v6.html (旧版, Data Freshness 只看 UNIVERSE)
运维操作   → SYSTEM_MANUAL.md → scripts/

=== quant/universe (动量选股, 研究阶段) ===
选股逻辑   → momentum_selector.py (正期望次数 × 平均Exp → Top N)
滚动盲测   → rolling_backtest.py (无前视, --pool 10 --days 7, 可配置)
评估引擎   → rolling_engine.py (SLTPEngine 物理同源, 30D/60D/90D)
评分体系   → quality_scorer.py (Q=6因子加权 + Trend=回归斜率 + Lifecycle=7状态)
轮换机制   → registry.py (状态机 + 滞后, momentum_score 排序)
每日流水线 → run_daily.py (扫描→评估→评分→轮换→报告)
盲测数据   → prediction_validation_expanded.csv (16 评估日, rolling_backtest.py 数据源)
看结论     → selection/RESEARCH_NOTES.md (核心发现 + 完整对比表 + 滚动盲测结果)

=== selection (板块轮动选股, 研究阶段) ===
跑选股     → selection/run.py (scan/select/backtest)
改风控参数 → selection/config.py (SL/TP/隔离期, 未冻结)
回测验证   → selection/backtest.py (双口径 RAW/RISK + 敏感性扫描)
看结论     → selection/README.md (回测结论 + 已知局限 + 下一步)

=== quant/selection (v3.0 选股雷达, 研究阶段) ===
行业雷达   → sector_radar.py (50%动量 + 30%广度 + 20%放量)
个股打分   → stock_ranker.py (Ret1D/VolSurge/TrendDist)
仓位配置   → position_sizer.py (aggressive_stepped)

=== options (欧式期权) ===
回测策略   → options/backtest/engine.py + strategies.py → verify.py
写新策略   → options/backtest/strategies.py (遵循统一信号签名)
改 IV 模型 → options/backtest/iv_surface.py (切换 IVMode)
改定价公式 → options/pricing.py
拉实时数据 → options/client.py
分析 IV    → options/analysis.py
```

## 工作原则

1. **先验证再改代码** — 不用临时脚本，用系统工具
2. **证伪比优化重要** — 先证明策略有效，再优化参数
3. **简单优于复杂** — 清晰规则 > 复杂逻辑
4. **信号物理同源** — 回测与实盘共享 `build_dual_mode_opening_signal()`
5. **先本地后云端** — 先本地测试，再 SCP 上传，最后 MD5 校验
