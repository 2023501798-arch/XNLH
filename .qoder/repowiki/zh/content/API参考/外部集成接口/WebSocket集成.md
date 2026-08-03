# WebSocket集成

<cite>
**本文引用的文件**   
- [ws_collector_v3.py](file://quant/data/ws_collector_v3.py)
- [ws_orderbook_collector.py](file://quant/data/ws_orderbook_collector.py)
- [ws_trades_collector.py](file://quant/data/ws_trades_collector.py)
- [sync_orderbook.py](file://quant/data/sync_orderbook.py)
- [add_ws_page.py](file://quant/dashboard/add_ws_page.py)
- [test_websocket.py](file://quant/research/test_websocket.py)
- [heartbeat.py](file://dca/heartbeat.py)
- [xnlh-data.service](file://quant/xnlh-data.service)
- [xnlh-real.service](file://quant/xnlh-real.service)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与内存管理](#性能与内存管理)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：集成示例与部署](#附录集成示例与部署)

## 简介
本文件面向XNLH量化交易系统的WebSocket集成，覆盖连接生命周期（建立、自动重连、心跳检测、断线恢复）、实时数据订阅（K线/订单簿/成交等通道）、数据采集器实现原理（并发、缓存、持久化、性能优化），以及生产环境部署与监控告警配置。文档以仓库中现有实现为依据，提供可操作的集成方法与最佳实践。

## 项目结构
与WebSocket相关的数据采集与展示主要位于以下模块：
- 数据采集器：OKX WebSocket 实时数据入库（成交、盘口快照、OI/Funding/Liquidation）
- 数据同步：服务器SQLite到本地DuckDB的增量同步
- 仪表盘API：从SQLite读取最新数据供前端展示
- 测试与心跳：连通性测试与健康检查

```mermaid
graph TB
subgraph "数据采集"
A["ws_trades_collector.py<br/>逐笔成交采集"]
B["ws_orderbook_collector.py<br/>盘口快照采集"]
C["ws_collector_v3.py<br/>OI/Funding/Liq采集"]
end
subgraph "存储层"
D["trades.db (SQLite)"]
E["orderbook.db (SQLite)"]
F["ws_realtime.db (SQLite)"]
G["market_data_server.duckdb (DuckDB)"]
end
subgraph "服务与展示"
H["sync_orderbook.py<br/>SQLite→DuckDB同步"]
I["dashboard/app.py + add_ws_page.py<br/>REST API: /api/ws_data"]
end
A --> D
B --> E
C --> F
E --> H --> G
F --> I
D --> I
```

图表来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

章节来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

## 核心组件
- 成交采集器（ws_trades_collector.py）
  - 功能：订阅OKX trades频道，批量写入SQLite，支持超时重连与错误恢复
  - 关键特性：缓冲写入、按条数阈值flush、统计日志、异常捕获后重连
- 盘口采集器（ws_orderbook_collector.py）
  - 功能：订阅books5与tickers，维护内存盘口状态，定时截取快照并落库
  - 关键特性：线程安全状态、快照聚合（价差、20档墙量、不平衡度）、后台线程运行
- OI/Funding/Liq采集器（ws_collector_v3.py）
  - 功能：订阅open-interest、funding-rate、liquidation-orders，批量入库
  - 关键特性：轻量版设计、按时间或计数刷新、统一重连逻辑
- 数据同步（sync_orderbook.py）
  - 功能：远程SQLite拉取到本地DuckDB，去重插入，锁机制避免并发冲突
- 仪表盘API（add_ws_page.py）
  - 功能：暴露/api/ws_data，汇总trades/tickers/OI等表统计与最新记录

章节来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

## 架构总览
整体数据流：交易所WS → 采集器（Python）→ SQLite → 可选同步至DuckDB → Dashboard REST API → 前端展示

```mermaid
sequenceDiagram
participant EX as "OKX WS"
participant TC as "TradeCollector"
participant OC as "OrderbookCollector"
participant VC as "WSCollector v3"
participant DB as "SQLite"
participant SYNC as "sync_orderbook.py"
participant APP as "Dashboard API"
EX-->>TC : trades消息
TC->>DB : 批量INSERT trades
EX-->>OC : books5/tickers消息
OC->>DB : 定时快照INSERT snapshots
EX-->>VC : open-interest/funding/liquidation
VC->>DB : 批量INSERT oi/fr/liq
DB-->>SYNC : 读取orderbook.db
SYNC->>DB : 写入DuckDB(去重)
APP->>DB : 查询trades/tickers/oi
APP-->>前端 : JSON响应
```

图表来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

## 详细组件分析

### 成交采集器（ws_trades_collector.py）
- 连接与订阅
  - 使用create_connection直连OKX WS，订阅trades频道
  - 失败时捕获异常并重连，带退避等待
- 数据处理
  - 解析trade字段，转换毫秒时间戳为可读格式
  - 缓冲写入，达到阈值或周期触发flush
- 错误处理
  - 区分超时与通用异常，分别处理并记录日志
- 性能要点
  - 批量executemany减少IO
  - 索引优化查询（ts、symbol+ts）

```mermaid
flowchart TD
Start(["启动"]) --> Connect["建立WS连接"]
Connect --> Subscribe["发送订阅trades"]
Subscribe --> Loop{"循环接收消息"}
Loop --> |收到数据| Parse["解析JSON并提取字段"]
Parse --> Buffer["追加到缓冲区"]
Buffer --> CheckFlush{"达到阈值或定时?"}
CheckFlush --> |是| Flush["批量写入SQLite并提交"]
CheckFlush --> |否| Loop
Loop --> |超时/异常| Reconnect["关闭连接并延迟重连"]
Reconnect --> Subscribe
Flush --> Loop
```

图表来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)

章节来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)

### 盘口采集器（ws_orderbook_collector.py）
- 连接与订阅
  - 使用WebSocketApp封装on_open/on_message/on_error/on_close回调
  - 订阅books5与tickers，维护内存中的bids/asks与最新价
- 快照生成
  - 计算bid/ask、spread、20档墙量、不平衡度
  - 定时任务每4秒截取所有标的快照并落库
- 并发与线程
  - WS运行在独立线程；状态更新使用锁保护
- 错误处理
  - on_error记录错误；run_forever异常后自动重连

```mermaid
classDiagram
class OrderbookState {
+dict books
+dict last_prices
+update(inst_id, bids, asks) void
+update_price(inst_id, last_price) void
+snapshot(symbol) dict
+snapshot_all() list
}
class WebSocketCollector {
-ws
-_running bool
+start() bool
-_run() void
-_on_open(ws) void
-_on_message(ws, msg) void
-_on_error(ws, error) void
-_on_close(ws, code, msg) void
+stop() void
}
class SnapshotSaver {
-state OrderbookState
-db_path string
-interval int
-_running bool
+start() void
-_loop() void
-_save_snapshot() void
+stop() void
}
WebSocketCollector --> OrderbookState : "更新状态"
SnapshotSaver --> OrderbookState : "读取快照"
```

图表来源
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)

章节来源
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)

### OI/Funding/Liquidation采集器（ws_collector_v3.py）
- 连接与订阅
  - 创建WS连接，订阅open-interest、funding-rate、liquidation-orders
- 数据处理
  - 解析data数组，按channel分类写入对应表
  - 批量flush，降低频繁IO开销
- 错误处理
  - 超时与异常均触发重连，确保长期稳定运行

```mermaid
sequenceDiagram
participant VC as "WSCollector v3"
participant OKX as "OKX WS"
participant DB as "SQLite"
VC->>OKX : connect()
VC->>OKX : subscribe(open-interest,funding-rate,liquidation-orders)
OKX-->>VC : data messages
VC->>VC : parse & buffer
VC->>DB : executemany batch insert
VC-->>VC : flush & stats log
```

图表来源
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)

章节来源
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)

### 数据同步（sync_orderbook.py）
- 流程
  - 通过scp下载服务器SQLite
  - 读取snapshots并按timestamp+symbol去重
  - 写入本地DuckDB，避免重复
- 并发控制
  - 基于文件锁防止多进程同时写DuckDB
- 输出
  - 打印统计信息，便于运维确认

```mermaid
flowchart TD
S(["开始"]) --> Lock["获取文件锁"]
Lock --> |成功| Download["SCP下载远程SQLite"]
Lock --> |失败| Exit["退出"]
Download --> Read["读取snapshots表"]
Read --> Dedup["按时间戳去重"]
Dedup --> Write["批量写入DuckDB"]
Write --> Summary["输出统计"]
Summary --> Unlock["释放锁"]
Unlock --> End(["结束"])
```

图表来源
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)

章节来源
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)

### 仪表盘API（add_ws_page.py）
- 接口
  - GET /api/ws_data：返回trades/tickers/open_interest等表的统计与最新记录
- 用途
  - 前端轮询展示实时数据面板
- 注意
  - 直接读SQLite，适合低并发展示场景

章节来源
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

### 连通性测试（test_websocket.py）
- 功能
  - 使用WebSocketApp连接OKX，订阅trades，设置ping_interval/ping_timeout进行心跳检测
- 用途
  - 验证网络连通性与WS协议正确性

章节来源
- [test_websocket.py:1-59](file://quant/research/test_websocket.py#L1-L59)

## 依赖关系分析
- 外部依赖
  - websocket库（requests-websocket）用于WS通信
  - sqlite3标准库用于本地持久化
  - duckdb用于高性能本地分析
  - requests用于健康检查与Telegram通知
- 内部依赖
  - 采集器之间无直接耦合，共享存储层（不同SQLite文件）
  - sync_orderbook依赖orderbook.db与本地DuckDB
  - dashboard API依赖ws_realtime.db与trades.db

```mermaid
graph LR
WS["OKX WS"] --> T["ws_trades_collector.py"]
WS --> O["ws_orderbook_collector.py"]
WS --> V["ws_collector_v3.py"]
T --> DBT["trades.db"]
O --> DBO["orderbook.db"]
V --> DBV["ws_realtime.db"]
DBO --> S["sync_orderbook.py"]
S --> DUCK["DuckDB"]
DBT --> API["dashboard API"]
DBV --> API
```

图表来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

章节来源
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
- [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)
- [add_ws_page.py:1-97](file://quant/dashboard/add_ws_page.py#L1-L97)

## 性能与内存管理
- 批量写入
  - 使用executemany减少事务开销，提高吞吐
  - 按条数阈值或定时触发flush，平衡延迟与IO压力
- 内存占用
  - 盘口状态使用字典缓存，限制深度（如20档）
  - 快照间隔（4s）降低写入频率
- 索引优化
  - trades表对ts与symbol+ts建索引，加速查询
- 并发模型
  - WS运行在独立线程，状态更新加锁保证一致性
- 建议
  - 根据行情峰值调整buffer大小与flush间隔
  - 定期清理历史数据或归档，避免SQLite膨胀
  - 在高负载下考虑将快照写入改为异步队列

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
- 连接问题
  - 检查网络连通性与证书设置（CERT_NONE）
  - 使用test_websocket.py进行最小化连通性测试
- 重连策略
  - 采集器内置超时与异常捕获，自动重连
  - 观察日志中的“Timeout, reconnecting...”与错误堆栈
- 数据缺失
  - 检查SQLite表结构与索引是否初始化
  - 核对订阅参数（channel、instId）是否正确
- 性能瓶颈
  - 监控CPU与磁盘IO，评估flush频率与批大小
  - 使用DuckDB进行离线分析，减轻在线压力
- 健康监控
  - heartbeat.py定时调用健康接口，连续失败触发告警

章节来源
- [test_websocket.py:1-59](file://quant/research/test_websocket.py#L1-L59)
- [heartbeat.py:1-99](file://dca/heartbeat.py#L1-L99)
- [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
- [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
- [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)

## 结论
XNLH的WebSocket集成围绕OKX交易所的实时数据构建，采用轻量、稳健的采集器设计，结合SQLite与DuckDB形成“在线采集+离线分析”的架构。通过缓冲写入、定时快照、自动重连与心跳检测，系统在稳定性与性能上取得良好平衡。配合仪表盘API与健康监控，可满足生产环境的实时监控与运维需求。

[本节为总结，不直接分析具体文件]

## 附录：集成示例与部署

### 连接建立与订阅
- 使用WebSocketApp或create_connection连接OKX WS
- 订阅所需频道（trades、books5、tickers、open-interest、funding-rate、liquidation-orders）
- 参考：
  - [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
  - [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
  - [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)
  - [test_websocket.py:1-59](file://quant/research/test_websocket.py#L1-L59)

### 实时消息处理与持久化
- 解析data数组，按channel分类写入对应表
- 批量写入与定时flush，确保低延迟与高吞吐
- 参考：
  - [ws_trades_collector.py:1-158](file://quant/data/ws_trades_collector.py#L1-L158)
  - [ws_orderbook_collector.py:1-287](file://quant/data/ws_orderbook_collector.py#L1-L287)
  - [ws_collector_v3.py:1-212](file://quant/data/ws_collector_v3.py#L1-L212)

### 数据同步与分析
- 将服务器SQLite快照同步至本地DuckDB，去重插入
- 参考：
  - [sync_orderbook.py:1-144](file://quant/data/sync_orderbook.py#L1-L144)

### 监控与告警
- 使用heartbeat.py定时检查健康接口，连续失败触发Telegram告警
- 参考：
  - [heartbeat.py:1-99](file://dca/heartbeat.py#L1-L99)

### 生产环境部署
- 使用systemd管理服务，设置重启策略与资源限制
- 参考：
  - [xnlh-data.service:1-19](file://quant/xnlh-data.service#L1-L19)
  - [xnlh-real.service:1-19](file://quant/xnlh-real.service#L1-L19)

### 连接池与错误处理策略
- 当前实现为单连接模式，具备自动重连与退避
- 如需连接池，可在上层封装多实例管理，按标的或频道分配连接
- 错误处理建议：
  - 区分网络异常与业务异常
  - 记录上下文（订阅参数、时间戳、重试次数）
  - 设置最大重试次数与指数退避

[本节为操作指南，引用上述文件路径作为依据]