# XNLH — Quantitative Trading Platform

> V26.4.5 | 2026-08-30 | Dashboard Web 面板全量重构(2.5K 60fps 长安雪无缝动态背景 + Canvas落雪粒子 + 10% 超透晶体毛玻璃 + 扁平雪系排版 + 行情/双模态信号矩阵合一 + 电脑端抽屉Tab/手机端100%满宽自适应全展开 + 14D轮换池三联卡片化 + renderRisk防NaN防御)
> V26.4.4 | 2026-08-29 | run_real 头注释除腐(桥接池/阿里云) + K线拉取连续失败 Telegram 可见性(DEC-20260829-01, fail-open 保留只加观测) + SYSTEM_MANUAL 第七节流程图对齐 BarWatch/桥接池实盘 + deploy.py 云端收口(体检恢复 13/13)
> V26.4.3 | 2026-08-25 | 平仓Toast收益口径修正(含费净额+时序滑点兜底, 用户肉眼抓包) + 观察期评审点制度化(0923/满50笔) + 行情标签台账 + entry_time修复部署闭环 + 双端大扫除 + Antigravity通道核验归档 + 交易模块死码考古(ws_feed删/pool_bridge确权) + BarWatch自动部署哨兵

## 项目定位与当前状态

美股/韩股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。**实盘运行中** (2026-08-24 重新注资 524.29 USDT，引擎自动捕获并活跃轮询)。**生产环境: 阿里云新加坡 8.219.7.110 (2026-08-29 自腾讯云迁入, SSH admin@:2222, 腾讯机已退役)**。2x 杠杆，标的由选股桥接驱动：当前池 DRAM/KORU/LITE/ORCL/SAMSUNG 各 20% (v2 Top5, 2026-08-26 轮换生效; 首次全自动轮换 2026-09-08)，14 天自动轮换 (周二 12:00 UTC 选股 → 12:30 UTC 握手守卫重载)。Telegram 告警 (@XNLH_bot) 已接通。风控并发: max_positions=5 (信号全接) + 连亏熔断 6 笔 (均 2026-08-23 用户指令)。全系统体检: `python quant/scripts/healthcheck.py`。开闸审计: `python quant/scripts/fresh_start_audit.py` (入金前后点名全部静默拦截闸门)。2026-08-24 开闸实测: 审计 G1-G6 全 PASS + 体检 14/14 全 PASS, 云端与本地代码一致。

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
5. **禁止在 Windows PowerShell/CMD 裸跑命令** — 所有测试、体检、回测与 Python 脚本必须在 WSL (Ubuntu-24.04) 环境下执行

## 运行与执行环境规范 (WSL 原生标准)

> **环境铁律**: 本项目运行在 Linux (Ubuntu-24.04) 原生环境。Windows 路径 `D:\XNLH` 实时映射为 WSL 路径 `/mnt/d/XNLH`。

- **AI Agent 执行指令规范**:
  - 如果 Agent 运行在 Windows 宿主环境，执行终端命令必须通过 WSL 桥接：
    ```bash
    wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "<命令>"
    ```
  - WSL 内部已配置就绪 Python 虚拟环境 `~/xnlh-venv`，`python` / `pytest` / `pip` 均已在全局 `PATH` 中就绪。
- **系统核心原则**:
  - 量化系统内部只有一个时区：**UTC**。
  - 回测引擎与实盘引擎信号生成代码必须是同一函数、同一文件。
  - 实盘代码第一行永远是获取进程锁 (`flock`)。
  - 关键状态（资金、持仓、峰值价格）变更后必须立即写入数据库持久化。
  - 云上服务器跟本地保持平行：先在本地完成后，再上传云端。

## 目录结构 (2026-08-23)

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
│   ├── trading/              ← 核心交易引擎 (23 个模块, 含 pool_bridge/exit_rules/state)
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
│   │   ├── data_refresh.py    ← 选股前数据保鲜 (fapi增量拉新+assert_fresh fail-closed)
│   │   ├── universe.db       ← 选股引擎数据库
│   │   └── README.md          ← 模块清单 + 滚动盲测结果
│   ├── selection/            ← v3.0 选股雷达模块 (研究阶段)
│   │   ├── sector_radar.py   ← 行业轮动雷达
│   │   ├── stock_ranker.py   ← 动量能量打分
│   │   ├── position_sizer.py ← 动态仓位配置
│   │   ├── taxonomy.py       ← 行业分类映射
│   │   └── ...               ← universe_selector/premarket_scanner/run_daily_selection
│   ├── dashboard/            ← Web 面板 (Flask; 2026-08-29 解耦: templates/terminal_v6.html 208行骨架 + static/css/panel.css 外观 + static/js/panel.js 逻辑)
│   ├── scripts/              ← 运维脚本 (14 个: code_check 一键门禁 / deploy 一键部署, 自动收编 trading/*.py / healthcheck 一键体检 / fresh_start_audit 开闸闸门审计 / testnet_rehearsal 测试网全链演练 / risk_envelope_sim 风险包络模拟 / heartbeat_real 心跳 / verify_integration / oos_parity / screener_weekly / shadow_dual_mode / _server_freshness_gate / _server_rotation_guard / _server_migrate)
│   ├── data/                 ← 数据工具 (data_cleaner + master_fetch + market_store + market_calendar)
│   ├── docs/                 ← 文档 (7 个活跃, 含 BUG_AUDIT_20260823 深审台账)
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
| `quant/docs/BUG_AUDIT_20260823.md` | 三路深审发现台账与处置 (P0/P1 全闭环记录) |
| `quant/universe/README.md` | AssetScore v2 模块清单 + 滚动盲测结果 |
| `options/README.md` | 期权子项目模块架构 + 快速上手 |
| `options/STRATEGY_GUIDE.md` | 期权核心策略缺陷、有效防范与状态机轮动指南 |
| `options/HANDOVER.md` | 期权子项目交接文档 (完整状态) |
| `quant/selection/MODULE.md` | v3.0 选股雷达模块清单 |

## Agent 快速上手

1. 读 `docs/SYSTEM_MANUAL.md` 了解策略参数和信号逻辑
2. 读 `docs/DECISIONS.md` 了解设计决策历史
3. 运行 `python data/data_cleaner.py status` 查看数据状态
4. 运行 `python quant/scripts/healthcheck.py --quick` 秒级全系统体检 (云端服务/池/数据/代码一致性)

## 上下文地图

```
=== quant (永续合约) ===
改交易参数 → strategy_config.py + backtest/presets.py (两侧同步) → SYSTEM_MANUAL.md → DECISIONS.md
修信号逻辑 → signal_builder.py → alpha_engine.py → engine.py
回测验证   → backtest/ (架构: docs/BACKTEST_ARCHITECTURE.md; 参数: presets.py) → research/ → DECISIONS.md
数据清洗   → data/data_cleaner.py → data/alpha_os.db
改面板     → dashboard/app.py → templates/terminal_v6.html (v6.3: 随池轮换读 pool_symbols 表; 熔断状态/策略参数经 /api/engine_config 读引擎运行真相, 勿再硬编码标的与策略数值)
运维操作   → SYSTEM_MANUAL.md → scripts/ (deploy.py 一键部署 / healthcheck.py 一键体检)
本地终端   → python run_terminal.bat → http://127.0.0.1:8088 (Alpha Pro 只读参考件 — 休眠备件: 平时不维护不加功能, 万一启用才投入; 唯一作战面板 = :5002; 定位记录见 quant/docs/DECISIONS.md 2026-08-24)

=== quant/universe (AssetScore v2 三层选股, 已冻结) ===
选股逻辑   → asset_score_v2.py (三层: LongTerm rank → Recent Health → ATR 链式重排 → Top 5)
滚动盲测   → rolling_backtest.py (无前视, --mode v2 --pool 5 --days 14)
评估引擎   → rolling_engine.py (SLTPEngine 物理同源, 30D/60D/90D)
评分体系   → quality_scorer.py (Q=6因子加权 + Trend=回归斜率 + Lifecycle=7状态)
当日特征   → context_features.py (ATR/EMA/Vol 等 5 因子, OOS 验证后只用 ATR)
轮换机制   → registry.py (状态机 + 滞后, momentum_score 排序)
每日流水线 → run_daily.py (Step1 扫描 → Step1.5 数据保鲜 fail-closed → 评估 → 评分 → 轮换 → 桥接 → 报告)
数据保鲜   → data_refresh.py (选股前 fapi 增量拉新 + assert_fresh 退市豁免, 宁可不选股不吃旧数据)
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
