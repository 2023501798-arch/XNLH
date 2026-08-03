# 内部API接口

<cite>
**本文引用的文件**   
- [engine.py](file://quant/trading/engine.py)
- [alpha_engine.py](file://quant/trading/alpha_engine.py)
- [portfolio_manager.py](file://quant/trading/portfolio_manager.py)
- [portfolio.py](file://quant/trading/portfolio.py)
- [risk.py](file://quant/trading/risk.py)
- [order_manager.py](file://quant/trading/order_manager.py)
- [execution.py](file://quant/trading/execution.py)
- [exchange.py](file://quant/trading/exchange.py)
- [models.py](file://quant/trading/models.py)
- [signal_builder.py](file://quant/trading/signal_builder.py)
- [run_real.py](file://quant/run_real.py)
- [run_shadow.py](file://quant/run_shadow.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考量](#性能考量)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：调用示例与最佳实践](#附录调用示例与最佳实践)

## 简介
本文件为 XNLH 量化交易系统的“内部API接口”文档，面向系统内各模块与二次开发者。内容覆盖 TradingEngine、AlphaEngine、PortfolioManager（含组合风险管理器）等核心组件的公共方法签名、参数说明、返回值格式；数据模型 AlphaSignal、TradeIntent、Order、Position 等的结构与校验规则；模块间调用关系、事件传递机制与状态流转过程；并提供完整的调用示例与错误处理最佳实践。

## 项目结构
XNLH 交易引擎采用分层架构：信号生成（Alpha）、权重分配（Portfolio）、风控审批（Risk）、订单管理（Order）、执行（Execution）、交易所适配（Exchange），并由主引擎（TradingEngine）编排调度。关键入口脚本用于启动 Shadow/Real 模式。

```mermaid
graph TB
subgraph "运行入口"
R1["run_real.py"]
R2["run_shadow.py"]
end
subgraph "主引擎层"
TE["TradingEngine<br/>engine.py"]
end
subgraph "策略与信号"
AE["AlphaEngine<br/>alpha_engine.py"]
SB["signal_builder.build_signal<br/>signal_builder.py"]
end
subgraph "组合与风控"
PM["PortfolioManager<br/>portfolio.py"]
PRM["PortfolioRiskManager<br/>portfolio_manager.py"]
RC["RiskController<br/>risk.py"]
end
subgraph "订单与执行"
OM["OrderManager<br/>order_manager.py"]
EXE["ExecutionEngine<br/>execution.py"]
EX["ExchangeAdapter<br/>exchange.py"]
end
subgraph "数据模型"
MD["models.py"]
end
R1 --> TE
R2 --> TE
TE --> AE
AE --> SB
TE --> PM
PM --> MD
TE --> RC
RC --> PRM
TE --> OM
TE --> EXE
EXE --> EX
TE --> MD
```

图表来源
- [engine.py:1-120](file://quant/trading/engine.py#L1-L120)
- [alpha_engine.py:1-126](file://quant/trading/alpha_engine.py#L1-L126)
- [portfolio.py:1-108](file://quant/trading/portfolio.py#L1-L108)
- [portfolio_manager.py:1-78](file://quant/trading/portfolio_manager.py#L1-L78)
- [risk.py:1-203](file://quant/trading/risk.py#L1-L203)
- [order_manager.py:1-227](file://quant/trading/order_manager.py#L1-L227)
- [execution.py:1-129](file://quant/trading/execution.py#L1-L129)
- [exchange.py:1-514](file://quant/trading/exchange.py#L1-L514)
- [models.py:1-292](file://quant/trading/models.py#L1-L292)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)

章节来源
- [engine.py:1-120](file://quant/trading/engine.py#L1-L120)
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)

## 核心组件
本节概述各核心组件的职责与对外暴露的关键方法，并给出参数与返回类型说明。

- TradingEngine（主编排器）
  - 职责：串联 Alpha → Portfolio → Risk → Order → Execution → Exchange，负责周期调度、资金与回撤控制、条件单对账、事件记录与快照。
  - 关键方法
    - __init__(mode, api_key, api_secret, proxy=None)
      - 参数：mode ∈ {shadow, paper, real}；api_key/api_secret 用于实盘/模拟盘；proxy 代理设置。
      - 行为：初始化各层组件、加载配置、注入风险与组合参数、恢复历史状态（资金、peak_prices、last_signal_hour）。
    - run_cycle()
      - 行为：更新资金与每日PnL → 健康检查与熔断 → 生成信号 → 组合权重 → 风控审批 → 订单生成 → 下单执行 → 监控与同步。
    - check_exits()
      - 行为：检查持仓退出（止损/止盈/移动止损/超时），外部平仓对账，更新 peak_price，清理状态。
    - sync_dashboard_state()
      - 行为：同步权益与持仓到数据库供仪表盘展示。
    - send_daily_report()
      - 行为：生成并发送日报。
  - 返回值：多数为副作用操作，部分返回布尔或字典（如 _execute_exit 返回是否成功平仓）。

- AlphaEngine（信号生成）
  - 职责：基于 OI+OHLCV 计算 6H 信号，去重与幂等保护。
  - 关键方法
    - generate_signals(symbols) → List[AlphaSignal]
      - 参数：symbols 标的列表。
      - 返回：AlphaSignal 列表，包含方向、分数、置信度、原因、时间戳等。
    - _compute_signal(conn, symbol) → Optional[AlphaSignal]
      - 内部逻辑：读取 OHLCV/OI → build_signal → 过滤未闭合 bar → 去重检查（trades + last_signal_hour）→ 构造 AlphaSignal。

- PortfolioManager（组合权重）
  - 职责：将 AlphaSignal 转换为 PortfolioTarget（目标权重）。
  - 关键方法
    - allocate(signals, universe=None) → List[PortfolioTarget]
      - 参数：signals 输入信号；universe 可选标的集。
      - 返回：按固定 IC 或动态 IC 计算的权重目标列表。
    - get_current_weights(symbols) → Dict[str, float]
      - 返回：当前标的权重字典。

- PortfolioRiskManager（组合级风控）
  - 职责：组合名义暴露上限、并发持仓限制、可用保证金预检。
  - 关键方法
    - evaluate_order(symbol, direction, requested_pos_weight, current_positions, total_equity, available_margin) → (bool, float, str)
      - 返回：(是否通过, 批准权重, 原因)。

- RiskController（风控审批）
  - 职责：根据日损、组合暴露、保证金等审批 TradeIntent，并设定 SL/TP/Trailing/Timeout。
  - 关键方法
    - approve(targets, current_positions=None, daily_pnl_pct=0, total_capital=1000.0, available_margin=1000.0) → List[TradeIntent]
      - 返回：批准的意图列表。
    - check_position_exits(positions, current_prices, mode='shadow') → List[dict]
      - 返回：退出信号列表，包含 reason（fixed_sl/trailing_sl/take_profit/timeout）。

- OrderManager（订单生命周期）
  - 职责：去重、冲突检查、订单生成、挂单管理与历史记录。
  - 关键方法
    - process_intent(intent, current_price, capital, positions, available_free_margin=None) → Optional[Order]
      - 返回：生成的 Order 或 None（被拒绝）。
    - process_exit(symbol, direction, quantity, reason, current_price) → Optional[Order]
      - 返回：平仓订单。
    - on_order_filled(order), on_order_cancelled(order), cancel_pending(symbol), cancel_all(), get_pending(), get_history(limit)

- ExecutionEngine（执行引擎）
  - 职责：将 TradeIntent 转为 Order 并提交至交易所适配器，跟踪状态与重试。
  - 关键方法
    - execute_intent(intent, current_price, capital) → Optional[Order]
    - execute_exit(symbol, direction, quantity, reason) → Optional[Order]
    - get_order_status(order_id), cancel_order(order_id), get_pending_orders()

- ExchangeAdapter（交易所适配）
  - 职责：封装 CCXT/Binance Futures 交互，统一订单提交、查询、撤销、余额/持仓获取。
  - 关键方法
    - submit_order(order, max_retries=3) → Optional[dict]（FLAT 时返回 trade_info 字典）
    - submit_stop_loss(symbol, side, amount, stop_price) → Optional[str]
    - submit_take_profit(symbol, side, amount, target_price) → Optional[str]
    - cancel_all_orders(symbol), update_order(order), cancel_order(order), cancel_order_by_id(symbol, order_id)
    - fetch_open_orders(symbol, params=None), get_balance(), get_positions(), get_price(symbol)

- Data Models（数据模型）
  - AlphaSignal、PortfolioTarget、TradeIntent、Order、Position、TradeRecord、ExitType、Direction、OrderType、OrderStatus 等。
  - 字段含义与验证规则详见“数据模型定义”。

章节来源
- [engine.py:1-120](file://quant/trading/engine.py#L1-L120)
- [engine.py:800-1030](file://quant/trading/engine.py#L800-L1030)
- [engine.py:1297-1388](file://quant/trading/engine.py#L1297-L1388)
- [alpha_engine.py:1-126](file://quant/trading/alpha_engine.py#L1-L126)
- [portfolio.py:1-108](file://quant/trading/portfolio.py#L1-L108)
- [portfolio_manager.py:1-78](file://quant/trading/portfolio_manager.py#L1-L78)
- [risk.py:1-203](file://quant/trading/risk.py#L1-L203)
- [order_manager.py:1-227](file://quant/trading/order_manager.py#L1-L227)
- [execution.py:1-129](file://quant/trading/execution.py#L1-L129)
- [exchange.py:1-514](file://quant/trading/exchange.py#L1-L514)
- [models.py:1-292](file://quant/trading/models.py#L1-L292)

## 架构总览
下图展示了从信号生成到成交的全链路流程，以及风险控制与条件单的协同。

```mermaid
sequenceDiagram
participant Main as "主循环<br/>TradingEngine.run_cycle"
participant Alpha as "AlphaEngine"
participant Port as "PortfolioManager"
participant Risk as "RiskController"
participant Ord as "OrderManager"
participant Exec as "ExecutionEngine"
participant Ex as "ExchangeAdapter"
Main->>Alpha : generate_signals(symbols)
Alpha-->>Main : List[AlphaSignal]
Main->>Port : allocate(signals, universe)
Port-->>Main : List[PortfolioTarget]
Main->>Risk : approve(targets, positions, daily_pnl, capital, margin)
Risk-->>Main : List[TradeIntent]
Main->>Ord : process_intent(intent, price, capital, positions, free_margin)
Ord-->>Main : Optional[Order]
Main->>Exec : execute_intent(intent, price, capital)
Exec->>Ex : submit_order(order)
Ex-->>Exec : Order/Filled or trade_info
Exec-->>Main : Order or None
Note over Main,Ex : 若为 FLAT 平仓，可能直接返回 trade_info 并完成记账
```

图表来源
- [engine.py:620-900](file://quant/trading/engine.py#L620-L900)
- [alpha_engine.py:26-126](file://quant/trading/alpha_engine.py#L26-L126)
- [portfolio.py:30-108](file://quant/trading/portfolio.py#L30-L108)
- [risk.py:36-74](file://quant/trading/risk.py#L36-L74)
- [order_manager.py:33-150](file://quant/trading/order_manager.py#L33-L150)
- [execution.py:31-74](file://quant/trading/execution.py#L31-L74)
- [exchange.py:79-240](file://quant/trading/exchange.py#L79-L240)

## 详细组件分析

### TradingEngine 主引擎
- 设计要点
  - 多模式支持：shadow/paper/real，分别对应虚拟撮合、测试网、实盘。
  - 安全与熔断：结合 DrawdownMonitor 与健康中心，触发熔断后仅跳过开仓，仍允许风控退出。
  - 状态持久化：last_signal_hour、peak_prices、active_stop_orders 等通过 DB 恢复。
  - 事件与快照：event_log 与 snapshot 贯穿全链路，便于回放与审计。
- 关键流程
  - run_cycle：信号生成 → 组合权重 → 风控审批 → 订单生成 → 下单执行 → 监控同步。
  - check_exits：价格缺失告警、外部平仓对账、peak 更新、退出判定与统一平仓。
  - 条件单对账：_verify_stop_orders 定期校验交易所条件单与本地记录一致性，缺失则补挂。
- 异常与容错
  - 交易所 API 失败回退到 DB 查询；重复开仓保护（trades + last_signal_hour）；None 持仓返回阻断后续逻辑。

```mermaid
flowchart TD
Start(["进入 run_cycle"]) --> UpdateCapital["更新资金与每日PnL"]
UpdateCapital --> HealthCheck["健康检查与熔断判断"]
HealthCheck --> |熔断| SkipEntry["跳过开仓，保留风控退出"]
HealthCheck --> |正常| GenSignals["生成信号并去重"]
GenSignals --> Allocate["组合权重分配"]
Allocate --> RiskApprove["风控审批"]
RiskApprove --> GenOrders["订单生成与去重"]
GenOrders --> SubmitOrders["提交订单含条件单"]
SubmitOrders --> MonitorSync["监控与状态同步"]
MonitorSync --> End(["结束"])
SkipEntry --> CheckExits["check_exits 独立执行"]
CheckExits --> End
```

图表来源
- [engine.py:579-1030](file://quant/trading/engine.py#L579-L1030)
- [engine.py:1297-1388](file://quant/trading/engine.py#L1297-L1388)

章节来源
- [engine.py:1-120](file://quant/trading/engine.py#L1-L120)
- [engine.py:579-1030](file://quant/trading/engine.py#L579-L1030)
- [engine.py:1297-1388](file://quant/trading/engine.py#L1297-L1388)

### AlphaEngine 信号引擎
- 算法要点
  - 使用 signal_builder.build_signal 进行 6H 聚合与分位数阈值判定，退化检测避免误信号。
  - 去重保护：trades 表与 last_signal_hour 双重保护，防止同一 6H 周期重复开仓。
- 输出
  - AlphaSignal：symbol、direction、score、confidence、reason、alpha_name、timestamp。

```mermaid
classDiagram
class AlphaEngine {
+generate_signals(symbols) AlphaSignal[]
-_compute_signal(conn, symbol) AlphaSignal?
-db_path string
-factor_name string
-lookback int
-threshold int
}
class SignalBuilder {
+build_signal(sym, ohlcv_raw, oi_raw, lookback, threshold) DataFrame?
}
AlphaEngine --> SignalBuilder : "调用"
```

图表来源
- [alpha_engine.py:19-126](file://quant/trading/alpha_engine.py#L19-L126)
- [signal_builder.py:4-64](file://quant/trading/signal_builder.py#L4-L64)

章节来源
- [alpha_engine.py:1-126](file://quant/trading/alpha_engine.py#L1-L126)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

### PortfolioManager 与 PortfolioRiskManager
- PortfolioManager
  - 权重来源：FIXED_IC（可注入）或动态 IC 计算（OI 变化与过去收益滚动相关系数）。
  - 输出：PortfolioTarget（symbol、direction、weight、score、confidence、alpha_name）。
- PortfolioRiskManager
  - 组合暴露上限、并发持仓数、单标的最⼤权重、可用保证金检查。
  - 输出：(approved, adjusted_weight, reason)。

```mermaid
classDiagram
class PortfolioManager {
+allocate(signals, universe) PortfolioTarget[]
-_get_ic_weights(symbols) Dict~string,float~
-FIXED_IC Dict~string,float~
}
class PortfolioRiskManager {
+evaluate_order(symbol, direction, requested_pos_weight, current_positions, total_equity, available_margin) (bool,float,string)
-max_portfolio_exposure float
-max_concurrent_positions int
-max_single_pos_weight float
}
PortfolioManager <.. PortfolioRiskManager : "由 RiskController 使用"
```

图表来源
- [portfolio.py:16-108](file://quant/trading/portfolio.py#L16-L108)
- [portfolio_manager.py:16-78](file://quant/trading/portfolio_manager.py#L16-L78)

章节来源
- [portfolio.py:1-108](file://quant/trading/portfolio.py#L1-L108)
- [portfolio_manager.py:1-78](file://quant/trading/portfolio_manager.py#L1-L78)

### RiskController 风控审批
- 审批规则
  - FLAT 信号自动批准（退出）。
  - 日损限制、组合暴露与保证金检查。
  - 默认 SL/TP/Trailing/Timeout 参数注入。
- 退出检查
  - 支持 fixed_sl、trailing_sl、take_profit、timeout，区分 shadow/real/paper 模式。

```mermaid
flowchart TD
A["输入 targets"] --> B{"direction == FLAT?"}
B --> |是| C["自动生成 TradeIntent(退出)"]
B --> |否| D["日损限制检查"]
D --> E["组合暴露与保证金评估"]
E --> F{"通过?"}
F --> |否| G["拒绝"]
F --> |是| H["生成 TradeIntent(含SL/TP/Trail/Timeout)"]
C --> I["返回批准列表"]
H --> I
G --> I
```

图表来源
- [risk.py:36-74](file://quant/trading/risk.py#L36-L74)
- [risk.py:76-203](file://quant/trading/risk.py#L76-L203)

章节来源
- [risk.py:1-203](file://quant/trading/risk.py#L1-L203)

### OrderManager 订单管理
- 功能
  - 去重（pending_orders）、冲突检查（同方向已持仓）、数量计算（步进、最小数量/金额）、市场单优先。
  - 退出订单生成与挂单清理。
- 关键方法
  - process_intent / process_exit / on_order_filled / on_order_cancelled / cancel_pending / cancel_all / get_pending / get_history。

```mermaid
classDiagram
class OrderManager {
+process_intent(intent, current_price, capital, positions, available_free_margin) Order?
+process_exit(symbol, direction, quantity, reason, current_price) Order?
+on_order_filled(order) void
+on_order_cancelled(order) void
+cancel_pending(symbol) bool
+cancel_all() Order[]
+get_pending() Order[]
+get_history(limit) Order[]
-pending_orders Dict~string,Order~
-order_history Order[]
}
```

图表来源
- [order_manager.py:23-227](file://quant/trading/order_manager.py#L23-L227)

章节来源
- [order_manager.py:1-227](file://quant/trading/order_manager.py#L1-L227)

### ExecutionEngine 执行引擎
- 功能
  - 将 TradeIntent 转为 Order（买入市价、卖出限价），提交至 ExchangeAdapter，跟踪状态与重试。
- 关键方法
  - execute_intent / execute_exit / get_order_status / cancel_order / get_pending_orders。

```mermaid
classDiagram
class ExecutionEngine {
+execute_intent(intent, current_price, capital) Order?
+execute_exit(symbol, direction, quantity, reason) Order?
+get_order_status(order_id) Order?
+cancel_order(order_id) bool
+get_pending_orders() Order[]
-exchange ExchangeAdapter
-orders Dict~string,Order~
}
ExecutionEngine --> ExchangeAdapter : "提交订单"
```

图表来源
- [execution.py:17-129](file://quant/trading/execution.py#L17-L129)

章节来源
- [execution.py:1-129](file://quant/trading/execution.py#L1-L129)

### ExchangeAdapter 交易所适配
- 功能
  - 统一 CCXT 调用，支持市价/限价/条件单（STOP_MARKET/LIMIT reduceOnly），重试与幂等（clientOrderId）。
  - 余额/持仓/价格查询，订单撤销与状态更新。
- 关键方法
  - submit_order（FLAT 返回 trade_info）、submit_stop_loss、submit_take_profit、cancel_all_orders、update_order、cancel_order、fetch_open_orders、get_balance、get_positions、get_price。

```mermaid
classDiagram
class ExchangeAdapter {
+submit_order(order, max_retries) dict?
+submit_stop_loss(symbol, side, amount, stop_price) string?
+submit_take_profit(symbol, side, amount, target_price) string?
+cancel_all_orders(symbol) bool
+update_order(order) bool
+cancel_order(order) bool
+cancel_order_by_id(symbol, order_id) bool
+fetch_open_orders(symbol, params) list
+get_balance() dict?
+get_positions() dict?
+get_price(symbol) float?
-exchange ccxt.binance
}
```

图表来源
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)

章节来源
- [exchange.py:1-514](file://quant/trading/exchange.py#L1-L514)

## 依赖关系分析
- 耦合与内聚
  - TradingEngine 高内聚编排，低耦合依赖各层接口。
  - AlphaEngine 与 signal_builder 强耦合，保证信号物理同源。
  - RiskController 依赖 PortfolioRiskManager 实现组合风控。
  - OrderManager 与 ExecutionEngine 解耦，前者负责订单生命周期，后者负责交易所交互。
- 外部依赖
  - CCXT（Binance Futures）、SQLite（alpha_os.db、trading_log.db）、环境变量（XNLH_DATA_DIR、BINANCE_API_*）。
- 潜在循环依赖
  - 无直接循环；Engine 作为顶层协调者，单向依赖下层。

```mermaid
graph LR
Engine["TradingEngine"] --> Alpha["AlphaEngine"]
Engine --> Port["PortfolioManager"]
Engine --> Risk["RiskController"]
Engine --> OrderMgr["OrderManager"]
Engine --> Exec["ExecutionEngine"]
Exec --> Exch["ExchangeAdapter"]
Alpha --> SigBuild["signal_builder"]
Risk --> PortRisk["PortfolioRiskManager"]
```

图表来源
- [engine.py:1-120](file://quant/trading/engine.py#L1-L120)
- [alpha_engine.py:1-126](file://quant/trading/alpha_engine.py#L1-L126)
- [portfolio.py:1-108](file://quant/trading/portfolio.py#L1-L108)
- [risk.py:1-203](file://quant/trading/risk.py#L1-L203)
- [order_manager.py:1-227](file://quant/trading/order_manager.py#L1-L227)
- [execution.py:1-129](file://quant/trading/execution.py#L1-L129)
- [exchange.py:1-514](file://quant/trading/exchange.py#L1-L514)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

章节来源
- [engine.py:1-120](file://quant/trading/engine.py#L1-L120)
- [alpha_engine.py:1-126](file://quant/trading/alpha_engine.py#L1-L126)
- [portfolio.py:1-108](file://quant/trading/portfolio.py#L1-L108)
- [risk.py:1-203](file://quant/trading/risk.py#L1-L203)
- [order_manager.py:1-227](file://quant/trading/order_manager.py#L1-L227)
- [execution.py:1-129](file://quant/trading/execution.py#L1-L129)
- [exchange.py:1-514](file://quant/trading/exchange.py#L1-L514)
- [signal_builder.py:1-64](file://quant/trading/signal_builder.py#L1-L64)

## 性能考量
- 信号计算
  - 6H resample 与滚动分位数计算在大数据量下注意内存与索引去重（signal_builder 已做 dedup）。
- 数据库访问
  - 批量写入（event_log.log_batch）减少 IO 开销；频繁查询需加索引（trades、event_log、shadow_state）。
- 网络与重试
  - ExchangeAdapter 内置重试与幂等 clientOrderId，避免重复下单；合理设置超时与速率限制。
- 峰值与滑点
  - Market 单优先确保即时成交；Limit 单用于卖出以优化价格；最小数量/金额检查避免无效订单。
- 状态同步
  - 每周期同步 equity/positions 到 DB，建议异步或批处理降低阻塞。

## 故障排查指南
- 常见错误
  - 交易所 API 失败：检查网络连接、API Key/Secret、代理设置；查看日志中的“BALANCE FAILED/POSITIONS FAILED”。
  - 重复开仓：确认 trades 表与 last_signal_hour 去重逻辑生效；检查进程锁（run_real.py/run_shadow.py）。
  - 条件单丢失：使用 _verify_stop_orders 对账；确认 exchange 端 STOP_MARKET/LIMIT reduceOnly 查询正确。
  - 持仓 None：get_positions 返回 None 会阻断后续逻辑，检查 CCXT 响应格式与异常分支。
- 定位步骤
  - 查看 event_log 与 snapshot 记录；核对 trade_id 与 symbol 的一致性。
  - 检查 DB 表：trades、event_log、shadow_state、active_stop_orders。
  - 打印关键变量：capital、daily_pnl、positions、current_prices、free_margin。

章节来源
- [engine.py:1031-1231](file://quant/trading/engine.py#L1031-L1231)
- [exchange.py:446-514](file://quant/trading/exchange.py#L446-L514)
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)

## 结论
XNLH 内部 API 以清晰的分层与严格的去重/幂等机制保障交易稳定性。TradingEngine 作为编排中枢，结合 AlphaEngine、PortfolioManager、RiskController、OrderManager、ExecutionEngine 与 ExchangeAdapter，形成完整闭环。数据模型标准化，事件与快照贯穿全链路，便于审计与回放。遵循本文档的方法签名与最佳实践，可实现稳定可靠的自动化交易。

## 附录：调用示例与最佳实践
- 启动方式
  - Shadow 模式：python run_shadow.py（interval=300）
  - Real 模式：python run_real.py（interval=10），需设置 BINANCE_API_KEY/SECRET 与 XNLH_DATA_DIR。
- 典型调用序列
  - 生成信号：AlphaEngine.generate_signals(symbols)
  - 组合权重：PortfolioManager.allocate(signals, universe)
  - 风控审批：RiskController.approve(targets, positions, daily_pnl, capital, margin)
  - 订单生成：OrderManager.process_intent(intent, price, capital, positions, free_margin)
  - 下单执行：ExecutionEngine.execute_intent(intent, price, capital)
  - 平仓退出：OrderManager.process_exit(symbol, direction, quantity, reason, price) 或 TradingEngine._execute_exit
- 错误处理与异常捕获
  - 交易所调用异常：捕获并降级（如 fallback 到 DB 查询），记录 event_log.order_failed。
  - 重复信号：依赖 trades + last_signal_hour 去重，DB 故障时 fail-closed 拒绝信号。
  - 条件单对账：定期检查并补挂，缺失则重新提交；外部平仓对账并幂等记录。
- 最佳实践
  - 始终传入 available_free_margin 以启用扫尾仓位最大化。
  - 使用 Direction.FLAT 明确退出意图，避免反向开仓陷阱。
  - 保持 tick/price 一致性，缺失时告警并跳过风控检查。
  - 使用 event_log 与 snapshot 记录关键节点，便于回溯与审计。

章节来源
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)
- [engine.py:800-1030](file://quant/trading/engine.py#L800-L1030)
- [exchange.py:79-240](file://quant/trading/exchange.py#L79-L240)
- [models.py:1-292](file://quant/trading/models.py#L1-L292)