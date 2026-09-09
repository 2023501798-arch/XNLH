# XNLH — Quantitative Trading Platform

> V26.4.14 | 2026-09-09 | 修复并发持仓上限配置注入断链缺陷 (commit 327751e: `RiskController` 默认值 2 且漏读 `risk_params['max_positions']`，导致 Top5 动态池只能同时持仓 2 只；已在 `quant/trading/risk.py` 与 `quant/trading/engine.py` 补齐动态注入并同步 `portfolio_manager.max_concurrent_positions`，单测与云端部署闭环 13/13 PASS) + 权益更新 (当前 797.39U / 44 笔平仓) + 100% 空仓备战今晚美股开盘窗
> V26.4.13 | 2026-09-08 | 首次 14 天股票池全自动轮换闭环 (ARM/MRVL/NBIS/SAMSUNG/SNDK 各 20% 装载生效) + 注册表状态过滤修复 (commit 603261e) + Breadth Gate 周二自动判定收敛 (58.56% 处 OFF 状态) + 权益更新 (当前 796.02U) + 生产环境平稳值守至周六 HL 割接 + 后备因子框架重构 (用户主导构思与定义)
> V26.4.12 | 2026-09-07 | Hyperliquid 基础设施加固(多DEX聚合/统一账户解析/股票代币物理隔离) + 可插拔因子标准模板(@FactorRegistry.register) + Rust PyO3 原生超算加速桥(quant_rs 编译落地, 滚动回测提速 56x 至 358ms, 逐比特物理同源) + 周六实盘换轨全链路闭环
> V26.4.11 | 2026-09-04 | 市场休市日历防御门禁 (Holiday Guard: NYSE/NASDAQ + KRX 官方休市日开仓拦截, 存量止损止盈照跑) + 废弃归档清理 (archive 移出工作区全量封存于 Git 提交库, 瘦身 252MB) + 门禁与测试用例同步 (101 tests 全绿)
> V26.4.10 | 2026-09-03 | Breadth Gate 周频定案收口(日检否决: 判定+恢复唯一周二窗, 触发与解锁都跟 12:00 UTC 管线节拍, 用户拍板"一觉睡到 09-08"; 7d 判定窗 × 14d 轮换同走周二节拍零冲突) + 面板服务区门禁状态行(0fda2c8, 读引擎镜像键) + MARKET\_TAGS 台账云端补齐(08-27\~09-03 真实逐日盈亏/行情标签, 权益 524.29→507.97U) + 一次性 backfill 脚本退役
> V26.4.9 | 2026-09-03 | Breadth Gate 全链路上线(引擎接线 commit 9980dda: run\_cycle preflight后读shadow\_state.breadth\_gate\_state, ON拦新开仓/持仓照管, 云端双向实测) + 判定自动化(step46周二12:00 UTC判定+镜像+Telegram) + 全宇宙数据保鲜(step15周二刷206标的alpha\_os) + 对账修复实战闭环(\_reconcile\_external\_exit入场时间过滤/拆单聚合/方向感知pnl, RECON幽灵单清零)
> V26.4.8 | 2026-09-02 | 渐进式 Rust 引擎量产落地(quant-rs 工作空间构建 / 纯 Rust SLTPEngine + Dual-Mode 开盘双模态信号生成器 / 回测耗时降至 163ms 提升 80x / Python vs Rust 双引擎 100% 逐笔同源对账工具 compare\_rust\_py.py 验证闭环)
> V26.4.7 | 2026-09-01 | 回测体系全域排雷收口(成交量门禁fail-closed化/直连真实alpha\_os.db/双源断言) + 标准官方回测基线锁死(+9.07%, $545.34) + 实盘回测孪生逐笔对账工具标准化(compare\_trades.py) + 四道门禁实证核验工具标准化(verify\_universe\_gates.py) + 9/8首轮全自动轮换与09-23判决会排期固化
> V26.4.6 | 2026-08-30 | 仓库卫生三轮审计闭环(双Agent报告审计: 抓捕报告失真/backup裁定/MARKET\_TAGS活台账归位) + 路径解析器统一排雷(\_has\_valid\_db >1KB幽灵库防御, DEC-20260830-01) + config纳入deploy增量与healthcheck MD5巡检 + stable-live重钉至已验证生产态(弃190U时代热修) + .qoder退追踪(179工具文件) + git identity修正
> V26.4.5 | 2026-08-30 | Dashboard Web 面板全量重构(2.5K 60fps 长安雪无缝动态背景 + Canvas落雪粒子 + 10% 超透晶体毛玻璃 + 扁平雪系排版 + 行情/双模态信号矩阵合一 + 电脑端抽屉Tab/手机端100%满宽自适应全展开 + 14D轮换池三联卡片化 + renderRisk防NaN防御)
> V26.4.4 | 2026-08-29 | run\_real 头注释除腐(桥接池/阿里云) + K线拉取连续失败 Telegram 可见性(DEC-20260829-01, fail-open 保留只加观测) + SYSTEM\_MANUAL 第七节流程图对齐 BarWatch/桥接池实盘 + deploy.py 云端收口(体检恢复 13/13)
> V26.4.3 | 2026-08-25 | 平仓Toast收益口径修正(含费净额+时序滑点兜底, 用户肉眼抓包) + 观察期评审点制度化(0923/满50笔) + 行情标签台账 + entry\_time修复部署闭环 + 双端大扫除 + Antigravity通道核验归档 + 交易模块死码考古(ws\_feed删/pool\_bridge确权) + BarWatch自动部署哨兵

## 项目定位与当前状态

美股/韩股开盘双模态信号 (流动性扫掠 + 放量突破) 的量化交易平台。**实盘运行中** (2026-08-24 重新注资，引擎自动捕获并活跃轮询)。**生产环境: 阿里云新加坡 8.219.7.110 (2026-08-29 自腾讯云迁入, SSH admin@:2222, 腾讯机已退役)**。2x 杠杆，标的由选股桥接驱动：当前池 **ARM/MRVL/NBIS/SAMSUNG/SNDK 各 20%** (v2 Top5, 2026-09-08 首次 14 天全自动轮换闭环生效; 14 天自动轮换保持周二 12:00 UTC 节拍不变)。Telegram 告警 (@XNLH\_bot) 已接通。风控并发: max\_positions=5 (信号全接, 2026-09-09 热修彻底打通运行时动态注入) + 连亏熔断 6 笔。全系统体检: `python quant/scripts/healthcheck.py` (13/13 全 PASS)。开闸审计: `python quant/scripts/fresh_start_audit.py` (入金前后点名全部静默拦截闸门)。当前 Breadth Gate **OFF** (2026-09-08 12:00 UTC 自动判定 B=58.56% 解封正常开仓)，**当前权益 797.39U (峰值 808.64U, 累计 44 笔平仓交易)**。生产平稳值守至周六 HL 集中割接上线。


**策略版本**: v2.0 (dual\_mode\_1h)，冻结参数 2026-08-15 (108 组稳健性扫描确认平原中心)。

**选股子项目与唯一官方基线**:

- `quant/universe/` — **AssetScore v2 三层选股引擎** (已冻结: Top 5 + 14D 轮换, 官方唯一全自动盲测基线: `+9.07%`, `$500 -> $545.34`, 含8月底死水崩盘期压力测试; 基线叠加 Breadth Gate 反事实过滤的系统级回测为 `+21.22%`, `$606.10` (样本内推演, 引用须标注口径, 见 reports/BREADTH_GATE_20260903.md §四))

**历史**: OI 因子策略 (oiv\_chg\_6h)、LLM 交易引擎、v3.0 金字塔选股架构、板块轮动选股 (selection/) 已全面弃用，相关模块已归档。

## 禁止事项 (铁律)

1. **禁止在工作区复活已弃用模块** — 历史废弃代码已移出工作树全量封存于 Git 提交历史中 (不再占用工作区目录)
2. **禁止跳过验证直接上线策略** — 回测 → Shadow → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止恢复 OI/LLM/v3.0/selection 模块** — 已全面弃用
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

## 目录结构 (2026-08-30 精简收口版)

```text
XNLH/
├── AGENTS.md                 ← WSL 原生执行铁律与核心量化准则
├── CLAUDE.md                 ← 项目全局总览、架构地图与更新日志
├── options-rs/               ← 期权 Rust 子系统 (已封存: 代码未验收未提交, 其能力宣称与回测结论一律不引用)
├── options/                  ← 期权 Python 原型与历史研究脚本库 (已封存, 参考/数据归档)
├── dca/                      ← DCA 定投系统 (独立项目, 当前休眠)
└── quant/
    ├── run_real.py           ← 实盘交易引擎入口 (阿里云生产主进程)
    ├── trading/              ← 核心实盘交易引擎 (23 个活跃模块, 含 pool_bridge/exit_rules/state/alert)
    ├── universe/             ← AssetScore v2 三层选股引擎 (已冻结, 生产库 universe.db, 14D 轮换)
    ├── backtest/             ← 永续合约回测引擎 (SLTPEngine)
    ├── research/             ← 策略研究基准脚本 (backtest_top3_1h / candidate_screener)
    ├── dashboard/            ← Web 仪表盘 (Flask: terminal_v6.html + panel.css + panel.js)
    ├── hl/                   ← Hyperliquid 去中心化 L1 子系统 (冷钱包自托管/Agent 签名/XYZ-美韩股标的/长久化模块, [DEC-20260906-01])
    ├── scripts/              ← 18 个标准化运维与检验脚本 (code_check / deploy / healthcheck / compare_trades / check_breadth ...)
    ├── data/                 ← 数据清洗工具与生产数据库 (alpha_os / stock_perp / trading_log)
    ├── config/               ← 配置目录 (paths / settings / market_calendar)
    ├── tests/                ← 单元与集成测试套件 (101 tests, 2026-09-04 全绿)
    ├── docs/                 ← 7 份核心活文档 + reports 历史报告库:
    │   ├── SYSTEM_MANUAL.md  ← 系统运维手册 (阿里云 + 服务 + 应急)
    │   ├── DECISIONS.md      ← 架构决策台账 (DEC-001 ~ 最新)
    │   ├── ROADMAP.md        ← 路线图与需求池
    │   ├── HL_MIGRATION_BACKLOG.md ← HL 迁移待办 + 周六割接 SOP + 用户主导后备因子路线图
    │   ├── MARKET_TAGS_202608.md ← 每日行情状态与观察期评审标签活台账
    │   ├── BACKTEST_ARCHITECTURE.md ← 回测架构规范
    │   ├── METHODOLOGY.md    ← 回测方法论、验证体系与工程卫生准则
    │   └── reports/          ← 历史专题报告归档 (BUG深审、迁移记录、风控模拟)
    ├── xnlh-real.service     ← systemd 实盘引擎服务单元
    ├── xnlh-dashboard.service← systemd Web 面板服务单元
    └── requirements.txt
```

## 导航地图

| 文档                                    | 内容                                 |
| ------------------------------------- | ---------------------------------- |
| `quant/docs/SYSTEM_MANUAL.md`         | 服务器信息、服务管理、策略参数、实盘流程、应急排查          |
| `quant/docs/METHODOLOGY.md`           | 回测方法论、策略验证体系、数据清洗与工程卫生准则           |
| `quant/docs/ROADMAP.md`               | 演进路线图、需求池、技术债与观察期评审点               |
| `quant/docs/MARKET_TAGS_202608.md`    | 每日行情状态与观察期评审标签活台账 (9/23 评审点必备)     |
| `quant/docs/DECISIONS.md`             | 架构设计决策记录 (DEC-001 \~ 最新) + 故障复盘台账  |
| `quant/docs/BACKTEST_ARCHITECTURE.md` | 永续合约回测架构与物理同源规范                    |
| `quant/docs/reports/`                 | 历史专题报告归档库 (BUG深审台账、服务器迁移记录、风控模拟推演) |
| `quant/universe/README.md`            | AssetScore v2 选股引擎清单 + 滚动盲测回测结果    |
| `quant/hyperliquid/README.md`         | Hyperliquid 去中心化 L1 子系统架构手册、安全规范与演进路线图 |
| `options/README.md`                   | 期权子项目架构、多腿策略、接口定义与快速上手 (已封存)       |
| `options/STRATEGY_GUIDE.md`           | 期权核心策略缺陷、有效防范与状态机轮动指南 (已封存)        |
| `quant/README.md`                     | quant 核心永续量化模块总览                   |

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
市场门禁   → scripts/check_breadth.py (B=全宇宙206标的站20日均占比; 三规则: B≥45%且7d≤-10pp且B≤55% → ON拦新开仓) + config/market_calendar.py (Holiday Guard: 09-07 美股劳动节等法定休市日开仓拦截, 存量止损止盈照跑); 周频定案: 判定+恢复唯一周二窗(step46, 12:00 UTC, 日检已否决)写kv+镜像trading_log.shadow_state, 引擎run_cycle读取(9980dda), 面板服务区有状态行; 08-20周期ON生效中(B=40.3%, needs_human), 09-08首判+重判, 09-23判决会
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
每日流水线 → run_daily.py (Step1 扫描 → Step1.5 数据保鲜 fail-closed → Step15 全宇宙206标的alpha_os增量 → 评估 → 评分 → 轮换 → 桥接 → Step46 面包度判定+引擎镜像+Telegram)
数据保鲜   → data_refresh.py (选股前 fapi 增量拉新: stock_perp 144股票型 + alpha_os 206全宇宙; assert_fresh 退市豁免, 宁可不选股不吃旧数据)
看结论     → quant/universe/README.md (模块清单 + 滚动盲测 + 纯ATR基线对比)

=== quant/scripts (运维与检验标准化脚本) ===
四道门禁核验 → verify_universe_gates.py | 实盘vs回测逐笔 → compare_trades.py | Py vs Rust 对账 → compare_rust_py.py
体检/部署 → healthcheck.py / deploy.py / code_check.py | 面包度复判 → check_breadth.py

=== options-rs / options (期权子系统, 已封存) ===
封存范围   → options-rs/ (Rust) + options/ (Python 原型): 代码保留在库但未验收、未提交
使用规则   → 勿引用其回测结论与能力描述, 勿投入实盘; 重启前提 = 先解决真实期权历史数据源
```

## 工作原则

1. **先验证再改代码** — 不用临时脚本，用系统工具
2. **证伪比优化重要** — 先证明策略有效，再优化参数
3. **简单优于复杂** — 清晰规则 > 复杂逻辑
4. **信号物理同源** — 回测与实盘共享 `build_dual_mode_opening_signal()`
5. **先本地后云端** — 先本地测试，再 SCP 上传，最后 MD5 校验

