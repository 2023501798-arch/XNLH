---
doc_id: CON-001
title: XNLH 平台全局宪法与架构总则
type: constitution
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-15T11:35:00Z
supersedes: null
related:
  - AGENTS.md
  - quant/docs/STATUS.md
---

# XNLH — 模块化多资产量化交易与投研平台 (Quantitative Trading Platform)

> **现行生产基线 (V26.5.1)**: 纯 Rust 生产双引擎 (`xnlh-real` + `xnlh-ops`) 全面接管云端实盘交易与定时运维；Python 冻结为因子投研沙盒与同源对账基准；Go (`xnlh-ctl`) 承接机动管控与第三反对账。
> 历史版本发布战报 (V26.4.3 ~ V26.5.1 共 25 轮) 已集中归档至 [archive/docs/CHANGELOG_HISTORY.md](archive/docs/CHANGELOG_HISTORY.md)。


## 项目定位与系统架构

**XNLH** 是一个面向多资产（美股/韩股代币化永续合约、主流加密资产）的企业级**模块化量化交易与投研平台**。
平台底层提供标准化的执行引擎、风控状态机、动态资产池发现与轮换、物理同源回测引擎、独立因子研发沙盒以及实时监控面板；支持策略因子即插即用（Pluggable Alpha Factors），杜绝将平台绑定于任何单一交易策略。

### 核心架构组成
1. **纯 Rust 生产核心 (`quant-rs/`)**: 线上唯一生效的生产交易引擎（`xnlh-real`，常驻 systemd，内存 20.2MB）与标准化运维工具链（`xnlh-ops`：`breadth`/`refresh`/`heartbeat`/`reconcile`/`rotate`），提供高性能、毫秒级风控出场与确定性状态流转。
2. **策略因子容器 (`quant-rs/crates/signal-builder/`)**: 基于 `SignalFactor` trait 的即插即用因子架构。现役因子为 `dual_mode_1h`（开盘真突破动量策略，停用 Mode A，纯 Mode B 真突破），支持参数化注入与多因子扩展。
3. **资产池与状态轮换 (`quant-rs/crates/universe-engine/`, Rust + Python 历史参考)**: `AssetScore v2` 三层打分体系（长期趋势、近期健康度含 T-74 样本豁免、ATR 链式重排）与七态慢速轮换状态机（`UNSEEN` → `QUALIFIED` → `SHADOW` → `PRODUCTION` → `DECAY` → `QUARANTINE`）。已完成 Rust 全链 100% 同源对齐（`DEC-20260925-02` 废止旧不等价判定），`xnlh-ops rotate --full` 具备独立运行能力，待下周二（2026-09-29 12:15 UTC）正式接管生产轮换。Python `quant/universe/run_daily.py` 保留作历史对照基线。
4. **历史基准与只读保留层 (`quant/`)**: 
   - `quant/dashboard/`: 只读运维 Web 监控面板（端口 5002，直读 SQLite）。
   - `quant/research/`: 独立量化投研沙盒，提供 `factor_lab.py`（IC/IR/分层）与四道量化硬门禁。
   - `quant/scripts/`: 双端物理同源对账门禁（`compare_rust_py.py`、`verify_ops_parity.py`）及部署辅助。
   - `quant/trading/` / `quant/universe/`: 冻结作为历史测试（243 单测）与跨语言对账参考，严禁作为生产进程运行。


### 生产环境与实时观测准则
- **生产宿主**: 阿里云新加坡独立服务器 (`admin@8.219.7.110:2222`)，由 systemd 托管 `xnlh-real` 与 `xnlh-dashboard`。
- **瞬态数据物理隔离铁律**: 资金净值、当日浮盈浮亏、累计成交笔数、当前股票池标的与面包度数值属于**运行账本数据（Runtime Ledger）**，单一事实源存储于生产数据库 `quant/data/trading_log.db` 与 `universe.db`，**严禁硬编码在任何静态架构文档中**。
- **系统真实状态观测入口**:
  ```bash
  # 1. 一键全系统体检 (服务/池状态/数据保鲜/代码MD5同源)
  python quant/scripts/healthcheck.py --quick
  # 2. 实盘逐笔对账单
  python quant/scripts/compare_trades.py --limit 15
  # 3. 实时 Web 监控作战面板
  http://8.219.7.110:5002
  ```

## 禁止事项 (铁律)

1. **禁止在工作区复活已弃用模块** — 历史废弃代码已移出工作树全量封存于 Git 提交历史中 (不再占用工作区目录)
2. **禁止跳过验证直接上线策略** — 回测 → Shadow → 实盘
3. **禁止事后加过滤器** — 必须作为新假设重新验证
4. **禁止恢复 OI/LLM/v3.0/selection 模块** — 已全面弃用
5. **禁止在 Windows PowerShell/CMD 裸跑命令** — 所有测试、体检、回测与 Python 脚本必须在 WSL (Ubuntu-24.04) 环境下执行

## 运行与执行环境规范 (WSL 原生标准)

> **环境铁律**: 本项目运行在 Linux (Ubuntu-24.04) 原生环境。Windows 路径 `D:\XNLH` 实时映射为 WSL 路径 `/mnt/d/XNLH`。
> 所有测试、体检、回测与 Python 脚本**严禁在 Windows PowerShell/CMD 裸跑**，必须经由 WSL 桥接执行：
> `wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && <命令>"`
> 完整环境规范、Python 虚拟环境 (`~/xnlh-venv`) 与标准运维命令单一事实源参见 [AGENTS.md](AGENTS.md) (CON-002)。

## 目录结构 (现行标准分层)

```text
XNLH/
├── AGENTS.md                 ← WSL 原生执行铁律与核心量化准则 (CON-002)
├── CLAUDE.md                 ← 平台全局宪法、架构地图与治理基线 (CON-001)
├── GEMINI.md                 ← 协作准则与沟通铁律 (CON-003)
├── quant-rs/                 ← Rust 生产核心 (xnlh-real 实盘引擎 + xnlh-ops 运维工具链)
├── quant-go/                 ← Go 机动管控与第三方运维工具集 (xnlh-ctl)
├── quant/                    ← Python 投研沙盒、只读监控面板与同源对账门禁
│   ├── dashboard/            ← 只读 Web 监控作战面板 (端口 5002)
│   ├── research/             ← 策略因子研发沙盒 (Factor Lab / 四道门禁)
│   ├── scripts/              ← 物理同源对账、部署辅助与一键体检门禁 (29 个活跃脚本)
│   ├── trading/              ← (冻结参考) 交易领域历史基准与单测
│   ├── universe/             ← (冻结参考) AssetScore v2 选股引擎基准 (universe.db)
│   ├── backtest/             ← (冻结参考) 永续合约回测基准 (SLTPEngine)
│   ├── hl/                   ← Hyperliquid L1 接口与账户规范
│   ├── data/                 ← 本地 SQLite 数据与时序存储 (alpha_os.db / trading_log.db)
│   ├── services/             ← 生产系统服务单元配置模板 (xnlh-*.service / logrotate 等)
│   └── docs/                 ← 平台规范与现行活文档 (INDEX.md 全局索引)
└── archive/                  ← 历史冷归档
    ├── docs/                 ← 早期决策/看板/发布战报/专项报告归档
    ├── reports/              ← 历史阶段报告与交接底稿
    ├── legacy_options/       ← 历史期权 Python 原型归档
    ├── legacy_options_rs/    ← 历史期权 Rust 子系统归档
    └── legacy_dca/           ← 历史 OKX 定投系统归档
```

## 导航地图

| 文档                                    | 内容                                 |
| ------------------------------------- | ---------------------------------- |
| `quant/docs/SYSTEM_MANUAL.md`         | 服务器信息、服务管理、策略参数、实盘流程、应急排查          |
| `quant/docs/METHODOLOGY.md`           | 回测方法论、策略验证体系、数据清洗与工程卫生准则           |
| `quant/docs/ROADMAP.md`               | 演进路线图、需求池、技术债与观察期评审点               |
| `quant/docs/RUST_ENGINE_CONTRACT.md`  | Rust 实盘引擎架构契约 (RUST-CONTRACT-001, 10 条 + 方向范围) |
| `quant/docs/GO_OPS_CONTRACT.md`       | Go 外测运维工具架构与红线契约 (GO-CONTRACT-001)        |
| `quant/docs/DECISIONS.md`             | 活跃架构设计决策记录 (DEC-001 ~ 最新) + 故障复盘台账   |
| `quant/docs/TASK_BOARD.md`            | 活跃项目任务总看板与模型交接港 (TSK-001)             |
| `quant/docs/STATUS.md`                | 生产基线现行状态快照 (STA-001)                      |
| `quant/docs/BACKTEST_ARCHITECTURE.md` | 永续合约回测架构与物理同源规范                    |
| `archive/docs/RUNBOOK_SHORT_ROLLOUT.md` | (已归档) 做空观察期 SOP (RUN-003): 部署陷阱与回滚      |
| `archive/docs/CHANGELOG_HISTORY.md`   | (已归档) 平台历史 25 轮版本发布战报记录 (LOG-001)    |
| `archive/reports/`                    | 历史专题报告归档库 (BUG深审台账、服务器迁移记录等)    |
| `quant/universe/README.md`            | AssetScore v2 选股引擎清单 + 滚动盲测回测结果    |
| `quant/hl/README.md`                  | Hyperliquid 去中心化 L1 子系统架构手册与演进路线图    |
| `quant/trading/README.md`             | 核心实盘交易引擎架构、状态机、风控与 Broker 规范    |
| `quant/research/README.md`            | 独立投研沙盒、Factor Lab 因子体检与四道准入门禁标准 |
| `quant-rs/README.md`                  | Rust 孪生引擎、PyO3 桥接与高性能计算规范         |
| `quant-go/README.md`                  | Go 外测机动管控与统一运维工具集规范 (MOD-013)      |
| `quant/README.md`                     | quant 核心量化投研与执行平台总览                   |

## Agent 快速上手

1. 读 `docs/SYSTEM_MANUAL.md` 了解生产运维与服务部署规程
2. 读 `docs/DECISIONS.md` 了解系统架构设计决策历史
3. 运行 `python data/data_cleaner.py status` 查看数据清洗状态
4. 运行 `python quant/scripts/healthcheck.py --quick` 秒级全系统体检 (云端服务/池/数据/代码一致性)

## 上下文地图

```
=== quant (核心交易与平台服务) ===
改交易参数 → strategy_config.py + backtest/presets.py (两侧参数哈希同步) → SYSTEM_MANUAL.md → DECISIONS.md
改策略因子 → trading/factors/ (继承 BaseFactor 并注册至 FactorRegistry) → alpha_engine.py → engine.py
市场门禁   → scripts/check_breadth.py (大盘 20 日线宽度门禁同源蓝本; 生产判定由 Rust xnlh-ops breadth 每日 07:15 UTC --refresh --write 驱动 [2026-09-22 由 12:15 错峰], 周二 run_daily step46 同源复判+镜像; ON 拦截新开仓, 状态镜像写入 trading_log.shadow_state, 引擎 run_cycle preflight 自动读取) + config/market_calendar.py (Holiday Guard 法定休市拦截)
回测验证   → backtest/ (架构: docs/BACKTEST_ARCHITECTURE.md; 参数: presets.py) → research/ (factor_lab.py)
数据清洗   → data/market_store.py → data/data_cleaner.py → data/alpha_os.db
改面板     → dashboard/app.py → templates/terminal_v6.html (通过 /api/engine_config 与 pool_symbols 动态渲染，严禁硬编码标的与策略数值)
运维操作   → SYSTEM_MANUAL.md → scripts/ (deploy.py 一键部署 / healthcheck.py 一键体检 / compare_trades.py 逐笔对账)
本地终端   → python run_terminal.bat → http://127.0.0.1:8088 (Alpha Pro 只读参考件 — 休眠备件: 平时不维护不加功能, 万一启用才投入; 唯一作战面板 = :5002; 定位记录见 quant/docs/DECISIONS.md 2026-08-24)

=== quant/universe (AssetScore v2 三层选股, 已冻结) ===
选股逻辑   → asset_score_v2.py (三层: LongTerm rank → Recent Health → ATR 链式重排 → Top 5)
滚动盲测   → rolling_backtest.py (无前视, --mode v2 --pool 5 --days 14)
评估引擎   → rolling_engine.py (SLTPEngine 物理同源, 30D/60D/90D)
评分体系   → quality_scorer.py (Q=6因子加权 + Trend=回归斜率 + Lifecycle=7状态)
当日特征   → context_features.py (ATR/EMA/Vol 等 5 因子, OOS 验证后只用 ATR)
轮换机制   → registry.py (状态机 + 滞后, momentum_score 排序)
周度流水线 → run_daily.py (每周二 12:15 UTC; Step1 扫描 → Step1.5 数据保鲜 fail-closed → Step15 全宇宙 alpha_os 增量 → 评估 → 评分 → 轮换 → 桥接(写池, 引擎整点热装载) → Step46 面包度判定+引擎镜像+Telegram)
数据保鲜   → data_refresh.py (选股前 FeedWatcher 增量拉新: hyperliquid_1h 102 标的直连 HL 官方 candleSnapshot API; assert_fresh 退市豁免, 彻底拔除币安依赖)
看结论     → quant/universe/README.md (模块清单 + 滚动盲测 + 纯ATR基线对比)

=== quant/research (因子研究沙盒 · MOD-009) ===
范围界定   → 只做因子研究: 挖掘 / 验证 / 评估 / 组合 / 状态分层。容量·配比·执行摩擦·挂单形态·现货底仓·门禁填空·消融实验均**不属**本模块
因子挖掘   → factor_miner.py (FACTOR_REGISTRY 因子库) → factor_sweep.py (全量扫描排序) → factor_diagnostics.py (单体诊断)
五关验证   → factor_five_gate.py: [1]参数矩阵 [2]随机信号对照(置换检验) [3]OOS分段 [4]标的分半 [5]跨库复现
因子评估   → candidate_scan.py (因子×hold×cap×门槛) | candidate_screener.py (硬约束) | pool_factor_eval.py (生产池历史) | fee_sensitivity.py (费率敏感性)
因子组合   → factor_combo.py (低相关叠加) | 状态分层 → regime_factor_lab.py
统计工具   → bootstrap_ci.py (分块bootstrap 95%CI) | thresh_scan.py (load_data_auto 统一加载+池子过滤)
数据基建   → db_probe.py / data_inventory.py / data_capability_probe.py | 沙盒自检 selfcheck.py
公共层     → factor_lab.py (IC/RankIC/分层/秩相关) · regime_profiler.py (池子/面包度) · audit_probes.py (契约护栏)
交付路径   → 沙盒五关 → 四道门禁 (IC≥0.03&IR≥0.5 / 滚动Sharpe≥1.5&MDD≤12% / 与现役corr<0.3 / 影子14天) → trading/factors/ 插件化 (BaseFactor + @FactorRegistry.register)
硬纪律     → 跨库复现 (alpha_os ↔ hyperliquid_1h) 是硬门槛; 单库结论只能进"观察"不得进"结论"
参考表     → quant/research/README.md §三 (因子研究参考表: 环节→工具对照 + 五关 + 方法缺口)

=== quant/scripts (运维与检验标准化脚本) ===
四道门禁核验 → verify_universe_gates.py | 实盘vs回测逐笔 → compare_trades.py | Py vs Rust 对账 → compare_rust_py.py
体检/部署 → healthcheck.py / deploy.py / code_check.py | 面包度复判 → check_breadth.py

=== archive/legacy_* (历史退役独立子系统) ===
归档范围   → archive/legacy_options/ + archive/legacy_options_rs/ (期权原型封存)
             archive/legacy_dca/ (OKX 定投系统已停用)
使用规则   → 勿引用其结论与代码, 勿投入生产; 均已移出根目录集中封存
```

## 工作原则

1. **先验证再改代码** — 不用临时脚本，用系统工具
2. **证伪比优化重要** — 先证明策略有效，再优化参数
3. **简单优于复杂** — 清晰规则 > 复杂逻辑
4. **信号物理同源** — 回测与实盘共享 `build_dual_mode_opening_signal()`
5. **先本地后云端** — 先本地测试，再 SCP 上传，最后 MD5 校验

