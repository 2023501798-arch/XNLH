# RESTful API接口

<cite>
**本文引用的文件**   
- [dca/dashboard_server.py](file://dca/dashboard_server.py)
- [quant/quant/dashboard/app.py](file://quant/quant/dashboard/app.py)
- [quant/scripts/audit_dashboard_apis.py](file://quant/scripts/audit_dashboard_apis.py)
- [dca/config.py](file://dca/config.py)
- [quant/trading/health.py](file://quant/trading/health.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细接口说明](#详细接口说明)
6. [依赖关系分析](#依赖关系分析)
7. [性能与限流](#性能与限流)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：客户端集成与调试](#附录客户端集成与调试)

## 简介
本文件为 XNLH 量化交易系统的 RESTful API 接口文档，覆盖两类服务：
- DCA Dashboard（定投看板）：提供系统概览、持仓、资金曲线、买入记录、资金费率、报表、日志、健康检查以及引擎启停控制等。
- Shadow Trading Monitor（影子盘监控）：基于 SQLite 的只读监控接口，提供信号、订单、成交、权益、决策、因子、数据状态、系统信息、研究库等。

认证机制：
- DCA Dashboard：可选的 Bearer Token 鉴权（通过环境变量 DASHBOARD_API_KEY 配置），未配置时不强制校验；已配置则所有受保护端点需携带 Authorization: Bearer <key>。
- Shadow Trading Monitor：使用 HTTP Basic Auth（用户名/密码由环境变量 DASHBOARD_USER/DASHBOARD_PASS 指定）。

版本管理：
- 当前接口以 /api/* 为主，部分页面路由包含 v3 等前端入口，API 本身未显式版本号前缀。建议调用方对响应字段进行兼容性处理。

安全与最佳实践：
- 生产环境务必启用认证（DCA 的 DASHBOARD_API_KEY 或 Shadow 的 Basic Auth）。
- 仅暴露必要端口至内网，避免公网直连。
- 合理设置请求超时与重试策略，避免雪崩。

## 项目结构
XNLH 的 Web API 主要由两个 Flask 应用组成：
- dca/dashboard_server.py：DCA 定投看板的 API 与静态页面服务。
- quant/quant/dashboard/app.py：Shadow Trading Monitor 的只读监控 API。

```mermaid
graph TB
subgraph "DCA 看板"
A["Flask App<br/>/api/*"] --> A1["GET /api/overview"]
A --> A2["GET /api/positions"]
A --> A3["GET /api/equity"]
A --> A4["GET /api/buys"]
A --> A5["GET /api/funding"]
A --> A6["GET /api/report"]
A --> A7["GET /api/verify"]
A --> A8["GET /api/health"]
A --> A9["GET /api/logs"]
A --> A10["POST /api/start"]
A --> A11["POST /api/stop"]
end
subgraph "Shadow 监控"
B["Flask App<br/>/api/*"] --> B1["GET /api/overview"]
B --> B2["GET /api/signals"]
B --> B3["GET /api/orders"]
B --> B4["GET /api/trades"]
B --> B5["GET /api/equity"]
B --> B6["GET /api/decisions"]
B --> B7["GET /api/positions"]
B --> B8["GET /api/intents"]
B --> B9["GET /api/data_status"]
B --> B10["GET /api/position_monitor"]
B --> B11["GET /api/order_execution"]
B --> B12["GET /api/health"]
B --> B13["GET /api/factors"]
B --> B14["GET /api/system"]
B --> B15["GET /api/system_status"]
B --> B16["GET /api/reconciliation"]
B --> B17["GET /api/research"]
B --> B18["GET /api/data_center"]
B --> B19["GET /api/system_config"]
B --> B20["GET /api/ic_scanner"]
B --> B21["GET /api/alpha_factory"]
B --> B22["GET /api/ws_data"]
B --> B23["GET /api/orderbook"]
end
```

图表来源
- [dca/dashboard_server.py:113-398](file://dca/dashboard_server.py#L113-L398)
- [quant/quant/dashboard/app.py:50-516](file://quant/quant/dashboard/app.py#L50-L516)

章节来源
- [dca/dashboard_server.py:1-404](file://dca/dashboard_server.py#L1-L404)
- [quant/quant/dashboard/app.py:1-520](file://quant/quant/dashboard/app.py#L1-L520)

## 核心组件
- DCA 看板服务（Flask）
  - 提供系统概览、持仓详情、资金曲线、买入记录、资金费率、月度/年度报表、仓位校验、健康检查、最近日志、引擎启停控制。
  - 可选 Bearer Token 鉴权（DASHBOARD_API_KEY）。
  - 内部缓存摘要数据以减少外部调用压力。
- Shadow 监控服务（Flask）
  - 读取 trading_log.db、alpha_os.db、knowledge.db 等数据库，提供只读监控接口。
  - 使用 HTTP Basic Auth（DASHBOARD_USER/DASHBOARD_PASS）。
  - 提供因子计算、系统资源、数据状态、研究库、订单执行监控等丰富接口。

章节来源
- [dca/dashboard_server.py:113-398](file://dca/dashboard_server.py#L113-L398)
- [quant/quant/dashboard/app.py:50-516](file://quant/quant/dashboard/app.py#L50-L516)

## 架构总览
```mermaid
sequenceDiagram
participant Client as "客户端"
participant DCA as "DCA 看板服务"
participant Engine as "DCA 引擎(内存)"
participant Tracker as "资金曲线追踪器(内存)"
participant FS as "文件系统(state/logs)"
Client->>DCA : GET /api/overview
DCA->>Engine : get_summary()
Engine-->>DCA : summary
DCA-->>Client : {uptime, total_invested_rmb, total_cost_usdt, ...}
Client->>DCA : POST /api/start
DCA->>FS : 删除 paused 标志
DCA-->>Client : {status : ok, paused : false}
Client->>DCA : GET /api/logs
DCA->>FS : 读取 dca.log 尾部
DCA-->>Client : {lines : [...]}
```

图表来源
- [dca/dashboard_server.py:113-141](file://dca/dashboard_server.py#L113-L141)
- [dca/dashboard_server.py:380-398](file://dca/dashboard_server.py#L380-L398)
- [dca/dashboard_server.py:352-364](file://dca/dashboard_server.py#L352-L364)

## 详细接口说明

### 通用约定
- 基础路径：/api
- 内容类型：application/json
- 成功状态码：200
- 常见错误状态码：
  - 401 Unauthorized：认证失败或缺少必要凭据
  - 403 Forbidden：权限不足（如未配置但要求鉴权）
  - 500 Internal Server Error：服务器内部异常
  - 503 Service Unavailable：依赖服务不可用（如引擎未就绪）

- 统一错误体示例（当存在错误时）：
  - {"error": "描述信息"}

- 分页与限制：
  - 多数列表接口返回固定上限（如 LIMIT 100/200/2000），调用方按需处理。

### 认证机制
- DCA 看板（Bearer Token）
  - 通过环境变量 DASHBOARD_API_KEY 配置密钥。
  - 若已配置，需在请求头携带 Authorization: Bearer <key>。
  - 未配置时不强制校验。
- Shadow 监控（HTTP Basic Auth）
  - 通过环境变量 DASHBOARD_USER 和 DASHBOARD_PASS 配置用户名与密码。
  - 所有请求需携带 Basic 认证头。

章节来源
- [dca/dashboard_server.py:367-377](file://dca/dashboard_server.py#L367-L377)
- [quant/quant/dashboard/app.py:24-42](file://quant/quant/dashboard/app.py#L24-L42)

### DCA 看板 API

#### GET /api/overview
- 功能：系统概览（投资总额、成本、市值、盈亏、运行时长、是否暂停等）
- 参数：无
- 响应体字段：
  - uptime: string
  - uptime_seconds: number
  - total_invested_rmb: number
  - total_cost_usdt: number
  - total_buys: number
  - total_value_usdt: number
  - total_pnl_usdt: number
  - total_pnl_pct: number
  - mode: string（固定 live）
  - paused: boolean
  - last_updated: string
- 状态码：200；若引擎未就绪返回 503 且 error=engine not ready

章节来源
- [dca/dashboard_server.py:113-141](file://dca/dashboard_server.py#L113-L141)

#### GET /api/positions
- 功能：持仓详情（币种、价格、数量、成本、市值、盈亏、杠杆、下次买入金额等）
- 参数：无
- 响应体字段：
  - positions: array of object
    - asset: string
    - current_price: number
    - avg_price: number
    - total_size: number
    - total_cost_usdt: number
    - market_value: number
    - pnl_usdt: number
    - pnl_pct: number
    - buy_count: number
    - ref_price: number
    - last_buy_date: string
    - is_dip: boolean
    - next_buy_rmb: number
    - daily_qty: number
    - dip_qty: number
    - leverage: number
- 状态码：200；若引擎未就绪返回 503

章节来源
- [dca/dashboard_server.py:143-179](file://dca/dashboard_server.py#L143-L179)

#### GET /api/equity
- 功能：资金曲线历史（时间序列）
- 参数：无
- 响应体字段：
  - data: array of object
    - date: string
    - equity: number
- 状态码：200；若无 tracker 返回空数组

章节来源
- [dca/dashboard_server.py:182-197](file://dca/dashboard_server.py#L182-L197)

#### GET /api/buys
- 功能：买入记录（按时间倒序）
- 参数：无
- 响应体字段：
  - buys: array of object
    - asset: string
    - time: string
    - price: number
    - size: number
    - cost_usdt: number
    - cost_rmb: number
    - reason: string
    - order_id: string
- 状态码：200；若引擎未就绪返回 503

章节来源
- [dca/dashboard_server.py:200-224](file://dca/dashboard_server.py#L200-L224)

#### GET /api/funding
- 功能：资金费率信息（当前费率、日/年费用估算、累计费用）
- 参数：无
- 响应体字段：
  - funding: array of object
    - asset: string
    - current_rate: number
    - current_rate_pct: number
    - daily_cost_est: number
    - annual_cost_est: number
    - total_funding_fee: number
- 状态码：200；若引擎未就绪返回 503

章节来源
- [dca/dashboard_server.py:227-248](file://dca/dashboard_server.py#L227-L248)

#### GET /api/report
- 功能：月度/年度收益报表（聚合买入记录）
- 参数：无
- 响应体字段：
  - monthly: array of object（month, cost_usdt, size, buys）
  - yearly: array of object（year, cost_usdt, size, buys）
  - total_value_usdt: number
- 状态码：200；若引擎未就绪返回 503

章节来源
- [dca/dashboard_server.py:251-316](file://dca/dashboard_server.py#L251-L316)

#### GET /api/verify
- 功能：仓位校验结果（上次校验时间与结果）
- 参数：无
- 响应体字段：
  - time: string
  - ok: boolean
  - result: object
- 状态码：200；若引擎未就绪返回 503

章节来源
- [dca/dashboard_server.py:319-330](file://dca/dashboard_server.py#L319-L330)

#### GET /api/health
- 功能：健康检查（引擎与 tracker 就绪情况、运行时长、是否暂停）
- 参数：无
- 响应体字段：
  - status: string（ok/degraded/paused）
  - paused: boolean
  - engine_ready: boolean
  - tracker_ready: boolean
  - uptime_seconds: number
  - uptime: string
  - last_check: string
- 状态码：200

章节来源
- [dca/dashboard_server.py:333-349](file://dca/dashboard_server.py#L333-L349)

#### GET /api/logs
- 功能：最近日志（读取 dca.log 尾部最多 200 行）
- 参数：无
- 响应体字段：
  - lines: array of string
- 状态码：200

章节来源
- [dca/dashboard_server.py:352-364](file://dca/dashboard_server.py#L352-L364)

#### POST /api/start
- 功能：恢复引擎（删除 paused 标志）
- 参数：无
- 响应体字段：
  - status: string（ok）
  - paused: boolean（false）
- 认证：需要 Bearer Token（若已配置）
- 状态码：200；认证失败返回 401

章节来源
- [dca/dashboard_server.py:380-387](file://dca/dashboard_server.py#L380-L387)

#### POST /api/stop
- 功能：暂停引擎（写入 paused 标志）
- 参数：无
- 响应体字段：
  - status: string（ok）
  - paused: boolean（true）
- 认证：需要 Bearer Token（若已配置）
- 状态码：200；认证失败返回 401

章节来源
- [dca/dashboard_server.py:390-397](file://dca/dashboard_server.py#L390-L397)

### Shadow 监控 API

#### GET /api/overview
- 功能：服务与数据库概览（服务状态、数据库大小、最新权益、开仓数、时间戳）
- 参数：无
- 响应体字段：
  - services: array of object（name, status）
  - databases: array of object（name, size_mb）
  - equity: object or null
  - open_positions: number
  - timestamp: string
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:50-70](file://quant/quant/dashboard/app.py#L50-L70)

#### GET /api/signals
- 功能：信号列表（按时间倒序，最多 100 条）
- 参数：无
- 响应体字段：array of object（来自 signals 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:73-76](file://quant/quant/dashboard/app.py#L73-L76)

#### GET /api/orders
- 功能：订单列表（按时间倒序，最多 100 条）
- 参数：无
- 响应体字段：array of object（来自 orders 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:78-80](file://quant/quant/dashboard/app.py#L78-L80)

#### GET /api/trades
- 功能：成交列表（按时间倒序，最多 100 条）
- 参数：无
- 响应体字段：array of object（来自 trades 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:83-85](file://quant/quant/dashboard/app.py#L83-L85)

#### GET /api/equity
- 功能：权益历史（按时间升序）
- 参数：无
- 响应体字段：array of object（来自 equity 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:88-90](file://quant/quant/dashboard/app.py#L88-L90)

#### GET /api/decisions
- 功能：决策日志（按时间倒序，最多 100 条）
- 参数：无
- 响应体字段：array of object（来自 decision_log 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:93-95](file://quant/quant/dashboard/app.py#L93-L95)

#### GET /api/positions
- 功能：当前持仓（shadow_positions）
- 参数：无
- 响应体字段：array of object（来自 shadow_positions 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:98-100](file://quant/quant/dashboard/app.py#L98-L100)

#### GET /api/intents
- 功能：意图记录（按时间倒序，最多 100 条）
- 参数：无
- 响应体字段：array of object（来自 intents 表）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:103-105](file://quant/quant/dashboard/app.py#L103-L105)

#### GET /api/data_status
- 功能：数据新鲜度（OI 与 OHLCV 各 symbol 的最新时间戳与计数）
- 参数：无
- 响应体字段：
  - open_interest: array of object（symbol, cnt, last_ts）
  - ohlcv_1h: array of object（symbol, cnt, last_ts）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:108-112](file://quant/quant/dashboard/app.py#L108-L112)

#### GET /api/position_monitor
- 功能：实时仓位监控（浮动盈亏，优先从交易所获取实时价，回退到数据库）
- 参数：无
- 响应体字段：
  - position_count: number
  - base_capital: number
  - total_pnl: number
  - total_value: number
  - equity: number
  - details: object（每个 symbol 的 side、quantity、entry_price、current_price、entry_value、current_value、pnl、pnl_pct、entry_time）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:115-206](file://quant/quant/dashboard/app.py#L115-L206)

#### GET /api/order_execution
- 功能：订单执行监控（挂单状态统计与明细）
- 参数：无
- 响应体字段：
  - order_count: number
  - pending: number
  - rejected: number
  - filled: number
  - details: array of object（ts, order_id, symbol, direction, order_type, quantity, filled_price, status）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:209-228](file://quant/quant/dashboard/app.py#L209-L228)

#### GET /api/health
- 功能：系统健康状态（综合评分与组件分数）
- 参数：无
- 响应体字段：
  - overall_score: number
  - status: string（Healthy/Warning/Critical）
  - components: object（data, alpha, signal_frequency, signal_distribution）
  - details: object（data, alpha, frequency, distribution）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:231-239](file://quant/quant/dashboard/app.py#L231-L239)
- [quant/trading/health.py:266-303](file://quant/trading/health.py#L266-L303)

#### GET /api/factors
- 功能：因子值与百分位（BTC/HYPE/ZEC，基于 OI 变化率）
- 参数：无
- 响应体字段：array of object（symbol, factor, percentile, p_high, p_low, signal）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:242-276](file://quant/quant/dashboard/app.py#L242-L276)

#### GET /api/system
- 功能：磁盘使用情况（总量、已用、百分比）
- 参数：无
- 响应体字段：
  - disk_total_gb: number
  - disk_used_gb: number
  - disk_pct: number
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:279-286](file://quant/quant/dashboard/app.py#L279-L286)

#### GET /api/system_status
- 功能：硬件与环境状态（CPU、内存、磁盘、美股开盘状态、服务状态与内存占用）
- 参数：无
- 响应体字段：
  - cpu_pct: number
  - mem_pct: number
  - disk_pct: number
  - us_market: string（OPEN/CLOSED）
  - services: array of object（name, status, memory_mb）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:293-333](file://quant/quant/dashboard/app.py#L293-L333)

#### GET /api/reconciliation
- 功能：对账状态日志（最近 50 条决策日志中的对账标记）
- 参数：无
- 响应体字段：array of object（time, local_positions, exchange_positions, mismatch, orphan_orders_cancelled）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:336-349](file://quant/quant/dashboard/app.py#L336-L349)

#### GET /api/research
- 功能：Alpha 因子库（名称、状态、类别、方向、最新验证指标）
- 参数：无
- 响应体字段：array of object（id, name, status, category, direction, latest_pf, latest_wr, latest_trades）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:352-369](file://quant/quant/dashboard/app.py#L352-L369)

#### GET /api/data_center
- 功能：数据库详细信息（大小、表名与行数）
- 参数：无
- 响应体字段：array of object（name, size_mb, tables: [{name, rows}]）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:372-407](file://quant/quant/dashboard/app.py#L372-L407)

#### GET /api/system_config
- 功能：核心配置参数（策略与风控）
- 参数：无
- 响应体字段：
  - strategy: object（signal, threshold, direction, tp_pct, sl_pct, pos_pct, leverage, max_hold_hours, regime_filter, us_hours）
  - risk: object（max_consecutive_losses, cooldown_minutes, max_slippage_bps, max_consecutive_slippage）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:410-432](file://quant/quant/dashboard/app.py#L410-L432)

#### GET /api/ic_scanner
- 功能：IC 扫描器状态（占位）
- 参数：无
- 响应体字段：
  - status: string
  - latest_report: string
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:435-440](file://quant/quant/dashboard/app.py#L435-L440)

#### GET /api/alpha_factory
- 功能：Alpha Factory 状态（占位）
- 参数：无
- 响应体字段：
  - status: string
  - log: string
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:443-448](file://quant/quant/dashboard/app.py#L443-L448)

#### GET /api/ws_data
- 功能：WebSocket 实时数据回退（从 alpha_os.db 拉取最新资金费率与 OI）
- 参数：无
- 响应体字段：
  - stats: object（trades, tickers, open_interest, funding_rate, liquidations）
  - funding_rate: array of object（symbol, rate, next_rate, ts）
  - oi: array of object（symbol, oi, oi_ccy, ts）
  - timestamp: string
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:451-486](file://quant/quant/dashboard/app.py#L451-L486)

#### GET /api/orderbook
- 功能：订单簿模拟（基于因子与 OHLCV 的兼容实现）
- 参数：无
- 响应体字段：
  - status: string
  - total_rows: number
  - latest: array of object（symbol, last_price, imbalance, spread, timestamp）
  - per_symbol: array of object（symbol, cnt）
- 状态码：200

章节来源
- [quant/quant/dashboard/app.py:489-515](file://quant/quant/dashboard/app.py#L489-L515)

## 依赖关系分析
- DCA 看板服务依赖：
  - 内存中的引擎与 tracker（由 run.py 注入）
  - 文件系统 state 与 logs（用于暂停标志与日志读取）
  - 可选环境变量 DASHBOARD_API_KEY（鉴权）
- Shadow 监控服务依赖：
  - SQLite 数据库 trading_log.db、alpha_os.db、knowledge.db
  - 环境变量 DASHBOARD_USER/DASHBOARD_PASS（Basic Auth）
  - 可选 ccxt Binance 实时行情（回退到数据库）

```mermaid
graph LR
DCA["DCA 看板服务"] --> State["state/* 文件"]
DCA --> Logs["logs/dca.log"]
DCA --> EnvKey["环境变量 DASHBOARD_API_KEY"]
Shadow["Shadow 监控服务"] --> DB1["trading_log.db"]
Shadow --> DB2["alpha_os.db"]
Shadow --> DB3["knowledge.db"]
Shadow --> EnvAuth["环境变量 DASHBOARD_USER/DASHBOARD_PASS"]
Shadow --> CCXT["ccxt Binance可选"]
```

图表来源
- [dca/dashboard_server.py:113-398](file://dca/dashboard_server.py#L113-L398)
- [quant/quant/dashboard/app.py:15-17](file://quant/quant/dashboard/app.py#L15-L17)
- [quant/quant/dashboard/app.py:24-42](file://quant/quant/dashboard/app.py#L24-L42)

章节来源
- [dca/dashboard_server.py:113-398](file://dca/dashboard_server.py#L113-L398)
- [quant/quant/dashboard/app.py:15-42](file://quant/quant/dashboard/app.py#L15-L42)

## 性能与限流
- DCA 看板：
  - 摘要数据缓存（30 秒过期），减少外部调用压力。
  - 日志读取限制为最近 200 行。
  - 资金曲线限制最多 2000 个点。
- Shadow 监控：
  - 列表接口默认 LIMIT 100/200，避免大结果集。
  - 数据库查询超时 10 秒，防止阻塞。
- 限流策略：
  - 代码中未内置速率限制中间件。建议在反向代理层（Nginx/Cloudflare）或网关层实施限流与熔断。
- 并发与连接池：
  - SQLite 为单写多读，注意并发写入场景；必要时引入 WAL 模式与连接池。

[本节为通用指导，无需特定文件引用]

## 故障排查指南
- 常见问题与定位：
  - 引擎未就绪（DCA）：返回 503 且 error=engine not ready。检查引擎进程与状态文件。
  - 认证失败（DCA）：返回 401 unauthorized。确认 Authorization 头格式与密钥正确。
  - 认证失败（Shadow）：返回 401 Unauthorized。检查 Basic Auth 用户名/密码。
  - 数据库不可用：返回错误对象或空结果。检查数据库路径与权限。
  - 健康检查异常：查看 /api/health 的 components 与 details，定位具体模块问题。
- 诊断工具：
  - 全量接口巡检脚本：quant/scripts/audit_dashboard_apis.py，可批量检测接口可用性。
  - 日志查看：/api/logs 获取最近日志；系统级日志可通过 systemctl journalctl 查看服务状态。

章节来源
- [dca/dashboard_server.py:367-377](file://dca/dashboard_server.py#L367-L377)
- [quant/quant/dashboard/app.py:24-42](file://quant/quant/dashboard/app.py#L24-L42)
- [quant/scripts/audit_dashboard_apis.py:1-56](file://quant/scripts/audit_dashboard_apis.py#L1-L56)

## 结论
XNLH 的 RESTful API 提供了完善的监控与控制能力：
- DCA 看板侧重定投策略的运行状态、持仓与资金曲线、报表与日志，并提供安全的引擎启停控制。
- Shadow 监控侧重只读数据可视化与系统健康评估，涵盖信号、订单、成交、因子、数据状态与系统资源。
- 认证机制灵活（Bearer Token 与 Basic Auth），便于在不同部署环境中启用安全访问。
- 建议在网关层补充限流、审计与加密传输（HTTPS），并建立统一的错误码与告警体系。

[本节为总结性内容，无需特定文件引用]

## 附录：客户端集成与调试

### 认证示例
- DCA（Bearer Token）
  - 请求头：Authorization: Bearer YOUR_DASHBOARD_API_KEY
- Shadow（Basic Auth）
  - 请求头：Authorization: Basic base64(username:password)

### 常用请求示例（JSON 结构示意）
- 健康检查（DCA）
  - GET /api/health
  - 响应：{"status":"ok","paused":false,"engine_ready":true,"tracker_ready":true,"uptime_seconds":1234,"uptime":"20m","last_check":"YYYY-MM-DD HH:MM:SS"}
- 系统概览（Shadow）
  - GET /api/overview
  - 响应：{"services":[...],"databases":[...],"equity":{...},"open_positions":3,"timestamp":"YYYY-MM-DD HH:MM UTC"}
- 因子与信号（Shadow）
  - GET /api/factors
  - 响应：[{"symbol":"BTC","factor":0.0123,"percentile":65.4,"p_high":0.02,"p_low":-0.01,"signal":"LONG"},...]

### 调试工具
- 使用 curl 或 Postman 测试接口连通性与认证。
- 使用 audit_dashboard_apis.py 进行全量接口健康巡检。
- 结合 /api/health 与 /api/system_status 快速定位系统瓶颈。

章节来源
- [quant/scripts/audit_dashboard_apis.py:1-56](file://quant/scripts/audit_dashboard_apis.py#L1-L56)
- [dca/dashboard_server.py:333-349](file://dca/dashboard_server.py#L333-L349)
- [quant/quant/dashboard/app.py:293-333](file://quant/quant/dashboard/app.py#L293-L333)