---
doc_id: CON-001
title: XNLH 平台系统架构与数据权限契约
type: standard
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-05T00:10:00Z
supersedes: null
related:
  - AGENTS.md
  - quant/docs/SYSTEM_MANUAL.md
  - quant/docs/STATUS.md
---

# XNLH 系统架构与数据权限契约

本文档定义 XNLH 系统的三线架构划分、数据库读写权限矩阵及核心风控参数。所有 Agent 行为规范与操作流程见 `AGENTS.md`。

---

## 一、三线架构与职责分工

| 层次 | 核心载体 | 运行进程与服务 | 职责边界 |
|---|---|---|---|
| **Rust 生产核心** | `quant-rs/` (`xnlh-real`, `xnlh-ops`) | `xnlh-real.service` (常驻)<br/>`xnlh-ops` (cron 定时调度) | **实盘撮合与风控**：整点拉取 1H K 线、突破下单、Plan C 保本损挂单、超时平仓；每日 07:15 面包度计算、每 5min 心跳、链上逐笔对账。 |
| **Python 分析与看盘** | `quant/` (`dashboard/`, `universe/`, `research/`) | `xnlh-dashboard.service` (端口 5002)<br/>`run_daily.py` (周二 12:15 cron) | **数据展示与选股打分**：作战大屏只读渲染；每周二 12:15 UTC 运行全市场数据更新与 AssetScore v2 打分，按 14 天周期写入新资产池。 |
| **Go 机动管控** | `quant-go/` (`xnlh-ctl`) | 单静态二进制 (10.2MiB)<br/>手动按需调用 | **外部运维工具**：零私钥全系统体检 (`check`)、跨 DEX 链上资产审计 (`account`)、数据库差分核对 (`diff`)、安全快照拉取 (`sync`)。 |

---

## 二、生产数据库读写权限矩阵

生产环境数据库位于单一事实源 `/opt/xnlh/data/` 与 `/opt/xnlh/quant/universe/`（本地对应 `data/` 与 `quant/universe/`）：

| 数据库 | 真实路径 (云端 / 本地) | 数据表 | 写入方 (独占/主写) | 只读方 | 职责与约束 |
|---|---|---|---|---|---|
| **`trading_log.db`** | `/opt/xnlh/data/`<br/>`data/` | `trades`, `equity`, `position_snapshots` | **Rust `xnlh-real` (独占)** | Python 看板、`compare_trades.py`、Go `xnlh-ctl` | 生产交易账本、实时净值流水与持仓快照。任何 Python 生产任务**零写入**。 |
| **`trading_log.db`** | `/opt/xnlh/data/`<br/>`data/` | `shadow_state` | **Rust `xnlh-real`** | Python 看板、Go `xnlh-ctl` | 风控状态机与大盘门禁快照。 |
| **`trading_log.db`** | `/opt/xnlh/data/`<br/>`data/` | `pool_symbols` | **Python `run_daily.py`** | Rust `xnlh-real`、Python 看板 | 当前生效的交易资产池 (5 标的)。双周换池时单事务原子覆写。 |
| **`alpha_os.db`** | `/opt/xnlh/data/`<br/>`data/` | `ohlcv_1h` (标的 K 线) | **Rust `xnlh-real`** (整点池内 5 标的)<br/>**Rust `xnlh-ops breadth`** (每日 07:15 全宇宙拉新) | Python 看板、策略信号计算 | 驱动实盘突破信号与大盘面包度判定的行情总库。 |
| **`alpha_os.db`** | `/opt/xnlh/data/`<br/>`data/` | `breadth_gate_state` | **Rust `xnlh-ops breadth`** (每日 07:15 主写) | Rust `xnlh-real` (开盘前读取门禁状态) | 判定 20 日线宽度并写入门禁状态。 |
| **`hyperliquid_1h.db`** | `/opt/xnlh/data/`<br/>`data/` | `ohlcv_1h` | **Python `run_daily.py`** (周二 12:15 更新) | 选股引擎、离线回测 | 交易所历史 1H K 线库。 |
| **`universe.db`** | `/opt/xnlh/quant/universe/`<br/>`quant/universe/` | `symbols`, `rolling_eval`, `asset_scores`, `kv` | **Python `run_daily.py` (独占)** | `xnlh-ops rotate` (只读对账)、看板 | 选股引擎内部状态机、历史评估与打分台账。 |

> **隔离要求**：
> 1. 看板进程（`quant/dashboard/app.py`）对所有数据库保持只读（`mode=ro`），严禁任何写操作。
> 2. `quant/trading/` 中的历史 Python 交易引擎保持冻结，严禁在生产拉起 Python 交易进程。

---

## 三、风控参数与硬限制 (`quant-rs/bins/xnlh-real/src/config.rs`)

- **单标的仓位上限**: `WEIGHT_PER_ASSET = 0.20`（单笔保证金分配为总资金 20%，2.0x 杠杆下名义敞口 40%，5 仓打满 200% 名义杠杆）。
- **累计最大回撤熔断**: `MAX_DRAWDOWN_LIMIT = 0.10`（高位回撤 ≥10% 自动熔断停机，写入 `shadow_state` 并推 Telegram 告警）。
- **单日亏损熔断**: `DAILY_LOSS_LIMIT = 0.05`（单日亏损 ≥5% 自动熔断停机）。
- **连续亏损熔断**: `CONSECUTIVE_LOSS_LIMIT = 6`（连续亏损 6 笔自动熔断停机）。
- **熔断冷却期**: `COOLDOWN_HOURS = 12`（熔断后强制冷却 12 小时方可重置）。
- **出场控制**:
  - Plan C 保本损挂单（浮盈 ≥1.5% 触发，挂于成本价 +0.2% 缓冲处）；
  - 固定止损 3%（`FIXED_SL = 0.03`）；
  - 动态跟踪止损 1.5%（`TRAILING_SL = 0.015`）；
  - 止盈 8%（`TAKE_PROFIT = 0.08`）；
  - 最大持仓时间 3 小时（`MAX_HOLD_HOURS = 3`，超时市价平仓）；
  - 当日收盘平仓（`EOD`，防休市跳空）。

---

## 四、资产池选拔机制与轮换安排

1. **打分模型**: AssetScore v2 三维复合打分（长期趋势 40% + 近期健康度 35% + 波动率/ATR 25%）。
2. **轮换周期**: 依托七态慢速状态机，以 14 天（双周）为生效换防周期。每周二 12:15 UTC 触发打分，未满 14 天仅保鲜不换池。
3. **运维与调度边界**: 周二换池写入目前由 Python `run_daily.py` 执行，对账无误前不切换生产 cron 调度。
