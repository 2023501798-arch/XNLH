# Web后端API

<cite>
**本文引用的文件**   
- [quant/dashboard/app.py](file://quant/dashboard/app.py)
- [dca/dashboard_server.py](file://dca/dashboard_server.py)
- [quant/quant/dashboard/app.py](file://quant/quant/dashboard/app.py)
- [quant/trading/db.py](file://quant/trading/db.py)
- [quant/trading/models.py](file://quant/trading/models.py)
- [quant/trading/health.py](file://quant/trading/health.py)
- [quant/data/ws_orderbook_collector.py](file://quant/data/ws_orderbook_collector.py)
- [quant/data/ws_trades_collector.py](file://quant/data/ws_trades_collector.py)
- [quant/data/ws_collector_v3.py](file://quant/data/ws_collector_v3.py)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能考虑](#性能考虑)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录](#附录)

## 简介
本技术文档面向XNLH监控仪表盘Web后端API，聚焦Flask应用架构、Basic Auth认证机制、SQLite数据库连接管理，以及所有REST API端点的功能说明。同时阐述实时价格获取机制、WebSocket数据推送与背景线程管理，并提供API请求响应格式、错误处理策略、性能优化建议、调用示例、调试方法与常见问题解决方案。

## 项目结构
XNLH的Web后端由两个主要Flask服务组成：
- 主监控仪表盘（Shadow Trading Monitor）：位于 quant/dashboard/app.py，提供系统健康检查、服务状态、交易与信号、持仓与资金曲线、因子分析、订单簿等API。
- DCA定投仪表盘：位于 dca/dashboard_server.py，提供概览、持仓、资金曲线、买入记录、资金费率、日志、控制接口等API。

此外，存在一个历史版本或备用实现：quant/quant/dashboard/app.py，结构与主监控类似但实现细节略有差异。

```mermaid
graph TB
subgraph "Web服务"
A["主监控仪表盘<br/>quant/dashboard/app.py"]
B["DCA仪表盘<br/>dca/dashboard_server.py"]
C["历史/备用仪表盘<br/>quant/quant/dashboard/app.py"]
end
subgraph "数据存储"
D["trading_log.db"]
E["alpha_os.db"]
F["knowledge.db"]
end
subgraph "外部数据源"
G["交易所WS/HTTP<br/>ccxt.binance"]
H["系统服务systemctl"]
end
A --> D
A --> E
A --> F
A --> G
A --> H
B --> D
B --> E
C --> D
C --> E
```

图表来源 
- [quant/dashboard/app.py:1-120](file://quant/dashboard/app.py#L1-L120)
- [dca/dashboard_server.py:1-120](file://dca/dashboard_server.py#L1-L120)
- [quant/quant/dashboard/app.py:1-120](file://quant/quant/dashboard/app.py#L1-L120)

章节来源
- [quant/dashboard/app.py:1-120](file://quant/dashboard/app.py#L1-L120)
- [dca/dashboard_server.py:1-120](file://dca/dashboard_server.py#L1-L120)
- [quant/quant/dashboard/app.py:1-120](file://quant/quant/dashboard/app.py#L1-L120)

## 核心组件
- Flask应用与路由：定义REST API端点，统一返回JSON。
- Basic Auth认证：通过环境变量配置用户名与密码，使用HTTP Basic认证拦截未授权访问。
- SQLite连接管理：封装query_db函数与上下文管理器get_connection，启用WAL模式提升并发读写能力。
- 实时价格缓存与背景线程：后台线程定时拉取交易所行情并缓存，供前端快速读取。
- 健康中心与指标计算：AlphaHealthCenter聚合数据新鲜度、信号频率、IC健康、仓位与订单执行监控等。

章节来源
- [quant/dashboard/app.py:24-59](file://quant/dashboard/app.py#L24-L59)
- [quant/trading/db.py:16-32](file://quant/trading/db.py#L16-L32)
- [quant/dashboard/app.py:223-278](file://quant/dashboard/app.py#L223-L278)
- [quant/trading/health.py:266-303](file://quant/trading/health.py#L266-L303)

## 架构总览
整体架构围绕“数据采集—存储—展示”展开：
- 数据采集层：通过ccxt拉取行情、WS收集器订阅交易所流式数据，写入alpha_os.db；交易引擎将信号、订单、成交、持仓写入trading_log.db。
- 存储层：SQLite数据库，采用WAL模式与超时设置，保证多进程并发读写的稳定性。
- 展示层：Flask服务暴露REST API，前端轮询或WebSocket获取数据；部分实时数据通过后台线程缓存减少延迟。

```mermaid
sequenceDiagram
participant FE as "前端"
participant FLK as "Flask服务"
participant DB as "SQLite数据库"
participant EX as "交易所(ccxt)"
participant SYS as "系统(systemctl)"
FE->>FLK : GET /api/health
FLK->>DB : 查询健康指标
FLK-->>FE : JSON健康报告
FE->>FLK : GET /api/system_status
FLK->>SYS : systemctl is-active
FLK-->>FE : JSON系统状态
FE->>FLK : GET /api/signals
FLK->>DB : 查询signals(去重+归一化时间)
FLK-->>FE : JSON信号列表
FE->>FLK : GET /api/equity
FLK->>DB : 查询equity按rowid排序
FLK-->>FE : JSON资金曲线
FE->>FLK : GET /api/orderbook
FLK->>DB : 查询ohlcv_1h与open_interest
FLK-->>FE : JSON订单簿快照
```

图表来源 
- [quant/dashboard/app.py:397-406](file://quant/dashboard/app.py#L397-L406)
- [quant/dashboard/app.py:508-548](file://quant/dashboard/app.py#L508-L548)
- [quant/dashboard/app.py:172-176](file://quant/dashboard/app.py#L172-L176)
- [quant/dashboard/app.py:195-199](file://quant/dashboard/app.py#L195-L199)
- [quant/dashboard/app.py:781-800](file://quant/dashboard/app.py#L781-L800)

## 详细组件分析

### 认证与安全（Basic Auth）
- 认证入口：before_request钩子检查环境变量DASHBOARD_USER与DASHBOARD_PASS，缺失时返回503提示配置凭据；否则校验Authorization头，失败返回401并附带WWW-Authenticate头。
- 安全建议：生产环境必须通过环境变量注入凭据，避免硬编码；可结合反向代理（Nginx）做二次鉴权与限流。

```mermaid
flowchart TD
Start(["请求进入"]) --> CheckEnv["检查环境变量DASHBOARD_USER/DASHBOARD_PASS"]
CheckEnv --> |缺失| Return503["返回503：凭据未配置"]
CheckEnv --> |存在| CheckAuth["解析Authorization头"]
CheckAuth --> |无效| Return401["返回401：未授权"]
CheckAuth --> |有效| Proceed["继续处理请求"]
```

图表来源 
- [quant/dashboard/app.py:24-42](file://quant/dashboard/app.py#L24-L42)

章节来源
- [quant/dashboard/app.py:24-42](file://quant/dashboard/app.py#L24-L42)

### SQLite数据库连接管理
- query_db封装：连接SQLite，设置row_factory为Row，执行SQL后关闭连接；异常捕获返回包含error字段的字典。
- get_connection上下文管理器：在trading模块中启用WAL模式与同步策略，确保并发读写与事务一致性。
- 路径解析：优先从环境变量XNLH_DATA_DIR或配置DATA_ROOT解析数据库路径。

```mermaid
classDiagram
class QueryDB {
+query_db(db_path, sql, params) list
}
class ConnectionManager {
+get_connection(db_name) contextmanager
+get_db_path(db_name) string
}
QueryDB --> ConnectionManager : "使用"
```

图表来源 
- [quant/dashboard/app.py:51-59](file://quant/dashboard/app.py#L51-L59)
- [quant/trading/db.py:6-32](file://quant/trading/db.py#L6-L32)

章节来源
- [quant/dashboard/app.py:51-59](file://quant/dashboard/app.py#L51-L59)
- [quant/trading/db.py:6-32](file://quant/trading/db.py#L6-L32)

### 实时价格获取与背景线程
- 背景线程：_bg_price_fetcher每3秒拉取BTC/HYPE/ZEC的期货行情，更新全局PRICE_CACHE；首次调用get_realtime_prices时懒启动线程。
- 降级策略：若缓存为空，回退到alpha_os.db的ohlcv_1h最新收盘价。
- 线程安全：使用全局标志位确保单例线程启动。

```mermaid
sequenceDiagram
participant API as "Flask API"
participant Cache as "PRICE_CACHE"
participant Thread as "背景线程"
participant EX as "ccxt.binance"
API->>Cache : 读取实时价格
alt 缓存命中
Cache-->>API : 返回价格数据
else 缓存为空
API->>Thread : 懒启动背景线程
Thread->>EX : fetch_tickers(symbols)
EX-->>Thread : 行情数据
Thread->>Cache : 更新缓存
Cache-->>API : 返回价格数据
end
```

图表来源 
- [quant/dashboard/app.py:223-278](file://quant/dashboard/app.py#L223-L278)

章节来源
- [quant/dashboard/app.py:223-278](file://quant/dashboard/app.py#L223-L278)

### WebSocket数据推送与采集
- 采集器：ws_orderbook_collector、ws_trades_collector、ws_collector_v3分别订阅订单簿、逐笔成交与综合数据，缓冲批量写入数据库。
- 推送机制：当前Flask服务未直接实现WebSocket服务端点，但提供/api/ws_data作为回退接口，从alpha_os.db聚合funding_rate与OI最新值。

```mermaid
flowchart TD
WS["交易所WS"] --> Collector["采集器<br/>ws_*_collector.py"]
Collector --> Buffer["缓冲队列"]
Buffer --> DB["alpha_os.db<br/>open_interest/funding_rate"]
API["/api/ws_data"] --> DB
DB --> API
```

图表来源 
- [quant/data/ws_orderbook_collector.py:160-200](file://quant/data/ws_orderbook_collector.py#L160-L200)
- [quant/data/ws_trades_collector.py:88-130](file://quant/data/ws_trades_collector.py#L88-L130)
- [quant/data/ws_collector_v3.py:150-187](file://quant/data/ws_collector_v3.py#L150-L187)
- [quant/dashboard/app.py:742-778](file://quant/dashboard/app.py#L742-L778)

章节来源
- [quant/data/ws_orderbook_collector.py:160-200](file://quant/data/ws_orderbook_collector.py#L160-L200)
- [quant/data/ws_trades_collector.py:88-130](file://quant/data/ws_trades_collector.py#L88-L130)
- [quant/data/ws_collector_v3.py:150-187](file://quant/data/ws_collector_v3.py#L150-L187)
- [quant/dashboard/app.py:742-778](file://quant/dashboard/app.py#L742-L778)

### REST API端点详解

#### 系统健康检查 /api/health
- 功能：调用AlphaHealthCenter.get_system_health，汇总数据新鲜度、Alpha健康、信号频率与分布等指标，返回整体健康分数与状态。
- 响应字段：overall_score、status、components、details。

章节来源
- [quant/dashboard/app.py:397-406](file://quant/dashboard/app.py#L397-L406)
- [quant/trading/health.py:266-303](file://quant/trading/health.py#L266-L303)

#### 服务状态监控 /api/system_status
- 功能：读取CPU、内存、磁盘占用，判断美股开盘时段，查询各systemctl服务状态与内存占用。
- 响应字段：cpu_pct、mem_pct、disk_pct、us_market、services。

章节来源
- [quant/dashboard/app.py:508-548](file://quant/dashboard/app.py#L508-L548)

#### 交易数据查询
- /api/signals：查询signals表，进行时间戳归一化与同周期去重，返回最近200条信号。
- /api/orders：查询orders表，按时间倒序返回最近100条。
- /api/trades：过滤RECON_*与pnl为空的未完成交易，返回最近100条成交。

章节来源
- [quant/dashboard/app.py:172-176](file://quant/dashboard/app.py#L172-L176)
- [quant/dashboard/app.py:178-181](file://quant/dashboard/app.py#L178-L181)
- [quant/dashboard/app.py:183-192](file://quant/dashboard/app.py#L183-L192)

#### 持仓监控
- /api/positions：返回shadow_positions表中quantity>0的持仓。
- /api/position_monitor：结合实时价格计算浮动盈亏、持有时长，返回详情与总价。

章节来源
- [quant/dashboard/app.py:206-209](file://quant/dashboard/app.py#L206-L209)
- [quant/dashboard/app.py:281-372](file://quant/dashboard/app.py#L281-L372)

#### 资金曲线 /api/equity
- 功能：按rowid升序返回最近2000条权益记录，避免ts字符串排序问题。

章节来源
- [quant/dashboard/app.py:195-199](file://quant/dashboard/app.py#L195-L199)

#### 因子分析 /api/factors
- 功能：基于build_signal计算因子值与分位数，移除未闭合K线，返回BTC/HYPE/ZEC的因子、百分位、信号方向。

章节来源
- [quant/dashboard/app.py:408-475](file://quant/dashboard/app.py#L408-L475)

#### 订单簿数据 /api/orderbook
- 功能：从ohlcv_1h与open_interest聚合最新价与OI变化率，返回每个symbol的快照。

章节来源
- [quant/dashboard/app.py:781-800](file://quant/dashboard/app.py#L781-L800)

#### DCA仪表盘API（补充）
- /api/overview：系统概览，含运行时长、投资总额、PnL、模式与暂停状态。
- /api/positions：持仓详情，含均价、市值、PnL、杠杆与下次买入金额。
- /api/equity：资金曲线历史。
- /api/buys：买入记录。
- /api/funding：资金费率信息。
- /api/report：月度/年度收益报表。
- /api/verify：仓位校验结果。
- /api/health：健康检查。
- /api/logs：最近日志。
- /api/start与/api/stop：控制引擎启停（需API Key）。

章节来源
- [dca/dashboard_server.py:113-141](file://dca/dashboard_server.py#L113-L141)
- [dca/dashboard_server.py:143-179](file://dca/dashboard_server.py#L143-L179)
- [dca/dashboard_server.py:182-197](file://dca/dashboard_server.py#L182-L197)
- [dca/dashboard_server.py:200-224](file://dca/dashboard_server.py#L200-L224)
- [dca/dashboard_server.py:227-248](file://dca/dashboard_server.py#L227-L248)
- [dca/dashboard_server.py:251-316](file://dca/dashboard_server.py#L251-L316)
- [dca/dashboard_server.py:319-330](file://dca/dashboard_server.py#L319-L330)
- [dca/dashboard_server.py:333-349](file://dca/dashboard_server.py#L333-L349)
- [dca/dashboard_server.py:352-364](file://dca/dashboard_server.py#L352-L364)
- [dca/dashboard_server.py:367-377](file://dca/dashboard_server.py#L367-L377)
- [dca/dashboard_server.py:380-397](file://dca/dashboard_server.py#L380-L397)

## 依赖关系分析
- Flask应用依赖SQLite数据库（trading_log.db、alpha_os.db、knowledge.db），通过环境变量或配置解析路径。
- 实时价格依赖ccxt库与交易所HTTP接口；WebSocket采集依赖websocket-client与交易所WS频道。
- 健康中心依赖trading.db的连接管理与pandas/numpy进行数据处理。

```mermaid
graph LR
App["Flask应用"] --> DB1["trading_log.db"]
App --> DB2["alpha_os.db"]
App --> DB3["knowledge.db"]
App --> CCXT["ccxt.binance"]
App --> Health["AlphaHealthCenter"]
Health --> DB1
Health --> DB2
WS["WS采集器"] --> DB2
```

图表来源 
- [quant/dashboard/app.py:43-45](file://quant/dashboard/app.py#L43-L45)
- [quant/trading/db.py:6-14](file://quant/trading/db.py#L6-L14)
- [quant/trading/health.py:26-28](file://quant/trading/health.py#L26-L28)

章节来源
- [quant/dashboard/app.py:43-45](file://quant/dashboard/app.py#L43-L45)
- [quant/trading/db.py:6-14](file://quant/trading/db.py#L6-L14)
- [quant/trading/health.py:26-28](file://quant/trading/health.py#L26-L28)

## 性能考虑
- 数据库并发：启用WAL模式与PRAGMA synchronous=NORMAL，减少写锁竞争。
- 查询优化：使用rowid排序替代ts字符串排序，限制LIMIT减少数据传输量。
- 缓存策略：实时价格缓存避免频繁网络请求；背景线程懒启动降低冷启动开销。
- 资源监控：system_status接口定期扫描系统资源，便于容量规划与告警。

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
- 认证失败：确认环境变量DASHBOARD_USER与DASHBOARD_PASS已正确设置；检查Authorization头是否包含正确的Basic凭证。
- 数据库连接错误：检查XNLH_DATA_DIR路径是否存在；确认数据库文件权限与WAL模式启用。
- 实时价格为空：检查ccxt网络连接与速率限制；确认alpha_os.db中存在ohlcv_1h数据。
- WebSocket无数据：检查采集器进程是否运行；确认交易所WS订阅成功且数据写入alpha_os.db。
- 健康中心异常：查看AlphaHealthCenter返回的details字段，定位具体表或符号的数据新鲜度问题。

章节来源
- [quant/dashboard/app.py:24-42](file://quant/dashboard/app.py#L24-L42)
- [quant/trading/db.py:16-32](file://quant/trading/db.py#L16-L32)
- [quant/dashboard/app.py:223-278](file://quant/dashboard/app.py#L223-L278)
- [quant/trading/health.py:266-303](file://quant/trading/health.py#L266-L303)

## 结论
XNLH监控仪表盘Web后端以Flask为核心，结合SQLite与ccxt实现稳定的数据展示与实时监控。通过Basic Auth保障访问安全，背景线程与缓存提升实时性，健康中心提供全面系统诊断。建议在生产环境中强化环境变量管理、引入反向代理与限流，并持续优化数据库查询与缓存策略。

[本节为总结，不直接分析具体文件]

## 附录

### API请求响应格式示例
- /api/health
  - 请求：GET /api/health
  - 响应：{ overall_score, status, components, details }
- /api/system_status
  - 请求：GET /api/system_status
  - 响应：{ cpu_pct, mem_pct, disk_pct, us_market, services }
- /api/signals
  - 请求：GET /api/signals
  - 响应：[ { symbol, direction, score, confidence, reason, alpha_name, display_ts, display_date, utc_ts }, ... ]
- /api/equity
  - 请求：GET /api/equity
  - 响应：[ { ts, equity }, ... ]
- /api/orderbook
  - 请求：GET /api/orderbook
  - 响应：{ latest: [ { symbol, last_price, imbalance, spread, timestamp }, ... ] }

章节来源
- [quant/dashboard/app.py:397-406](file://quant/dashboard/app.py#L397-L406)
- [quant/dashboard/app.py:508-548](file://quant/dashboard/app.py#L508-L548)
- [quant/dashboard/app.py:172-176](file://quant/dashboard/app.py#L172-L176)
- [quant/dashboard/app.py:195-199](file://quant/dashboard/app.py#L195-L199)
- [quant/dashboard/app.py:781-800](file://quant/dashboard/app.py#L781-L800)

### 调试方法
- 本地启动Flask服务，使用curl或浏览器测试API。
- 检查服务器日志与数据库文件大小与行数。
- 使用健康中心接口定位数据新鲜度与Alpha健康状态。

[本节为通用指导，不直接分析具体文件]

### 常见问题解决方案
- 401未授权：检查Basic认证头与环境变量。
- 503凭据未配置：设置DASHBOARD_USER与DASHBOARD_PASS。
- 数据为空：确认数据采集进程运行且数据库有数据。
- 实时价格延迟：检查ccxt网络与缓存刷新间隔。

章节来源
- [quant/dashboard/app.py:24-42](file://quant/dashboard/app.py#L24-L42)
- [quant/dashboard/app.py:223-278](file://quant/dashboard/app.py#L223-L278)