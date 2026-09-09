# XNLH — 模块化量化交易与投研平台 (Quantitative Trading Platform)

> **版本定位**: 企业级模块化量化交易系统，支持策略因子即插即用、动态资产池自适应轮换、高保真回测与实盘零偏差对账。

---

## 🏛️ 一、平台定位与架构理念

**XNLH** 是一个面向多资产（股票代币化永续合约、主流加密资产）的企业级量化交易平台。平台的核心设计思想是**平台与策略彻底解耦**：
- **交易平台 (Platform)**：提供标准化的执行状态机、多并发风险控制、行情清洗存储、订单路由、跨市场日历与可视化监控基础设施。
- **策略因子 (Alpha Factors)**：通过可插拔因子协议 (`BaseFactor` 与 `FactorRegistry`) 挂载。任何策略仅仅是平台上的一个插件，系统绝非绑定于单一特定策略。

```
                          ┌────────────────────────┐
                          │   XNLH Web Dashboard   │  (FastAPI / WebSocket :5002)
                          └───────────┬────────────┘
                                      │
  ┌───────────────────────────────────┼───────────────────────────────────┐
  │ 离线投研与验证沙盒                │ 生产撮合与执行引擎                │
  │                                   │                                   │
  │  ┌─────────────────────────────┐  │  ┌─────────────────────────────┐  │
  │  │  quant/research/ (沙盒)     │  │  │  quant/trading/ (主引擎)    │  │
  │  │  - factor_lab.py (IC/IR)    │  │  │  - engine.py (状态机)       │  │
  │  │  - 四道量化硬门禁          │  │  │  - risk.py (并发与熔断)     │  │
  │  └──────────────┬──────────────┘  │  │  - broker/ (CEX & L1 适配)  │  │
  │                 │ 因子准入        │  └──────────────▲──────────────┘  │
  │                 ▼                 │                 │ 调度            │
  │  ┌─────────────────────────────┐  │  ┌──────────────┴──────────────┐  │
  │  │  quant/trading/factors/     ├──┼──►  FactorRegistry 因子注册表 │  │
  │  │  (可插拔 Alpha 因子容器)    │  │  │  (现役: dual_mode_1h 等)    │  │
  │  └─────────────────────────────┘  │  └─────────────────────────────┘  │
  │                                   │                 ▲                 │
  │  ┌─────────────────────────────┐  │  ┌──────────────┴──────────────┐  │
  │  │  quant/backtest/ + quant-rs │  │  │  quant/universe/ (选股轮换) │  │
  │  │  - SLTPEngine 仿真回测      │  │  │  - AssetScore v2 三层评分   │  │
  │  │  - 逐笔同源对账             │  │  │  - 14D 全自动滚动轮换池     │  │
  │  │  - Rust 超算加速 (50x+)    │  │  │  - Breadth / Holiday 门禁   │  │
  │  └─────────────────────────────┘  │  └─────────────────────────────┘  │
  └───────────────────────────────────┴───────────────────────────────────┘
                                      │
                          ┌───────────▼────────────┐
                          │   quant/data/ (数据层) │
                          │   - market_store.py    │
                          │   - 统一 UTC OHLCV 存储│
                          └────────────────────────┘
```

---

## 📦 二、模块化子系统导航 (Subsystem Index)

项目采用严格的模块化单向依赖设计，各模块权责清晰，拥有独立的架构说明文档：

| 子系统目录 | 核心职责 | 对应模块文档 |
|:---|:---|:---|
| **`quant/trading/`** | 核心实盘交易引擎、订单生命周期、风控状态机与 Broker 适配器 | [trading/README.md](trading/README.md) |
| **`quant/trading/factors/`** | 可插拔 Alpha 因子框架 (`BaseFactor` / `FactorRegistry`) 与现役策略 | [trading/factors/README.md](trading/factors/README.md) |
| **`quant/universe/`** | 自适应资产池发现、`AssetScore v2` 评分、14 天滚动轮换与大盘面包度门禁 | [universe/README.md](universe/README.md) |
| **`quant/backtest/`** | 永续合约高保真仿真回测引擎 (`SLTPEngine`)、冻结预设与同源对账体系 | [backtest/README.md](backtest/README.md) |
| **`quant/research/`** | 独立因子投研沙盒、`factor_lab.py` 因子体检实验室与量化准入四道硬门禁 | [research/README.md](research/README.md) |
| **`quant/data/`** | 统一 K 线读写入口 (`market_store.py`)、UTC 时钟对齐与全市场历史库 | [data/README.md](data/README.md) |
| **`quant/dashboard/`** | 实时作战监控面板（FastAPI/Flask + WebSocket 亚秒跳价 + 状态雷达） | [dashboard/README.md](dashboard/README.md) |
| **`quant/hl/`** | Hyperliquid 去中心化 L1 自托管接入、Agent 交易签名与协议网关 | [hl/README.md](hl/README.md) |
| **`quant-rs/`** | Rust 孪生高性能回测与信号计算引擎、PyO3 桥接与微秒级超算 | [../quant-rs/README.md](../quant-rs/README.md) |
| **`quant/scripts/`** | 标准化工程门禁与运维工具集 (`healthcheck`, `deploy`, `code_check`, 对账) | [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) |

---

## 🚦 三、核心量化与工程准则

1. **瞬态数据与静态架构彻底隔离**:
   资金余额、当日盈亏、成交单数、当前股票池标的等均属于**运行时账本（Runtime Ledger）**，单一事实源位于生产数据库 (`trading_log.db` / `universe.db`)，严禁在架构文档中硬编码瞬态数字。
2. **信号物理同源**:
   实盘撮合引擎、Python 回测引擎与 Rust 引擎必须共用严格同源的信号生成逻辑与参数指纹校验，杜绝回测与实盘两套代码。
3. **严格只读沙盒**:
   研发沙盒 (`quant/research/`) 与回测系统对生产数据库拥有强制只读保护 (`mode=ro`)，生产交易核心严禁反向依赖研发代码。
4. **单一时区规范**:
   全系统内部唯一采用 **UTC** 时区，消除跨交易所夏令时与本地时间歧义。
5. **WSL 执行铁律**:
   所有测试、回测、部署与体检命令**必须在 WSL (Ubuntu-24.04)** 环境执行，严禁 Windows PowerShell/CMD 裸跑脚本。

---

## 💻 四、标准操作命令 (Standard CLI)

```bash
# 1. 全系统一键体检 (检查云端服务/池完整性/数据保鲜/代码MD5同源)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"

# 2. 本地代码门禁一键质检 (语法/未定义变量/158单测/全链选股交易集成)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/code_check.py --skip-blind"

# 3. 官方标准 14D 滚动走步回测
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14"

# 4. 实盘 vs 回测逐笔同源对账单
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_trades.py --limit 15"

# 5. 因子研发体检实验室 (IC / IR / 分位数单调性 / 正交性)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/research/factor_lab.py --factor dual_mode_1h"
```

---

## 📚 五、核心设计与治理文档

- [CLAUDE.md](../CLAUDE.md) — 系统全局架构宪法与上下文地图
- [AGENTS.md](../AGENTS.md) — AI 工程师运行环境准则与标准命令
- [docs/TASK_BOARD.md](docs/TASK_BOARD.md) — 任务调度总看板与跨模型交接港 (Handover Dock)
- [docs/SYSTEM_MANUAL.md](docs/SYSTEM_MANUAL.md) — 生产环境基础设施、服务运维与应急手册
- [docs/DECISIONS.md](docs/DECISIONS.md) — 系统架构决策记录台账 (DEC-001 ~)
- [docs/METHODOLOGY.md](docs/METHODOLOGY.md) — 量化方法论、验证体系与工程卫生准则
- [docs/BACKTEST_ARCHITECTURE.md](docs/BACKTEST_ARCHITECTURE.md) — 永续合约回测架构与无前视规范
