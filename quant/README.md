---
doc_id: MOD-001
title: quant 顶层模块与子系统导航
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-21T04:45:00Z
supersedes: null
related:
  - CLAUDE.md
---

# XNLH — 模块化量化交易与投研平台 (Quantitative Trading Platform)

> **版本定位**: 企业级模块化量化交易系统 —— **生产执行核心 = 纯 Rust**（`quant-rs/`），
> Python 侧承担选股生产链路、只读监控、研究与同源对账（`AGENTS.md` 铁律）。

---

## 🏛️ 一、平台定位与现实架构（2026-09-21）

```
                    ┌──────────────────────────────┐
                    │  Web Dashboard :5002 (只读)   │
                    │  Flask + WS 跳价 + 状态雷达    │
                    └──────────────┬───────────────┘
                                   │ 读账本
   ┌───────────────────────────────┼───────────────────────────────┐
   │ [生产执行 — 纯 Rust]           │ [选股生产 — Python, 周二 12:15] │
   │  quant-rs/                    │  quant/universe/               │
   │  - xnlh-real (实盘引擎)        │  - AssetScore v2 三层打分      │
   │    WS 毫秒出场 + REST 1s 兜底  │  - 七态状态机 + 14D 轮换       │
   │    整点入场 + 交易所 SL 触发单 │  - 写 pool_symbols → 引擎热装载│
   │  - xnlh-ops (运维工具链)       │  quant/data/ + quant/hl/       │
   │    breadth/heartbeat/…/preflight│  - 选股数据保鲜与 HL 接入      │
   └───────────────┬───────────────┴───────────────┬───────────────┘
                   │                               │
   ┌───────────────▼───────────────┐ ┌─────────────▼─────────────┐
   │ [冻结基准 — Python 对照镜像]   │ │ [研究 / 回测]              │
   │  quant/trading/ (禁生产运行)   │ │  quant/research/ (沙盒)    │
   │  - 对账蓝本 + 243 项单测目标   │ │  quant/backtest/ (SLTPEngine)│
   │                               │ │  quant-rs 回测内核 (50x+)  │
   └───────────────────────────────┘ └───────────────────────────┘

             数据层: data/ — hyperliquid_1h.db / alpha_os.db(选股与门禁)
                      trading_log.db(账本) / universe.db(选股状态) — 全 UTC
```

**全链路数据流（选股 → 执行 → 观测）权威描述**: `docs/SYSTEM_MANUAL.md` §四。

---

## 📦 二、模块化子系统导航 (Subsystem Index)

| 子系统目录 | 核心职责 | 对应模块文档 |
|:---|:---|:---|
| **`quant-rs/`** | **生产核心**：Rust 实盘引擎 (`xnlh-real`) 与运维工具链 (`xnlh-ops`)、回测内核 | [../quant-rs/README.md](../quant-rs/README.md) |
| **`quant/trading/`** | **冻结基准** (Python 对照镜像，禁生产) + 选股/面板在役依赖 (`pool_bridge`/`alert`/`signal_builder` 等) | [trading/README.md](trading/README.md) |
| **`quant/trading/factors/`** | 可插拔 Alpha 因子框架 (`BaseFactor` / `FactorRegistry`) | [trading/factors/README.md](trading/factors/README.md) |
| **`quant/universe/`** | 选股生产链路：`AssetScore v2`、七态状态机、14D 轮换、面包度门禁 | [universe/README.md](universe/README.md) |
| **`quant/backtest/`** | 永续合约高保真仿真回测 (`SLTPEngine` Python 蓝本)、冻结预设与同源对账 | [backtest/README.md](backtest/README.md) |
| **`quant/research/`** | 独立因子投研沙盒（只读，四道量化硬门禁） | [research/README.md](research/README.md) |
| **`quant/data/`** | 数据管理与时序存储（hyperliquid_1h / alpha_os 血缘见 MOD-007）| [data/README.md](data/README.md) |
| **`quant/dashboard/`** | 只读作战监控面板（Flask :5002 + WS 跳价 + 状态雷达） | [dashboard/README.md](dashboard/README.md) |
| **`quant/hl/`** | Hyperliquid L1 接入、Agent 签名与协议网关 | [hl/README.md](hl/README.md) |
| **`quant/scripts/`** | 部署/体检/对账/门禁工具集（`deploy` / `healthcheck` / `code_check` / `compare_*`） | [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) §十二 |
| **`quant/services/`** | 生产系统服务单元配置模板 (systemd / logrotate / needrestart-exempt) | [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) §三 |

---

## 🚦 三、核心量化与工程准则

1. **瞬态数据与静态架构彻底隔离**:
   资金余额、持仓、成交、当前池成员等均属**运行时账本**，单一事实源在生产数据库，严禁在文档中硬编码。
2. **信号物理同源**:
   实盘（Rust）撮合引擎、Python 回测引擎与 Rust 回测内核必须共用同源信号逻辑与参数指纹校验。
3. **严格只读沙盒**:
   研究沙盒与回测系统对生产数据库强制只读（`mode=ro`）；生产交易核心严禁反向依赖研发代码。
4. **单一时区规范**: 全系统内部唯一采用 **UTC**。
5. **WSL 执行铁律**: 所有命令必须在 WSL (Ubuntu-24.04) 执行。

---

## 💻 四、标准操作命令 (Standard CLI)

```bash
# 1. 全系统一键体检 (云端服务/池完整性/数据保鲜/代码MD5同源)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"

# 2. 本地代码门禁一键质检 (语法/未定义变量/单测/参数白盒审计)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/code_check.py"

# 3. 官方标准 14D 滚动走步回测 (+9.07% 旧基准)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14"

# 4. 实盘 vs 回测逐笔同源对账单
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_trades.py --limit 15"

# 5. Python vs Rust 双引擎物理微观对账
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_rust_py.py"
```

---

## 📚 五、核心设计与治理文档

- [CLAUDE.md](../CLAUDE.md) — 系统全局架构宪法与上下文地图
- [AGENTS.md](../AGENTS.md) — 运行环境准则与标准命令
- [docs/INDEX.md](docs/INDEX.md) — **全局文档索引总表（唯一登记处）**
- [docs/TASK_BOARD.md](docs/TASK_BOARD.md) — 任务调度总看板与交接港
- [docs/DECISIONS.md](docs/DECISIONS.md) — 架构决策记录台账 (ADR)
- [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) — 生产运维手册（含 §四 全链路数据流）
- [docs/RUST_ENGINE_CONTRACT.md](docs/RUST_ENGINE_CONTRACT.md) — Rust 实盘引擎架构契约（验收硬门禁）
- [../archive/docs/RUNBOOK_SHORT_ROLLOUT.md](../archive/docs/RUNBOOK_SHORT_ROLLOUT.md) — 做空观察期 SOP (已归档)：部署陷阱 / 观察清单 / 回滚
- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — 量化方法论、验证体系与工程卫生准则
- [docs/BACKTEST_ARCHITECTURE.md](docs/BACKTEST_ARCHITECTURE.md) — 回测架构与无前视规范
