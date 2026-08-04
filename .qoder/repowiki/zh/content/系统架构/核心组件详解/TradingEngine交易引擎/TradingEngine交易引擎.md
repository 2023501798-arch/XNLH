# TradingEngine交易引擎

<cite>
**本文引用的文件**
- [engine.py](file://quant/trading/engine.py)
- [order_manager.py](file://quant/trading/order_manager.py)
- [portfolio.py](file://quant/trading/portfolio.py)
- [exchange.py](file://quant/trading/exchange.py)
- [shadow_exchange.py](file://quant/trading/shadow_exchange.py)
- [models.py](file://quant/trading/models.py)
- [risk.py](file://quant/trading/risk.py)
- [strategy_config.py](file://quant/trading/strategy_config.py)
- [run_shadow.py](file://quant/run_shadow.py)
- [run_real.py](file://quant/run_real.py)
</cite>

## 更新摘要
**所做更改**
- 更新了run_cycle()方法的增强架构，实现三种不同信号类型的处理逻辑
- 完善了信号去重机制的竞态条件修复说明
- 增强了异常处理隔离的详细分析
- 添加了_pending_signal_symbols集合的使用说明
- 更新了run_cycle()、check_exits()和sync_dashboard_state()方法的独立异常处理
- 完善了last_signal_hour保存时机的详细说明
- 新增了策略配置管理器的风险管理参数动态加载机制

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
10. [附录：配置与使用示例](#附录配置与使用示例)

## 简介
本文件为XNLH量化交易系统的TradingEngine核心组件提供系统化、可操作的技术文档。内容覆盖：
- TradingEngine类的完整架构与初始化流程
- 三种运行模式（shadow/paper/real）的实现差异
- 交易循环的六个步骤执行逻辑
- 订单管理器的原子性反转处理机制
- 投资组合管理的权重分配算法
- 交易所适配器的统一接口设计
- 信号生成到订单执行的端到端流程
- 错误处理与异常恢复机制
- 性能优化建议与故障排查指南

**最新更新**：系统已实现增强的run_cycle()方法，支持三种不同信号类型（FLAT平仓、反转信号、新仓位信号）的精细化处理，并配备了全面的去重机制和改进的风险管理参数动态加载功能。

## 项目结构
TradingEngine位于trading模块，围绕"Alpha → Portfolio → Risk → Order → Execution → Monitor"的分层架构组织代码。关键入口脚本通过进程锁确保单实例运行，并按模式加载环境变量与API凭据。

```mermaid
graph TB
subgraph "启动入口"
RS["run_shadow.py"]
RR["run_real.py"]
end
subgraph "交易引擎核心"
TE["TradingEngine(engine.py)"]
AM["OrderManager(order_manager.py)"]
PM["PortfolioManager(portfolio.py)"]
RC["RiskController(risk.py)"]
EXA["ExchangeAdapter(exchange.py)"]
SE["ShadowExchange(shadow_exchange.py)"]
SCM["StrategyConfigManager(strategy_config.py)"]
MD["Models(models.py)"]
end
RS --> TE
RR --> TE
TE --> AM
TE --> PM
TE --> RC
TE --> EXA
TE --> SE
TE --> SCM
TE --> MD
```

**图表来源**
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [order_manager.py:23-150](file://quant/trading/order_manager.py#L23-L150)
- [portfolio.py:16-108](file://quant/trading/portfolio.py#L16-L108)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [shadow_exchange.py:8-174](file://quant/trading/shadow_exchange.py#L8-L174)
- [strategy_config.py:1-204](file://quant/trading/strategy_config.py#L1-L204)
- [models.py:12-292](file://quant/trading/models.py#L12-L292)

**章节来源**
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)

## 核心组件
- **TradingEngine**：主编排器，负责生命周期、模式切换、六步循环、风控与监控集成、对账与恢复。
- **OrderManager**：订单生命周期管理，去重、冲突检查、数量计算、撤销与历史追踪。
- **PortfolioManager**：基于IC或固定权重的仓位权重分配。
- **RiskController**：组合级风险校验、止损止盈/移动止损/超时退出策略。
- **ExchangeAdapter**：Binance Futures统一接口封装，含重试、reduceOnly保护、条件单提交。
- **ShadowExchange**：影子账户模拟撮合与持久化，用于回测与离线验证。
- **StrategyConfigManager**：策略配置版本管理，动态加载因子参数、风控参数、权重分配。
- **Models**：系统内数据契约（Direction、Order、TradeIntent等）。

**章节来源**
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [order_manager.py:23-150](file://quant/trading/order_manager.py#L23-L150)
- [portfolio.py:16-108](file://quant/trading/portfolio.py#L16-L108)
- [risk.py:17-203](file://quant/trading/risk.py#L17-L203)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [shadow_exchange.py:8-174](file://quant/trading/shadow_exchange.py#L8-L174)
- [strategy_config.py:1-204](file://quant/trading/strategy_config.py#L1-L204)
- [models.py:12-292](file://quant/trading/models.py#L12-L292)

## 架构总览
TradingEngine将Alpha信号转化为可执行的订单流，贯穿"信号→权重→风控→订单→执行→监控"的全链路，并在实盘/纸盘中通过交易所适配器完成下单与条件单管理；在影子模式下通过本地撮合与数据库持久化实现无网络交互的回测。

```mermaid
sequenceDiagram
participant U as "用户/调度器"
participant E as "TradingEngine"
participant A as "AlphaEngine"
participant P as "PortfolioManager"
participant R as "RiskController"
participant O as "OrderManager"
participant X as "ExchangeAdapter/ShadowExchange"
participant M as "Monitor/Alert/EventLog"
U->>E : run(interval)
loop 每周期
E->>E : 更新资金/健康/熔断
E->>A : generate_signals(symbols)
A-->>E : AlphaSignal[]
E->>P : allocate(signals, universe)
P-->>E : PortfolioTarget[]
E->>R : approve(targets, positions, capital)
R-->>E : TradeIntent[]
E->>O : process_intent(intent, price, capital, positions)
O-->>E : Order[]
E->>X : submit_order(order)
X-->>E : trade_info? / status
E->>M : log_order/log_trade/alert
E->>E : check_exits() (TP/SL/Trail/Timeout)
end
```

**图表来源**
- [engine.py:579-1002](file://quant/trading/engine.py#L579-L1002)
- [engine.py:1297-1388](file://quant/trading/engine.py#L1297-L1388)
- [exchange.py:79-240](file://quant/trading/exchange.py#L79-L240)
- [shadow_exchange.py:79-149](file://quant/trading/shadow_exchange.py#L79-L149)
- [order_manager.py:33-150](file://quant/trading/order_manager.py#L33-L150)
- [portfolio.py:30-58](file://quant/trading/portfolio.py#L30-L58)
- [risk.py:36-74](file://quant/trading/risk.py#L36-L74)

## 详细组件分析

### TradingEngine类：初始化与运行模式
- **初始化要点**
  - 注入Alpha/Portfolio/Risk/OrderManager/Exchange/Monitor/Alert/Health等组件
  - 根据mode选择ExchangeAdapter(paper/real)或ShadowExchange(shadow)
  - 从策略配置管理器注入因子参数、风控参数、权重分配
  - 启动时拉取真实余额并恢复peak_prices、last_signal_hour、活跃条件单状态
- **运行模式差异**
  - shadow：虚拟撮合，价格来自DB，余额与持仓落库，不连接交易所
  - paper：Binance测试网，启用安全杠杆与保证金模式，提交条件单
  - real：Binance主网，同上，但涉及真实资金
- **启动对账与恢复**
  - 对账本地与交易所仓位、条件单，缺失则补挂或清理
  - 恢复peak_prices与last_signal_hour避免重复信号与误触发

**章节来源**
- [engine.py:44-164](file://quant/trading/engine.py#L44-L164)
- [engine.py:165-353](file://quant/trading/engine.py#L165-L353)
- [exchange.py:48-77](file://quant/trading/exchange.py#L48-L77)

### 增强的交易循环：六种执行逻辑与三种信号类型处理
**重要更新**：run_cycle()方法现已实现三种不同信号类型的精细化处理。

1. **Alpha Engine**：生成信号，按6小时周期去重，记录信号日志与事件
2. **Portfolio Manager**：按固定权重或动态IC计算目标权重
3. **Risk Controller**：组合暴露、并发限制、可用保证金校验，输出TradeIntent
4. **Order Manager**：去重、冲突检查、数量计算（扫尾剩余保证金）、生成Order
5. **Execution Engine**：提交订单，处理成交与费用，批量写入事件，提交交易所条件单
6. **Monitor**：同步权益与持仓到数据库，刷新看板

**三种信号类型处理逻辑**：

```mermaid
flowchart TD
Start(["开始"]) --> S1["1. Alpha生成信号"]
S1 --> Check{"信号类型判断"}
Check --> |FLAT平仓| FLAT["处理FLAT信号<br/>直接平仓现有仓位"]
Check --> |反转信号| REVERSAL["处理反转信号<br/>原子平掉旧仓后开新仓"]
Check --> |新仓位信号| NEWPOS["处理新仓位信号<br/>应用去重检查后开仓"]
FLAT --> S2["2. 组合权重分配"]
REVERSAL --> S2
NEWPOS --> S2
S2 --> S3["3. 风控审批"]
S3 --> S4["4. 订单生成"]
S4 --> S5["5. 执行与条件单"]
S5 --> S6["6. 监控与对账"]
S6 --> End(["结束"])
```

**图表来源**
- [engine.py:579-1002](file://quant/trading/engine.py#L579-L1002)

**章节来源**
- [engine.py:579-1002](file://quant/trading/engine.py#L579-L1002)

### 信号去重机制：竞态条件修复与全面去重
**重要更新**：系统已修复信号去重机制中的关键竞态条件问题，并实现了全面的去重机制。

**修复前的问题**：
- last_signal_hour过早保存导致同一周期内的后续信号被错误阻止
- 多个线程同时处理信号时可能出现重复下单

**修复后的机制**：
- 引入`_pending_signal_symbols`集合跟踪待处理的信号符号
- last_signal_hour仅在订单实际成交后才保存，防止下单失败时的锁死
- 每个symbol每6H周期只写一条非FLAT信号，带EXECUTED/BLOCKED/REVERSAL/HOLDING状态
- DB级别的去重检查，防止重启后重复处理

**关键代码逻辑**：
```python
# 第784行：创建待处理符号集合
_pending_signal_symbols = set()
for sig in active_signals:
    if sig.direction != Direction.FLAT:
        _pending_signal_symbols.add(sig.symbol)

# 第966-969行：订单成交后才保存last_signal_hour
if order.symbol in _pending_signal_symbols:
    self._save_last_signal_hour(order.symbol, sig_period)
    self.last_signal_hour[order.symbol] = sig_period
    _pending_signal_symbols.discard(sig.symbol)
```

**章节来源**
- [engine.py:784-787](file://quant/trading/engine.py#L784-L787)
- [engine.py:966-969](file://quant/trading/engine.py#L966-969)
- [engine.py:258-290](file://quant/trading/engine.py#L258-L290)

### 异常处理隔离：增强系统稳定性
**重要更新**：系统实现了独立的try/except块处理run_cycle()、check_exits()和sync_dashboard_state()操作。

**隔离策略**：
- **run_cycle()**：主交易循环，包含完整的信号处理和订单执行
- **check_exits()**：独立异常处理，即使主循环失败仍执行退出检查
- **sync_dashboard_state()**：独立异常处理，确保监控数据同步不受影响

**关键代码逻辑**：
```python
# 第1798-1817行：run_cycle异常处理
try:
    self.run_cycle()
    _cycle_ok = True
    consecutive_errors = 0
except KeyboardInterrupt:
    print('\nTrading Engine stopped.')
    event_log.log(EventType.ENGINE_STOPPED)
    break
except Exception as e:
    consecutive_errors += 1
    print(f'  run_cycle error ({consecutive_errors}/{max_consecutive_errors}): {e}')
    self.alert.error(str(e))
    event_log.log(EventType.API_FAILED, data={'error': str(e), 'stage': 'run_cycle'})
    # 连续错误保护模式
    if consecutive_errors >= max_consecutive_errors:
        time.sleep(300)
        consecutive_errors = 0

# 第1820-1824行：check_exits独立处理
try:
    self.check_exits()
except Exception as exit_err:
    print(f'  [Engine] check_exits error (non-fatal): {exit_err}')
    event_log.log(EventType.API_FAILED, data={'error': str(exit_err), 'stage': 'check_exits'})

# 第1827-1831行：sync_dashboard_state独立处理
try:
    self.sync_dashboard_state()
except Exception as sync_err:
    print(f'  [Engine] sync_dashboard_state error (non-fatal): {sync_err}')
```

**章节来源**
- [engine.py:1798-1817](file://quant/trading/engine.py#L1798-L1817)
- [engine.py:1820-1824](file://quant/trading/engine.py#L1820-L1824)
- [engine.py:1827-1831](file://quant/trading/engine.py#L1827-L1831)

### 订单管理器：原子性反转处理
- **去重与冲突检查**：pending_orders防止重复下单；同方向重复开仓拒绝
- **FLAT平仓**：直接生成市价平仓单，优先取消待成交订单
- **反手信号**：先由Engine调用_execute_exit原子平掉旧仓，再进入新方向下单
- **数量计算**：按权重×资金计算名义价值，结合STEP_SIZE/MIN_QTY/MIN_COST约束，向下取整防超买
- **扫尾模式**：传入available_free_margin时，最后一仓自动倾斜使用剩余保证金（留手续费缓冲）

```mermaid
classDiagram
class OrderManager {
+process_intent(intent, price, capital, positions, free_margin) Order
+process_exit(symbol, direction, quantity, reason, price) Order
+on_order_filled(order) void
+on_order_cancelled(order) void
+cancel_pending(symbol) bool
+cancel_all() Order[]
+get_pending() Order[]
+get_history(limit) Order[]
-pending_orders : Dict
-order_history : List
}
```

**图表来源**
- [order_manager.py:23-150](file://quant/trading/order_manager.py#L23-L150)
- [order_manager.py:152-227](file://quant/trading/order_manager.py#L152-L227)

**章节来源**
- [order_manager.py:23-150](file://quant/trading/order_manager.py#L23-L150)
- [order_manager.py:152-227](file://quant/trading/order_manager.py#L152-L227)

### 投资组合管理：权重分配算法
- **固定权重**：若注入FIXED_IC则直接使用，否则回退动态IC
- **动态IC**：读取OI与OHLCV数据，滚动相关系数计算IC，归一化为权重
- **输出PortfolioTarget**：包含symbol、direction、weight及alpha元信息

```mermaid
flowchart TD
A["输入 signals"] --> B{"是否注入FIXED_IC?"}
B -- 是 --> C["使用固定权重"]
B -- 否 --> D["读取OI+OHLCV计算滚动IC"]
D --> E["归一化权重"]
C --> F["生成 PortfolioTarget[]"]
E --> F
```

**图表来源**
- [portfolio.py:30-108](file://quant/trading/portfolio.py#L30-L108)

**章节来源**
- [portfolio.py:30-108](file://quant/trading/portfolio.py#L30-L108)

### 交易所适配器：统一接口设计
- **统一符号映射**：_ccxt_symbol将BTC转换为BTC/USDT:USDT
- **安全设置**：set_safe_leverage_and_margin_mode强制CROSS与低杠杆
- **下单与重试**：submit_order内置重试、clientOrderId幂等、FLAT强制reduceOnly
- **条件单**：submit_stop_loss(STOP_MARKET)、submit_take_profit(LIMIT reduceOnly)
- **查询与撤销**：fetch_open_orders、cancel_all_orders、cancel_order_by_id
- **余额与持仓**：get_balance返回wallet/margin/free/used；get_positions标准化base symbol

```mermaid
classDiagram
class ExchangeAdapter {
+set_safe_leverage_and_margin_mode(symbols, leverage) bool
+submit_order(order, max_retries) dict
+submit_stop_loss(symbol, side, amount, stop_price) string
+submit_take_profit(symbol, side, amount, target_price) string
+cancel_all_orders(symbol) bool
+update_order(order) bool
+cancel_order(order) bool
+cancel_order_by_id(symbol, order_id) bool
+fetch_open_orders(symbol, params) list
+get_balance() dict
+get_positions() dict
+get_price(symbol) float
-_ccxt_symbol(symbol) string
}
```

**图表来源**
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)

**章节来源**
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)

### 影子交易所：撮合与持久化
- **虚拟撮合**：按当前价格立即成交，记录费用与盈亏
- **仓位管理**：同方向重复开仓拒绝；反向需先平仓
- **余额维护**：free/used/total按持仓与未实现盈亏动态计算
- **持久化**：shadow_positions与shadow_state表保存状态

**章节来源**
- [shadow_exchange.py:8-174](file://quant/trading/shadow_exchange.py#L8-L174)

### 风控控制器：退出策略与风险管理参数
**重要更新**：风控参数现在通过策略配置管理器动态加载。

- **固定止损/止盈**、移动止损（基于bar-boundary peak）、超时退出
- **实盘模式**使用交易所条件单为主，引擎作为兜底检查
- **影子模式**实时维护peak并判断移动止损
- **动态参数加载**：从StrategyConfigManager获取最新的risk_params配置

**章节来源**
- [risk.py:76-203](file://quant/trading/risk.py#L76-L203)

### 策略配置管理器：风险管理参数动态加载
**新增组件**：StrategyConfigManager提供策略配置的版本管理和动态加载功能。

- **版本控制**：支持策略配置的版本化管理和切换
- **参数注入**：动态加载factor_params、risk_params、allocation_params
- **数据库持久化**：所有配置变更都保存到trading_log.db中
- **懒加载机制**：避免import时的副作用，提高启动性能

**章节来源**
- [strategy_config.py:1-204](file://quant/trading/strategy_config.py#L1-L204)

## 依赖关系分析
- **TradingEngine**依赖AlphaEngine、PortfolioManager、RiskController、OrderManager、ExchangeAdapter/ShadowExchange、Monitor、Alert、Health、DrawdownMonitor、Snapshot、EventLog、DailyReport、DB、StrategyConfigManager
- **OrderManager**依赖models中的Direction、OrderType、OrderStatus、Position
- **PortfolioManager**依赖SQLite与pandas/numpy进行IC计算
- **ExchangeAdapter**依赖ccxt与Binance Futures API
- **StrategyConfigManager**依赖SQLite数据库进行配置版本管理

```mermaid
graph LR
TE["TradingEngine"] --> AM["OrderManager"]
TE --> PM["PortfolioManager"]
TE --> RC["RiskController"]
TE --> EX["ExchangeAdapter/ShadowExchange"]
TE --> SC["StrategyConfigManager"]
TE --> MD["Models"]
PM --> DB["alpha_os.db"]
EX --> CCXT["ccxt.binance"]
SC --> TDB["trading_log.db"]
```

**图表来源**
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [portfolio.py:60-108](file://quant/trading/portfolio.py#L60-L108)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [strategy_config.py:1-204](file://quant/trading/strategy_config.py#L1-L204)

**章节来源**
- [engine.py:33-164](file://quant/trading/engine.py#L33-L164)
- [portfolio.py:60-108](file://quant/trading/portfolio.py#L60-L108)
- [exchange.py:14-514](file://quant/trading/exchange.py#L14-L514)
- [strategy_config.py:1-204](file://quant/trading/strategy_config.py#L1-L204)

## 性能考量
- **减少不必要的数据库访问**：批量写入事件与快照，避免频繁IO
- **合理轮询间隔**：paper/real模式短间隔（如10s），shadow模式较长（如300s）
- **条件单优先级**：以交易所条件单为主，降低本地CPU与网络开销
- **内存控制**：订单历史限制最大长度，避免泄漏
- **幂等与重试**：clientOrderId唯一、下单重试避免重复成交
- **峰值更新对齐**：6H bar闭合更新peak，避免高频tick导致的误触发
- **异常处理隔离**：各模块独立try/except，单个模块失败不影响整体运行
- **懒加载优化**：StrategyConfigManager使用懒加载避免import时副作用

**章节来源**
- [engine.py:1798-1831](file://quant/trading/engine.py#L1798-L1831)
- [strategy_config.py:192-204](file://quant/trading/strategy_config.py#L192-L204)

## 故障排查指南
- **常见错误定位**
  - **下单失败**：查看ExchangeAdapter.submit_order重试与异常日志
  - **条件单未生效**：核对_submit_stop_orders_for_existing_positions与_verify_stop_orders
  - **重复信号**：检查_last_logged_signals与last_signal_hour持久化
  - **余额不一致**：核对_get_daily_pnl_pct与sync_dashboard_state
- **恢复与对账**
  - **启动时对账**仓位与条件单，缺失则补挂或清理
  - **外部平仓**（交易所触发）通过_reconcile_external_exit拉取成交并落库
- **熔断与健康**
  - **回撤熔断触发后**仅停止新开仓，仍会监控已持头寸的退出
  - **健康检查每小时一次**，数据陈旧/信号频率异常/Alpha健康度告警
- **异常处理诊断**
  - **连续错误保护**：连续5次错误进入保护模式休眠5分钟
  - **模块隔离**：check_exits和sync_dashboard_state独立异常处理，确保核心功能不受影响
- **配置问题排查**
  - **策略配置加载失败**：检查trading_log.db中的strategy_config表
  - **参数不生效**：确认config_manager.get_active_config()返回正确的配置版本

**章节来源**
- [engine.py:1297-1388](file://quant/trading/engine.py#L1297-L1388)
- [engine.py:1400-1564](file://quant/trading/engine.py#L1400-L1564)
- [engine.py:1721-1757](file://quant/trading/engine.py#L1721-L1757)
- [engine.py:1798-1831](file://quant/trading/engine.py#L1798-L1831)
- [strategy_config.py:132-146](file://quant/trading/strategy_config.py#L132-L146)

## 结论
TradingEngine通过清晰的分层与严格的对账恢复机制，实现了从信号到执行的稳定闭环。其三种运行模式覆盖了从离线验证到实盘交易的完整场景；订单管理器与交易所适配器确保了下单的安全性与幂等性；投资组合与风控模块提供了机构级的风险控制能力。配合健康检查与熔断机制，系统在复杂市场环境下具备较强的鲁棒性。

**最新改进**：增强的run_cycle()方法实现了三种不同信号类型的精细化处理，全面的去重机制修复了竞态条件问题，策略配置管理器的引入使得风险管理参数可以动态加载和版本管理，进一步提升了系统的稳定性和灵活性。

## 附录：配置与使用示例
- **配置不同交易模式**
  - **Shadow模式**：运行run_shadow.py，无需API密钥，适合离线回测
  - **Paper模式**：运行run_real.py并设置BINANCE_API_KEY/BINANCE_API_SECRET，testnet=True
  - **Real模式**：同上，testnet=False，注意杠杆与保证金模式设置
- **信号生成到订单执行流程**
  - AlphaEngine生成AlphaSignal → PortfolioManager分配权重 → RiskController审批 → OrderManager生成Order → ExchangeAdapter提交 → Monitor记录与通知
- **错误处理与异常恢复**
  - **下单异常**：捕获异常并记录event_log，必要时进入保护模式休眠
  - **外部平仓**：通过_reconcile_external_exit拉取成交并落库，保证一致性
  - **模块隔离**：各功能模块独立异常处理，单个失败不影响整体运行
- **策略配置管理**
  - **查看当前配置**：通过config_manager.get_active_config()获取
  - **配置版本管理**：所有配置变更自动保存到trading_log.db
  - **动态参数加载**：运行时从数据库加载最新的risk_params和allocation_params

**章节来源**
- [run_shadow.py:1-38](file://quant/run_shadow.py#L1-L38)
- [run_real.py:1-47](file://quant/run_real.py#L1-L47)
- [engine.py:1648-1769](file://quant/trading/engine.py#L1648-L1769)
- [engine.py:1798-1831](file://quant/trading/engine.py#L1798-L1831)
- [strategy_config.py:132-146](file://quant/trading/strategy_config.py#L132-L146)