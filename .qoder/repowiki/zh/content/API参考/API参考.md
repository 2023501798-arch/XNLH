# API参考

<cite>
**本文引用的文件**   
- [exchange.py](file://quant/trading/exchange.py)
- [models.py](file://quant/trading/models.py)
- [settings.py](file://quant/config/settings.py)
- [app.py](file://quant/dashboard/app.py)
- [engine.py](file://quant/trading/engine.py)
- [execution.py](file://quant/trading/execution.py)
- [ws_collector_v3.py](file://quant/data/ws_collector_v3.py)
- [ws_trades_collector.py](file://quant/data/ws_trades_collector.py)
- [event_log.py](file://quant/trading/event_log.py)
- [health.py](file://quant/trading/health.py)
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
10. [附录](#附录)

## 简介
本API参考文档面向XNLH量化交易系统的内部与外部接口，覆盖以下范围：
- 内部API：交易引擎、执行层、数据模型、事件日志、健康监控等模块的函数签名、参数与返回值约定。
- 外部集成：CCXT交易所适配器（Binance Futures）订单、持仓、余额、止损止盈等接口；Dashboard RESTful端点；WebSocket消息格式与事件类型。
- 配置管理：集中配置项、环境变量映射、默认值与校验规则。
- 错误处理：异常分类、状态码含义、错误信息格式与最佳实践。
- 版本与兼容性：策略版本、向后兼容与迁移建议。

## 项目结构
XNLH采用分层架构：Alpha信号 → 投资组合分配 → 风控审批 → 订单生成与执行 → 交易所适配 → 监控与健康检查。Dashboard提供REST API用于可视化与运维。

```mermaid
graph TB
subgraph "交易引擎"
E["TradingEngine<br/>engine.py"]
OM["OrderManager<br/>order_manager.py"]
EXC["ExchangeAdapter<br/>exchange.py"]
SE["ShadowExchange<br/>shadow_exchange.py"]
EE["ExecutionEngine<br/>execution.py"]
end
subgraph "数据与模型"
M["Models<br/>models.py"]
CFG["Settings<br/>config/settings.py"]
DB[("SQLite/DuckDB")]
end
subgraph "监控与健康"
MON["Monitor<br/>monitor.py"]
HLTH["Health Center<br/>health.py"]
EVT["Event Log<br/>event_log.py"]
end
subgraph "外部集成"
CCXT["CCXT Binance Futures"]
WS["WebSocket Collectors<br/>data/ws_*.py"]
DASH["Dashboard REST<br/>dashboard/app.py"]
end
E --> OM --> EE --> EXC --> CCXT
E --> SE
E --> MON --> HLTH
E --> EVT
DASH --> DB
WS --> DB
E --> DB
```

图表来源
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [execution.py:17-129](file://quant/trading/execution.py#L17-L129)
- [models.py:12-292](file://quant/trading/models.py#L12-L292)
- [settings.py:1-185](file://quant/config/settings.py#L1-L185)
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)
- [ws_collector_v3.py:150-187](file://quant/data/ws_collector_v3.py#L150-L187)
- [ws_trades_collector.py:88-130](file://quant/data/ws_trades_collector.py#L88-L130)
- [event_log.py:133-164](file://quant/trading/event_log.py#L133-L164)
- [health.py:94-270](file://quant/trading/health.py#L94-L270)

章节来源
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [settings.py:1-185](file://quant/config/settings.py#L1-L185)

## 核心组件
- 数据模型（models.py）
  - Direction、OrderType、OrderStatus、ExitType枚举
  - AlphaSignal、PortfolioTarget、TradeIntent、Order、Position、TradeRecord、AlphaHealth
  - generate_trade_id()
- 交易所适配器（exchange.py）
  - ExchangeAdapter类封装CCXT调用，支持限价/市价/止损/止盈、撤销、查询持仓与余额
- 执行引擎（execution.py）
  - ExecutionEngine将TradeIntent转换为Order并调用ExchangeAdapter提交
- 交易引擎（engine.py）
  - TradingEngine编排Alpha→Portfolio→Risk→Execution→Monitor全链路，含平仓逻辑、条件单对账、回撤熔断
- Dashboard REST（app.py）
  - 提供系统概览、信号、订单、成交、权益、因子、OI历史、健康等API
- WebSocket收集器（data/ws_*.py）
  - 订阅行情、资金费率、爆仓、交易等通道，落库到alpha_os.db
- 事件日志（event_log.py）
  - 记录订单、仓位、信号、熔断等事件，供回放与审计
- 健康中心（health.py）
  - 计算数据新鲜度、Alpha健康、信号频率/分布、系统健康分

章节来源
- [models.py:12-292](file://quant/trading/models.py#L12-L292)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [execution.py:17-129](file://quant/trading/execution.py#L17-L129)
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)
- [ws_collector_v3.py:150-187](file://quant/data/ws_collector_v3.py#L150-L187)
- [ws_trades_collector.py:88-130](file://quant/data/ws_trades_collector.py#L88-L130)
- [event_log.py:133-164](file://quant/trading/event_log.py#L133-L164)
- [health.py:94-270](file://quant/trading/health.py#L94-L270)

## 架构总览
下图展示从信号产生到订单执行与监控的关键流程，以及Dashboard与数据库的交互。

```mermaid
sequenceDiagram
participant Alpha as "Alpha Engine"
participant Port as "Portfolio Manager"
participant Risk as "Risk Controller"
participant OrderMgr as "Order Manager"
participant Exec as "Execution Engine"
participant Exch as "Exchange Adapter"
participant DB as "trading_log.db / alpha_os.db"
participant Dash as "Dashboard REST"
Alpha-->>Port : 生成信号(方向/分数/置信度)
Port-->>Risk : 目标权重与方向
Risk-->>OrderMgr : 批准的交易意图
OrderMgr-->>Exec : 生成订单对象
Exec->>Exch : 提交订单(市价/限价/止损/止盈)
Exch-->>Exec : 返回订单ID/状态
Exec-->>OrderMgr : 订单状态更新
OrderMgr-->>DB : 写入orders/orders_filled等
Dash->>DB : 读取信号/订单/成交/权益
Dash-->>Dash : 聚合展示与告警
```

图表来源
- [engine.py:579-800](file://quant/trading/engine.py#L579-L800)
- [execution.py:31-129](file://quant/trading/execution.py#L31-L129)
- [exchange.py:79-330](file://quant/trading/exchange.py#L79-L330)
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)

## 详细组件分析

### 数据模型（models.py）
- 枚举
  - Direction: LONG=1, SHORT=-1, FLAT=0
  - OrderType: MARKET, LIMIT, IOC
  - OrderStatus: PENDING, SUBMITTED, FILLED, PARTIALLY_FILLED, CANCELLED, REJECTED, EXPIRED
  - ExitType: SIGNAL, STOP_LOSS, TRAILING_SL, TAKE_PROFIT, TIMEOUT, RISK_STOP, ALPHA_DECAY
- 数据结构
  - AlphaSignal(symbol, direction, score, confidence, reason, alpha_name, timestamp)
  - PortfolioTarget(symbol, direction, weight, score, confidence, alpha_name, timestamp)
  - TradeIntent(symbol, direction, weight, score, confidence, alpha_name, stop_loss, take_profit, trailing_sl, timeout_hours, reason, risk_notes, timestamp)
  - Order(id, symbol, direction, order_type, quantity, price, intent, status, exchange_order_id, filled_price, filled_quantity, fee, created_at, filled_at)
  - Position(symbol, direction, entry_price, quantity, entry_time, unrealized_pnl, unrealized_pnl_pct, hours_held, stop_loss_price, take_profit_price, trailing_sl_price, peak_price)
  - TradeRecord(id, symbol, direction, alpha_name, entry_price, exit_price, quantity, entry_time, exit_time, exit_type, pnl, pnl_pct, fee_total, score, confidence, reason, risk_notes)
  - AlphaHealth(alpha_name, rolling_ic, rolling_ic_7d, rolling_ic_30d, rolling_win_rate, rolling_sharpe, signal_count_24h, avg_hold_hours, last_signal_time, is_healthy, health_notes)
- 工具函数
  - generate_trade_id(symbol, direction) -> str

```mermaid
classDiagram
class Direction { +LONG +SHORT +FLAT }
class OrderType { +MARKET +LIMIT +IOC }
class OrderStatus { +PENDING +SUBMITTED +FILLED +PARTIALLY_FILLED +CANCELLED +REJECTED +EXPIRED }
class ExitType { +SIGNAL +STOP_LOSS +TRAILING_SL +TAKE_PROFIT +TIMEOUT +RISK_STOP +ALPHA_DECAY }
class AlphaSignal { +symbol +direction +score +confidence +reason +alpha_name +timestamp }
class TradeIntent { +symbol +direction +weight +score +confidence +alpha_name +stop_loss +take_profit +trailing_sl +timeout_hours +reason +risk_notes +timestamp }
class Order { +id +symbol +direction +order_type +quantity +price +intent +status +exchange_order_id +filled_price +filled_quantity +fee +created_at +filled_at }
class Position { +symbol +direction +entry_price +quantity +entry_time +unrealized_pnl +unrealized_pnl_pct +hours_held +stop_loss_price +take_profit_price +trailing_sl_price +peak_price }
class TradeRecord { +id +symbol +direction +alpha_name +entry_price +exit_price +quantity +entry_time +exit_time +exit_type +pnl +pnl_pct +fee_total +score +confidence +reason +risk_notes }
class AlphaHealth { +alpha_name +rolling_ic +rolling_ic_7d +rolling_ic_30d +rolling_win_rate +rolling_sharpe +signal_count_24h +avg_hold_hours +last_signal_time +is_healthy +health_notes }
```

图表来源
- [models.py:12-292](file://quant/trading/models.py#L12-L292)

章节来源
- [models.py:12-292](file://quant/trading/models.py#L12-L292)

### 交易所适配器（exchange.py）
- 关键方法
  - __init__(api_key, api_secret, testnet=True, proxy=None)
  - set_safe_leverage_and_margin_mode(symbols, leverage=1) -> bool
  - submit_order(order, max_retries=3) -> Optional[dict]
  - submit_stop_loss(symbol, side, amount, stop_price) -> Optional[str]
  - submit_take_profit(symbol, side, amount, target_price) -> Optional[str]
  - cancel_all_orders(symbol) -> bool
  - update_order(order) -> bool
  - cancel_order(order) -> bool
  - cancel_order_by_id(symbol, order_id) -> bool
  - fetch_open_orders(symbol, params=None) -> list
  - get_balance() -> dict
  - get_positions() -> dict
  - get_price(symbol) -> Optional[float]
- 行为要点
  - 自动转换本地符号为CCXT合约符号（如BTC→BTC/USDT:USDT）
  - FLAT平仓使用reduceOnly避免反向开仓
  - 重试机制与确定性clientOrderId去重
  - 止损/止盈下单前取消旧单，价格按币种精度四舍五入
  - 获取持仓时过滤异常条目，失败返回None以触发引擎保护

```mermaid
flowchart TD
Start(["submit_order入口"]) --> CheckDir{"方向是否为FLAT?"}
CheckDir --> |是| GetPos["查询实际持仓侧边与入场价"]
GetPos --> SetReduceOnly["设置reduceOnly=true"]
CheckDir --> |否| SkipReduce["不设置reduceOnly"]
SetReduceOnly --> GenOID["生成确定性clientOrderId"]
SkipReduce --> GenOID
GenOID --> TrySubmit["尝试市价/限价下单"]
TrySubmit --> StatusCheck{"状态是否closed?"}
StatusCheck --> |是| FillInfo["填充成交价/数量/手续费"]
FillInfo --> FlatReturn{"是否FLAT?"}
FlatReturn --> |是| ReturnTrade["返回trade_info(pnl/pnl_pct/fee)"]
FlatReturn --> |否| ReturnNone["返回None"]
StatusCheck --> |否| Retry{"是否达到最大重试?"}
Retry --> |否| Wait["等待1s后重试"] --> TrySubmit
Retry --> |是| MarkRejected["标记REJECTED并返回None"]
```

图表来源
- [exchange.py:79-240](file://quant/trading/exchange.py#L79-L240)

章节来源
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)

### 执行引擎（execution.py）
- 关键方法
  - execute_intent(intent, current_price, capital) -> Optional[Order]
  - execute_exit(symbol, direction, quantity, reason) -> Optional[Order]
  - get_order_status(order_id) -> Optional[Order]
  - cancel_order(order_id) -> bool
  - get_pending_orders() -> List[Order]
- 行为要点
  - 多头入场优先市价，空头入场可限价当前价
  - 退出统一市价单
  - 通过ExchangeAdapter提交并维护订单缓存

章节来源
- [execution.py:17-129](file://quant/trading/execution.py#L17-L129)

### 交易引擎（engine.py）
- 关键职责
  - 初始化模式（shadow/paper/real），注入策略与风控参数
  - 启动时恢复资本、峰值价格、条件单状态
  - run_cycle(): 信号生成→去重→组合分配→风控审批→订单生成→执行→监控与快照
  - _execute_exit(): 统一平仓入口，计算双边费用、记录事件、清理条件单
- 重要流程
  - 反转信号原子化：先平仓再开新仓，失败则跳过新开仓
  - 回撤熔断：基于保证金权益与每日PnL百分比触发停止
  - 条件单对账：启动时核对交易所条件单与本地记录

```mermaid
sequenceDiagram
participant Eng as "TradingEngine"
participant Alpha as "Alpha Engine"
participant Port as "Portfolio Manager"
participant Risk as "Risk Controller"
participant OM as "Order Manager"
participant EX as "ExchangeAdapter"
Eng->>Alpha : generate_signals(universe)
Alpha-->>Eng : signals[]
Eng->>Port : allocate(signals, universe)
Port-->>Eng : targets[]
Eng->>Risk : approve(targets, positions, daily_pnl, capital)
Risk-->>Eng : intents[]
Eng->>OM : build orders from intents
Eng->>EX : submit_order(order)
EX-->>Eng : order status/filled info
Eng->>Eng : _execute_exit(reason) if FLAT/reversal
Eng-->>Eng : log events & snapshots
```

图表来源
- [engine.py:579-800](file://quant/trading/engine.py#L579-L800)
- [engine.py:354-560](file://quant/trading/engine.py#L354-L560)

章节来源
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [engine.py:579-800](file://quant/trading/engine.py#L579-L800)
- [engine.py:354-560](file://quant/trading/engine.py#L354-L560)

### Dashboard REST API（app.py）
- 认证
  - Basic Auth，用户名/密码来自环境变量DASHBOARD_USER/DASHBOARD_PASS
- 主要端点
  - GET /api/overview — 服务状态、数据库大小、最新权益、持仓数
  - GET /api/signals — 去重+UTC归一化的信号列表
  - GET /api/orders — 最近订单
  - GET /api/trades — 已成交交易（过滤RECON与不完整）
  - GET /api/equity — 权益曲线（按rowid排序）
  - GET /api/decisions — 决策日志
  - GET /api/positions — 当前持仓
  - GET /api/intents — 交易意图
  - GET /api/data_status — OI与OHLCV数据状态
  - GET /api/position_monitor — 实时仓位监控（含浮动盈亏）
  - GET /api/order_execution — 挂单状态统计
  - GET /api/health — 系统健康（调用AlphaHealthCenter）
  - GET /api/factors — 因子值与分位数（镜像alpha_engine逻辑）
  - GET /api/oi_sparklines / /api/oi_history — OI趋势
  - GET /api/system — 磁盘使用
  - GET /api/system_status — CPU/内存/磁盘/服务状态
  - GET /api/reconciliation — 对账结果
  - GET /api/research — Alpha因子库
  - GET /api/data_center — 数据库详情
  - GET /api/system_config — 策略与风控配置
  - GET /api/ic_scanner — IC扫描结果
  - GET /api/alpha_factory — 策略运行报告
  - GET /api/ws_data — 资金费率与OI最新（回退到DB）
  - GET /api/orderbook — 盘口指标（OI变化率）
- 响应示例字段
  - overview: services[], databases[], equity, open_positions, timestamp
  - signals: [{display_ts, display_date, utc_ts, symbol, direction, score, confidence, reason, alpha_name}]
  - position_monitor: {position_count, base_capital, total_pnl, total_value, equity, details{}, prices{}}
  - factors: [{symbol, factor, percentile, p_high, p_low, signal, bar}]
  - system_status: {cpu_pct, mem_pct, disk_pct, us_market, services[]}

章节来源
- [app.py:24-42](file://quant/dashboard/app.py#L24-L42)
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)

### WebSocket消息格式（data/ws_*.py）
- ws_collector_v3.py
  - 订阅频道包括资金费率、爆仓等，解析后写入buffer并按阈值flush
  - 时间戳处理：毫秒转ISO字符串
- ws_trades_collector.py
  - 订阅交易频道，解析trade数据，统计与落库
- 通用约定
  - 连接失败自动重连
  - 周期性flush缓冲，降低IO压力
  - 错误事件忽略或记录日志

章节来源
- [ws_collector_v3.py:150-187](file://quant/data/ws_collector_v3.py#L150-L187)
- [ws_trades_collector.py:88-130](file://quant/data/ws_trades_collector.py#L88-L130)

### 事件日志（event_log.py）
- 事件类型
  - ORDER_SUBMITTED, ORDER_FILLED, ORDER_FAILED
  - POSITION_OPENED, POSITION_CLOSED
  - CIRCUIT_BREAKER, CAPITAL_UPDATED, SIGNAL_GENERATED, SIGNAL_APPROVED
- 方法
  - order_submitted(trade_id, symbol, order_id, direction, quantity, price)
  - order_filled(trade_id, symbol, order_id, filled_price, filled_quantity, fee)
  - order_failed(trade_id, symbol, reason)
  - position_opened(trade_id, symbol, direction, entry_price, quantity)
  - position_closed(trade_id, symbol, exit_price, pnl, pnl_pct, reason)
  - log(EventType, trade_id, symbol, data)

章节来源
- [event_log.py:133-164](file://quant/trading/event_log.py#L133-L164)

### 健康监控（health.py）
- 监控维度
  - 数据新鲜度、Alpha滚动IC、信号频率、信号分布、系统健康分
- 输出
  - get_system_health(): {overall_score, status, components{}, details{...}}

章节来源
- [health.py:94-270](file://quant/trading/health.py#L94-L270)

## 依赖关系分析
- 模块耦合
  - engine.py依赖models、alpha_engine、portfolio、risk、order_manager、exchange、monitor、alert、health、strategy_config、drawdown_monitor、snapshot、event_log、db、shadow_exchange
  - execution.py依赖models与exchange_adapter
  - dashboard app.py依赖sqlite3、ccxt、psutil、pandas、numpy
- 外部依赖
  - CCXT（Binance Futures）
  - SQLite/DuckDB
  - Telegram（告警）
  - Systemd（服务状态）

```mermaid
graph LR
Engine["engine.py"] --> Models["models.py"]
Engine --> Alpha["alpha_engine.py"]
Engine --> Portfolio["portfolio.py"]
Engine --> Risk["risk.py"]
Engine --> OrderMgr["order_manager.py"]
Engine --> Exec["execution.py"]
Exec --> Exchange["exchange.py"]
Engine --> Monitor["monitor.py"]
Engine --> Health["health.py"]
Engine --> EventLog["event_log.py"]
Dashboard["dashboard/app.py"] --> DB[("trading_log.db / alpha_os.db")]
WS["data/ws_*.py"] --> DB
```

图表来源
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [execution.py:17-129](file://quant/trading/execution.py#L17-L129)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)

章节来源
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [execution.py:17-129](file://quant/trading/execution.py#L17-L129)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)

## 性能考量
- 重试与限流
  - ExchangeAdapter内置重试与CCXT速率限制，避免瞬时失败与API限流
- 批量与缓冲
  - WebSocket收集器按批次flush，减少DB写入压力
- 数据库访问
  - Dashboard使用短连接与超时，避免阻塞
- 内存与CPU
  - Dashboard后台线程懒加载价格抓取，降低启动开销

## 故障排查指南
- 常见错误
  - 订单被拒绝：检查reduceOnly与方向一致性、clientOrderId重复、交易所精度
  - 持仓查询返回None：引擎会中止周期，需检查网络与账户权限
  - 止损/止盈失败：确认旧单已取消、价格精度、仓位已被SL关闭导致TP不可挂
  - Dashboard认证失败：确保DASHBOARD_USER/DASHBOARD_PASS已配置
- 定位步骤
  - 查看event_log中ORDER_FAILED/POSITION_CLOSED/CIRCUIT_BREAKER事件
  - 检查health.get_system_health()各维度分数
  - 核对exchange.get_positions()/get_balance()返回值
  - 验证WS收集器日志与DB最新时间戳

章节来源
- [exchange.py:242-330](file://quant/trading/exchange.py#L242-L330)
- [engine.py:579-800](file://quant/trading/engine.py#L579-L800)
- [app.py:24-42](file://quant/dashboard/app.py#L24-L42)
- [health.py:266-270](file://quant/trading/health.py#L266-L270)

## 结论
XNLH通过清晰的层次化设计与稳健的交易所适配、事件驱动的健康监控，实现了从信号到执行的闭环。Dashboard提供丰富的REST接口便于监控与运维。建议在扩展时遵循现有模型与事件规范，保持向后兼容与可观测性。

## 附录

### 配置参数与环境变量
- 路径与数据库
  - PROJECT_ROOT、DATA_ROOT、各类DB_*路径
- 交易与策略
  - SYMBOLS、SYMBOL_MAP、PRICE_MAP、EXCHANGE_PRECISION
  - FACTOR_NAME、FACTOR_PARAMS、RISK_PARAMS、ALLOCATION_WEIGHTS、INITIAL_CAPITAL
  - BACKTEST_PARAMS
- 服务器与Dashboard
  - SERVER_HOST、SERVER_USER、SERVER_XNLH_DIR
  - DASHBOARD_PORT、DASHBOARD_HOST
- 通知
  - TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID
- 环境变量
  - XNLH_ROOT、XNLH_DATA_DIR、DASHBOARD_USER、DASHBOARD_PASS、TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID

章节来源
- [settings.py:1-185](file://quant/config/settings.py#L1-L185)

### RESTful API端点汇总
- 认证：Basic Auth（DASHBOARD_USER/DASHBOARD_PASS）
- 端点与方法
  - GET /api/overview
  - GET /api/signals
  - GET /api/orders
  - GET /api/trades
  - GET /api/equity
  - GET /api/decisions
  - GET /api/positions
  - GET /api/intents
  - GET /api/data_status
  - GET /api/position_monitor
  - GET /api/order_execution
  - GET /api/health
  - GET /api/factors
  - GET /api/oi_sparklines
  - GET /api/oi_history
  - GET /api/system
  - GET /api/system_status
  - GET /api/reconciliation
  - GET /api/research
  - GET /api/data_center
  - GET /api/system_config
  - GET /api/ic_scanner
  - GET /api/alpha_factory
  - GET /api/ws_data
  - GET /api/orderbook
- 请求/响应Schema
  - 详见“Dashboard REST API”章节中的字段说明

章节来源
- [app.py:144-800](file://quant/dashboard/app.py#L144-L800)

### 错误码与状态码
- HTTP状态码
  - 200：成功
  - 401：未授权（缺少或错误凭据）
  - 503：未配置凭据
- 订单状态
  - PENDING、SUBMITTED、FILLED、PARTIALLY_FILLED、CANCELLED、REJECTED、EXPIRED
- 事件类型
  - ORDER_SUBMITTED、ORDER_FILLED、ORDER_FAILED、POSITION_OPENED、POSITION_CLOSED、CIRCUIT_BREAKER、CAPITAL_UPDATED、SIGNAL_GENERATED、SIGNAL_APPROVED

章节来源
- [app.py:24-42](file://quant/dashboard/app.py#L24-L42)
- [models.py:24-31](file://quant/trading/models.py#L24-L31)
- [event_log.py:133-164](file://quant/trading/event_log.py#L133-L164)

### 版本管理与迁移指南
- 策略版本
  - CURRENT_VERSION来自strategy_config.py，包含factor、version、universe、risk_params、allocation_params
- 向后兼容
  - 时间戳归一化为UTC，避免新旧引擎时间格式差异
  - 信号去重按6小时周期与(symbol, direction)键
- 迁移建议
  - 升级前备份trading_log.db与alpha_os.db
  - 检查环境变量与系统服务状态
  - 验证健康中心评分与IC扫描结果

章节来源
- [app.py:637-673](file://quant/dashboard/app.py#L637-L673)
- [app.py:93-126](file://quant/dashboard/app.py#L93-L126)