# XNLH — Quantitative Trading Platform

> V22.0 | 2026-08-22 | AssetScore v2 三层选股冻结 + 链式重排恢复 + Sharpe年化修复 + 系统清理

## 项目定位与当前状态

美股/韩股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。**账户已清零，待重新入金** (引擎空转，入金后自动恢复交易，无需重启)。2x 杠杆，标的由选股桥接驱动：当前池 AAOI/KORU/NBIS/SAMSUNG/SKHYNIX 各 20% (v2 Top5, 2026-08-22 切换)，14 天自动轮换 (周二 12:00 UTC 选股 → 12:30 UTC 引擎重载)。Telegram 告警 (@XNLH_bot) 已接通。

**策略版本**: v2.0 (dual_mode_1h)，冻结参数 2026-08-15 (108 组稳健性扫描确认平原中心)。

**选股子项目**:
- `quant/universe/` — **AssetScore v2 三层选股引擎** (已冻结: Top 5 + 14D 轮换, 滚动盲测 +27.57%, MDD -6.41%, Sharpe 5.842, Calmar 23.04 — U-1 去重叠口径 2026-08-22; 对基线: momentum +4.66% / 纯ATR +0.58%)
- `quant/selection/` (v3.0 选股雷达) — 研究回测阶段，参数未冻结

**历史**: OI 因子策略 (oiv_chg_6h)、LLM 交易引擎、v3.0 金字塔选股架构、板块轮动选股 (selection/) 已全面弃用，相关模块已归档。

## 禁止事项 (铁律)

1. **禁止修改 archive 目录** — 归档目录只读
2. **禁止跳过验证直接上线策略** — 回测 → Shadow → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止恢复 OI/LLM/v3.0/selection 模块** — 已全面弃用，不要从 archive 恢复

## 目录结构 (2026-08-22)

```
XNLH/
├── dca/                     ← DCA 定投系统 (独立项目)
├── options/                 ← 币安欧式期权子项目
│   ├── client.py            ← 期权 API 客户端
│   ├── pricing.py            ← Black-Scholes 定价 + Greeks
│   ├── analysis.py           ← IV 分析 (Smile/Skew/Term/Rank)
│   ├── backtest/             ← 期权回测引擎 (7 文件, 多腿组合)
│   │   ├── engine.py         ← 逐日事件驱动引擎
│   │   ├── strategies.py     ← 11 种策略信号 (回测/实盘共用)
│   │   └── ...               ← position/iv_surface/margin/stats
│   ├── data/                 ← 数据存储
│   ├── HANDOVER.md           ← 交接文档
│   └── README.md             ← 模块导航
├── quant/
│   ├── trading/              ← 核心交易引擎 (21 个模块)
│   ├── backtest/             ← 永续合约回测引擎 (SLTPEngine)
│   ├── research/             ← 策略研究 (2 个 v2.0 基准脚本)
│   │   ├── backtest_top3_1h.py
│   │   └── candidate_screener.py
│   ├── universe/             ← AssetScore v2 三层选股引擎 (已冻结)
│   │   ├── config.py         ← 路径/评分权重/状态门槛/轮换参数/ASSET_SCORE_V2
│   │   ├── asset_score_v2.py ← 三层选股: LongTerm rank + Recent Health + ATR 链式重排
│   │   ├── rolling_backtest.py ← 标准滚动盲测回测 (无前视, --mode momentum/v2/atr)
│   │   ├── rolling_engine.py  ← SLTPEngine 物理同源评估 (30D/60D/90D)
│   │   ├── momentum_selector.py ← 旧版动量选股: 正期望次数 × 平均Exp → Top N
│   │   ├── quality_scorer.py  ← Asset Quality Score (6因子) + Trend + Lifecycle
│   │   ├── context_features.py ← 当日特征存储 (ATR/EMA/Vol 等 5 因子)
│   │   ├── registry.py        ← 状态机 + 滞后轮换
│   │   ├── taxonomy.py       ← 经济因子分类 (20 簇 + 144 标的描述)
│   │   ├── db.py / models.py  ← 数据库层 + 数据模型
│   │   ├── report.py / run_daily.py ← 报告 + 每日流水线
│   │   ├── universe.db       ← 选股引擎数据库
│   │   └── README.md          ← 模块清单 + 滚动盲测结果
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
| `quant/universe/README.md` | AssetScore v2 模块清单 + 滚动盲测结果 |
| `options/README.md` | 期权子项目模块架构 + 快速上手 |
| `options/STRATEGY_GUIDE.md` | 期权核心策略缺陷、有效防范与状态机轮动指南 |
| `options/HANDOVER.md` | 期权子项目交接文档 (完整状态) |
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
改面板     → dashboard/app.py → templates/terminal_v6.html (v6.2: 全面板随池轮换, 标的读 pool_symbols 表, 勿再硬编码标的)
运维操作   → SYSTEM_MANUAL.md → scripts/

=== quant/universe (AssetScore v2 三层选股, 已冻结) ===
选股逻辑   → asset_score_v2.py (三层: LongTerm rank → Recent Health → ATR 链式重排 → Top 5)
滚动盲测   → rolling_backtest.py (无前视, --mode v2 --pool 5 --days 14)
评估引擎   → rolling_engine.py (SLTPEngine 物理同源, 30D/60D/90D)
评分体系   → quality_scorer.py (Q=6因子加权 + Trend=回归斜率 + Lifecycle=7状态)
当日特征   → context_features.py (ATR/EMA/Vol 等 5 因子, OOS 验证后只用 ATR)
轮换机制   → registry.py (状态机 + 滞后, momentum_score 排序)
每日流水线 → run_daily.py (扫描→评估→评分→轮换→报告)
看结论     → quant/universe/README.md (模块清单 + 滚动盲测 + 纯ATR基线对比)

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
