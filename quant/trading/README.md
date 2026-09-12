---
doc_id: MOD-002
title: 核心实盘交易引擎与风控子系统
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-11T06:30:00Z
supersedes: null
related:
  - quant/README.md
---

# quant/trading/ — 核心实盘交易引擎与风控子系统

> **版本定位**: 生产实盘执行核心，负责主交易循环驱动、订单状态机、多并发风控、自适应资金管理与 Broker 协议适配。  
> **核心设计**: 平台与策略彻底解耦，引擎主逻辑不包含任何特定技术指标或因子计算，完全通过 `AlphaEngine` 动态调度 `FactorRegistry`。

---

## 🏛️ 一、架构分层与设计规范

```
                          ┌───────────────────────────┐
                          │  run_real.py (主进程入口)  │  (进程排他锁 flock)
                          └─────────────┬─────────────┘
                                        │
                         ┌──────────────▼──────────────┐
                         │   TradingEngine (主状态机)   │
                         └──────┬───────────────┬──────┘
                                │               │
                ┌───────────────▼─────┐   ┌─────▼───────────────┐
                │ RiskController      │   │ AlphaEngine         │
                │ - 并发门禁 (max=5)  │   │ - 调度策略因子      │
                │ - 三段式保本与止损  │   │ - 委托 FactorRegistry│
                │ - 连亏与回撤熔断    │   │ - 零指标硬编码      │
                └───────────────┬─────┘   └─────┬───────────────┘
                                │               │
                         ┌──────▼───────────────▼──────┐
                         │   OrderManager (订单生命周期)│
                         └──────────────┬──────────────┘
                                        │
                         ┌──────────────▼──────────────┐
                         │   Broker 协议抽象层          │
                         │   - BinanceBroker (现役)    │
                         │   - HyperliquidBroker (演进)│
                         └─────────────────────────────┘
```

### 1. 核心运行原则
- **进程排他锁 (`flock`)**: 启动第一行获取系统级文件排他锁，杜绝多实例并发踩踏。
- **状态物理持久化**: 任何持仓、委托、峰值价格 (`peak_price`) 与账户净值变更后，**必须立即写入 SQLite (`trading_log.db`)**，杜绝内存瞬态丢失。
- **物理同源信号**: 实盘信号与回测引擎共享严格同一份信号构建函数与参数哈希指纹。
- **Fail-Closed 保护机制**: 行情获取失败、数据过期或标的解析异常时，**强制拦截新开仓，仅执行存量持仓的风控与止盈止损**。

---

## 📦 二、核心模块清单

| 模块文件 | 核心职责与设计说明 |
|:---|:---|
| **`engine.py`** | `TradingEngine` 主状态机：驱动每个周期的 Preflight 预检、行情拉取、信号轮询、出场判定与下单执行。 |
| **`risk.py`** | `RiskController` 核心风控：管理并发持仓上限 (`max_positions=5`)、动态跟踪止损 (1.5% 保本锁 Plan C)、硬止损 (3%)、超时出场 (3h) 及连亏熔断。 |
| **`portfolio.py`** | `PortfolioManager` 投资组合与资金分配：依据动态池等权切分保证金预算，追踪持仓占用与剩余容量。 |
| **`alpha_engine.py`** | 阿尔法引擎代理：根据配置从 `FactorRegistry` 获取当前激活的因子实例，计算信号并转换为标准 `AlphaSignal`。 |
| **`order_manager.py`** | `OrderManager` 订单管理器：维护订单状态生命周期，处理开平仓执行、挂单追踪与手续费核算。 |
| **`pool_bridge.py`** | 股票池桥接器：单向读取 `universe.db` 轮换产物并同步至 `trading_log.db: pool_symbols`，实现零重启换池。 |
| **`strategy_config.py`** | 运行时配置事实源：定义杠杆、出场规则、时段分类与风控参数，与 `presets.py` 严格校验 `PARAM_HASH`。 |
| **`state.py`** | 状态持久化门面：读写 `trading_log.db` 中的 positions、orders、equity 与 shadow_state。 |
| **`drawdown_monitor.py`** | 回撤哨兵：监控账户峰值净值并计算动态回撤，触发风控阈值时自动进入保护冷却。 |
| **`binance_broker.py`** | 币安 USDT 永续合约 Broker 适配层：处理 REST 与 WebSocket 下单、查单与撤单。 |
| **`hyperliquid_broker.py`**| Hyperliquid DEX L1 Broker 适配层：基于 Agent Wallet 私钥签名与 EIP-712 协议下单。 |

---

## 🛡️ 三、生产风控四级防线

1. **第一道：大盘与日历事前拦截 (Preflight Gate)**
   - `Holiday Guard`: 美股/韩股法定休市日自动拦截新开仓。
   - `Breadth Gate`: 市场广度恶化（站上 20 日均线标的比例过低）时自动闭锁开仓通道。
2. **第二道：并发与日内开仓去重 (Concurrency Gate)**
   - 最大并发持仓数量硬约束 (`max_positions=5`)，满仓时自动拒绝新信号。
   - 日桶去重（Daily Bucket）：同一标的同一交易日只允许开仓一次（反转信号除外）。
3. **第三道：三段式动态止盈止损 (Exit Machine)**
   - **硬止损**: 触及入场价 -3% 立即清仓。
   - **Plan C 动态保本损**: 浮盈达到 +1.5% 自动激活保本锁，回撤时锁定成本线（+0.05% 微利退场）。
   - **时间衰减平仓**: 持仓满 3 小时若未触及 TP/SL，触发时间衰减安全平仓。
   - **EOD 强制清仓**: 美股标的 20:00 UTC / 韩股标的 06:00 UTC 闭盘强制平仓，杜绝跨日跳空黑天鹅。
4. **第四道：系统级熔断保护 (Circuit Breaker)**
   - 连续亏损达到 6 笔，自动暂停开仓并进入 12 小时强制冷却期。
   - 单日亏损达到阈值或账户健康评分过低时触发紧急报警。

---

## 💻 四、常用运维与验证命令

```bash
# 1. 运行单次引擎预检与体检 (不执行实际交易)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/healthcheck.py --quick"

# 2. 检查当前持仓与对账单 (直接从 trading_log.db 查询)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/compare_trades.py --limit 10"

# 3. 运行风控与交易全量单元测试
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "pytest quant/tests/test_risk_controller.py quant/tests/test_max_positions_gate.py"
```

---

## 🚫 五、核心开发约束与禁止事项

1. **禁止直接调用交易所原始 API**：必须通过 Broker 抽象层（`binance_broker.py` / `hyperliquid_broker.py`）下单与查单。
2. **禁止在 `alpha_engine.py` 内做日桶去重**：信号生成只负责产生纯策略信号，日桶去重由 `engine.py` 开仓前置门禁统一把关。
3. **禁止拦截 FLAT 平仓信号**：出场安全永远第一，FLAT 信号必须无条件放行并平仓。
4. **信号与回测物理绝对同源**：实盘开仓必须来自 `signal_builder.py: build_dual_mode_opening_signal`（或未来已注册并通过沙盒准入的 `BaseFactor` 插件），严禁在引擎中硬编码指标条件。

