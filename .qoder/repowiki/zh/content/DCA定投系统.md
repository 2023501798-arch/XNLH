# DCA定投系统

<cite>
**本文引用的文件**   
- [dca/README.md](file://dca/README.md)
- [dca/config.py](file://dca/config.py)
- [dca/dca_engine.py](file://dca/dca_engine.py)
- [dca/run.py](file://dca/run.py)
- [dca/dashboard_server.py](file://dca/dashboard_server.py)
- [dca/equity_tracker.py](file://dca/equity_tracker.py)
- [dca/notifier.py](file://dca/notifier.py)
- [dca/heartbeat.py](file://dca/heartbeat.py)
- [dca/drawdown_monitor.py](file://dca/drawdown_monitor.py)
- [dca/backtest_compare.py](file://dca/backtest_compare.py)
- [dca/dashboard/index.html](file://dca/dashboard/index.html)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与稳定性](#性能与稳定性)
8. [安装与部署指南](#安装与部署指南)
9. [运行与维护](#运行与维护)
10. [故障排除](#故障排除)
11. [策略优化与风控建议](#策略优化与风控建议)
12. [与主交易系统集成](#与主交易系统集成)
13. [结论](#结论)

## 简介
本系统为XNLH DCA定投系统，面向OKX永续合约的SPY自动定投。系统以“美股交易时段内定时买入、跌时加仓、熔断保护、仓位校验、资金费率跟踪”为核心能力，提供独立Dashboard服务器进行实时监控与数据可视化，并通过Telegram通知实现关键事件提醒。系统支持单次检查、持续循环运行、状态查看与回测对比等功能。

## 项目结构
DCA模块位于dca目录下，包含配置、引擎、启动脚本、通知、权益追踪、心跳检测、回撤监控、回测工具以及独立的Flask Dashboard服务。

```mermaid
graph TB
subgraph "DCA模块"
CFG["config.py"]
ENG["dca_engine.py"]
RUN["run.py"]
NOTI["notifier.py"]
EQ["equity_tracker.py"]
HB["heartbeat.py"]
DD["drawdown_monitor.py"]
BT["backtest_compare.py"]
API["dashboard_server.py"]
UI["dashboard/index.html"]
end
RUN --> CFG
RUN --> ENG
RUN --> NOTI
RUN --> EQ
RUN --> API
API --> UI
API --> ENG
API --> EQ
HB --> API
DD --> NOTI
BT --> CFG
```

图表来源
- [dca/config.py:1-51](file://dca/config.py#L1-L51)
- [dca/dca_engine.py:1-640](file://dca/dca_engine.py#L1-L640)
- [dca/run.py:1-344](file://dca/run.py#L1-L344)
- [dca/dashboard_server.py:1-404](file://dca/dashboard_server.py#L1-L404)
- [dca/equity_tracker.py:1-108](file://dca/equity_tracker.py#L1-L108)
- [dca/notifier.py:1-188](file://dca/notifier.py#L1-L188)
- [dca/heartbeat.py:1-99](file://dca/heartbeat.py#L1-L99)
- [dca/drawdown_monitor.py:1-261](file://dca/drawdown_monitor.py#L1-L261)
- [dca/backtest_compare.py:1-328](file://dca/backtest_compare.py#L1-L328)
- [dca/dashboard/index.html:1-200](file://dca/dashboard/index.html#L1-L200)

章节来源
- [dca/README.md:1-158](file://dca/README.md#L1-L158)

## 核心组件
- 配置中心：集中管理标的、金额、频率、路径、端口等参数。
- OKX客户端：封装行情、余额、持仓、下单、撤单、资金费率等API调用。
- DCA引擎：执行定投策略（美股时段、冷却、熔断、限价Maker）、状态持久化、汇总统计、每日校验与资金费更新。
- 启动器：命令行入口，支持单次、循环、状态、回测；内置日志、信号处理、Dashboard线程。
- 通知器：Telegram消息发送、去重、限流、告警级别。
- 权益追踪器：后台线程每15分钟记录总市值与资产明细，持久化到JSON。
- Dashboard服务器：Flask Web服务，提供概览、持仓、资金曲线、买入记录、资金费率、报表、健康检查、日志与控制接口。
- 心跳检测：cron定时轮询健康接口，连续失败触发Telegram告警。
- 回撤监控：按阈值监控SPY回撤并推送告警，支持日报。
- 回测对比：基于本地或OKX历史数据的策略对比与收益统计。

章节来源
- [dca/config.py:1-51](file://dca/config.py#L1-L51)
- [dca/dca_engine.py:1-640](file://dca/dca_engine.py#L1-L640)
- [dca/run.py:1-344](file://dca/run.py#L1-L344)
- [dca/notifier.py:1-188](file://dca/notifier.py#L1-L188)
- [dca/equity_tracker.py:1-108](file://dca/equity_tracker.py#L1-L108)
- [dca/dashboard_server.py:1-404](file://dca/dashboard_server.py#L1-L404)
- [dca/heartbeat.py:1-99](file://dca/heartbeat.py#L1-L99)
- [dca/drawdown_monitor.py:1-261](file://dca/drawdown_monitor.py#L1-L261)
- [dca/backtest_compare.py:1-328](file://dca/backtest_compare.py#L1-L328)

## 架构总览
系统由“引擎+调度+存储+展示+通知”构成。run.py作为主进程，负责初始化组件、设置日志、启动Dashboard子线程、进入主循环；dca_engine.py承载策略逻辑与状态管理；equity_tracker.py在后台记录净值；dashboard_server.py暴露REST API供前端index.html消费；notifier.py统一对外通知；heartbeat.py与drawdown_monitor.py作为辅助监控。

```mermaid
sequenceDiagram
participant Cron as "系统调度(cron/systemd)"
participant Run as "run.py"
participant Engine as "DCAEngine"
participant OKX as "OKXClient"
participant Tracker as "EquityTracker"
participant Dash as "Dashboard Server"
participant UI as "index.html"
participant TG as "Telegram"
Cron->>Run : 启动(--loop)
Run->>Run : setup_logging()
Run->>Engine : create_client() + DCAEngine(client)
Run->>Tracker : EquityTracker(engine).start()
Run->>Dash : run_dashboard(host, port) (daemon)
loop 每SCAN_INTERVAL秒
Run->>Engine : run_cycle()
Engine->>OKX : get_balance()/get_price()/place_limit_maker()
OKX-->>Engine : 订单结果/价格/余额
Engine-->>Run : 结果列表
Run->>TG : notify_buy / notify_error
Tracker->>Engine : get_summary()
Tracker-->>Tracker : 写入equity_log.json
UI->>Dash : GET /api/* (轮询)
Dash-->>UI : JSON数据
end
```

图表来源
- [dca/run.py:105-174](file://dca/run.py#L105-L174)
- [dca/dca_engine.py:540-578](file://dca/dca_engine.py#L540-L578)
- [dca/equity_tracker.py:79-108](file://dca/equity_tracker.py#L79-L108)
- [dca/dashboard_server.py:113-141](file://dca/dashboard_server.py#L113-L141)
- [dca/notifier.py:120-136](file://dca/notifier.py#L120-L136)

## 详细组件分析

### DCA引擎与OKX客户端
- OKXClient封装签名、请求、行情、余额、持仓、资金费率、下单与撤单等能力，使用线程锁保证并发安全。
- DCAEngine维护state文件（原子写入），实现：
  - 美股时段判断（自动夏令时/冬令时）
  - 滚动16小时冷却避免重复买入
  - 跌幅超5%熔断暂停
  - 限价post_only下单，失败重试并下移价格
  - 等待成交与部分成交处理，未成交撤单
  - 累计成本、数量、次数、资金费、年化收益、持仓天数等统计
  - 每日仓位校验与资金费账单更新

```mermaid
classDiagram
class OKXClient {
+get_ticker(inst_id) dict
+get_price(inst_id) float
+get_balance(currency) float
+get_position(inst_id) dict
+get_funding_rate(inst_id) dict
+get_funding_history(inst_id, limit) list
+get_funding_bills(inst_id, limit) list
+set_leverage(inst_id, lever, mgn_mode)
+place_market_order(inst_id, side, size) dict
+place_market_order_usdt(inst_id, side, usdt_amount) dict
+place_limit_maker(inst_id, side, usdt_amount, price, tick_sz, lot_sz, target_size) (dict, float, float)
+get_order(inst_id, order_id) dict
+cancel_order(inst_id, order_id) dict
}
class DCAEngine {
+check_and_buy(asset) dict|None
+run_cycle() list
+get_summary() dict
+verify_position() dict
+update_funding_fees() void
+daily_verify() dict
-_load_state() dict
-_save_state() void
-_execute_buy(asset, price, notional_usdt, cost_rmb, reason, target_size) dict
-_in_us_market_hours() bool
}
OKXClient <.. DCAEngine : "调用"
```

图表来源
- [dca/dca_engine.py:38-224](file://dca/dca_engine.py#L38-L224)
- [dca/dca_engine.py:226-640](file://dca/dca_engine.py#L226-L640)

章节来源
- [dca/dca_engine.py:1-640](file://dca/dca_engine.py#L1-L640)

### 启动器与定时任务
- run.py解析参数，创建日志、OKXClient、DCAEngine、Notifier、EquityTracker。
- --loop模式：启动Dashboard线程，主循环每SCAN_INTERVAL秒执行一次run_cycle，并在每天9点发送资金费更新、仓位校验与每日摘要。
- 支持--status查看持仓摘要，--backtest进行简单回测。

```mermaid
flowchart TD
Start(["启动run.py"]) --> ParseArgs["解析参数"]
ParseArgs --> SetupLog["setup_logging()"]
SetupLog --> CreateClient["create_client()"]
CreateClient --> CreateEngine["DCAEngine(client)"]
CreateEngine --> CreateNotifier["get_notifier()"]
CreateNotifier --> CreateTracker["EquityTracker(engine)"]
CreateTracker --> Mode{"--loop ?"}
Mode --> |是| StartDash["启动Dashboard线程"]
StartDash --> Loop["主循环: SCAN_INTERVAL"]
Loop --> RunCycle["engine.run_cycle()"]
RunCycle --> Notify["通知器发送消息"]
Loop --> DailyCheck{"每天9点?"}
DailyCheck --> |是| UpdateFees["update_funding_fees()"]
UpdateFees --> Verify["daily_verify()"]
Verify --> Report["notify_daily_summary()"]
Mode --> |否| Single["cmd_run()单次执行"]
Single --> End(["结束"])
Report --> End
```

图表来源
- [dca/run.py:314-344](file://dca/run.py#L314-L344)
- [dca/run.py:105-174](file://dca/run.py#L105-L174)
- [dca/run.py:81-101](file://dca/run.py#L81-L101)

章节来源
- [dca/run.py:1-344](file://dca/run.py#L1-L344)

### 权益追踪器
- 后台线程每EQUITY_LOG_INTERVAL（默认15分钟）记录一次总市值与各资产价格、数量、市值、盈亏。
- 数据持久化为JSON，限制最大点数，支持立即记录与获取历史数据。

```mermaid
classDiagram
class EquityTracker {
+start() void
+stop() void
+record_now() void
+get_data(limit) list
-_record() void
-_load() list
-_save() void
-_run() void
}
```

图表来源
- [dca/equity_tracker.py:19-108](file://dca/equity_tracker.py#L19-L108)

章节来源
- [dca/equity_tracker.py:1-108](file://dca/equity_tracker.py#L1-L108)

### 通知器（Telegram）
- 支持INFO/WARNING/CRITICAL/PROFIT/LOSS等级别，带Emoji前缀。
- 内置去重缓存与限流，避免频繁刷屏。
- 提供买入成功/失败、每日摘要、系统启停、错误告警等方法。

章节来源
- [dca/notifier.py:1-188](file://dca/notifier.py#L1-L188)

### Dashboard服务器与前端
- Flask服务提供多个API端点：概览、持仓、资金曲线、买入记录、资金费率、报表、健康检查、日志、控制接口（start/stop）。
- 前端index.html通过Chart.js绘制权益曲线，表格展示买入记录，侧边栏显示系统状态与操作按钮。
- 控制接口支持Bearer token认证（可选）。

```mermaid
graph TB
UI["index.html"] --> API["dashboard_server.py"]
API --> ENG["DCAEngine"]
API --> EQ["EquityTracker"]
API --> STATE["state/*.json"]
API --> LOGS["logs/dca.log"]
```

图表来源
- [dca/dashboard_server.py:113-350](file://dca/dashboard_server.py#L113-L350)
- [dca/dashboard/index.html:1-200](file://dca/dashboard/index.html#L1-L200)

章节来源
- [dca/dashboard_server.py:1-404](file://dca/dashboard_server.py#L1-L404)
- [dca/dashboard/index.html:1-200](file://dca/dashboard/index.html#L1-L200)

### 心跳检测与回撤监控
- heartbeat.py每5分钟轮询/api/health，连续失败3次且超过15分钟未告警则发送Telegram告警。
- drawdown_monitor.py按阈值监控SPY回撤，支持单次或循环模式，每日9点发送总结报告。

章节来源
- [dca/heartbeat.py:1-99](file://dca/heartbeat.py#L1-L99)
- [dca/drawdown_monitor.py:1-261](file://dca/drawdown_monitor.py#L1-L261)

### 回测对比
- backtest_compare.py支持多种策略对比（每天定投、跌买不同阈值、组合策略），输出收益率、最大回撤、买入明细等。
- 可读取本地duckdb或OKX历史K线进行回测。

章节来源
- [dca/backtest_compare.py:1-328](file://dca/backtest_compare.py#L1-L328)

## 依赖关系分析
- run.py依赖config、dca_engine、notifier、equity_tracker、dashboard_server。
- dca_engine依赖config与OKX REST API。
- dashboard_server依赖engine与tracker，提供静态页面与API。
- equity_tracker依赖engine与配置文件。
- notifier独立，依赖环境变量。
- heartbeat与drawdown_monitor分别依赖dashboard与健康接口、OKX行情。

```mermaid
graph LR
RUN["run.py"] --> CFG["config.py"]
RUN --> ENG["dca_engine.py"]
RUN --> NOTI["notifier.py"]
RUN --> EQ["equity_tracker.py"]
RUN --> API["dashboard_server.py"]
API --> UI["dashboard/index.html"]
API --> ENG
API --> EQ
HB["heartbeat.py"] --> API
DD["drawdown_monitor.py"] --> NOTI
BT["backtest_compare.py"] --> CFG
```

图表来源
- [dca/run.py:31-39](file://dca/run.py#L31-L39)
- [dca/dashboard_server.py:24-32](file://dca/dashboard_server.py#L24-L32)
- [dca/equity_tracker.py:14](file://dca/equity_tracker.py#L14)
- [dca/heartbeat.py:26](file://dca/heartbeat.py#L26)
- [dca/drawdown_monitor.py:18](file://dca/drawdown_monitor.py#L18)
- [dca/backtest_compare.py:17](file://dca/backtest_compare.py#L17)

章节来源
- [dca/run.py:1-344](file://dca/run.py#L1-L344)
- [dca/dashboard_server.py:1-404](file://dca/dashboard_server.py#L1-L404)
- [dca/equity_tracker.py:1-108](file://dca/equity_tracker.py#L1-L108)
- [dca/heartbeat.py:1-99](file://dca/heartbeat.py#L1-L99)
- [dca/drawdown_monitor.py:1-261](file://dca/drawdown_monitor.py#L1-L261)
- [dca/backtest_compare.py:1-328](file://dca/backtest_compare.py#L1-L328)

## 性能与稳定性
- 状态文件采用原子写入（tmp替换），降低损坏风险。
- OKXClient使用requests.Session与线程锁，减少连接开销与并发冲突。
- Dashboard对summary进行30秒缓存，降低API压力。
- 日志高效读取（deque限制行数），避免大文件IO阻塞。
- 通知器具备去重与限流，防止消息风暴。
- 权益追踪器限制最大点数，控制磁盘增长。

[本节为通用指导，不直接分析具体文件]

## 安装与部署指南
- 环境准备
  - Python环境（建议使用虚拟环境）
  - 依赖包：requests、flask、python-dotenv
- 配置环境变量（.env）
  - OKX_API_KEY、OKX_API_SECRET、OKX_PASSPHRASE
  - HTTP_PROXY（可选）
  - TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID
  - DASHBOARD_API_KEY（可选，用于控制接口认证）
  - LOG_LEVEL（日志级别）
- 运行方式
  - python run.py：单次检查
  - python run.py --loop：持续运行（systemd模式）
  - python run.py --status：查看持仓
  - python run.py --backtest：回测近300天
- systemd服务示例
  - 参考README中的service配置，设置WorkingDirectory、ExecStart、Restart、日志输出等。
- Dashboard访问
  - 地址：http://服务器IP:5001
  - 功能：总览、持仓、买入记录、资金费率、报表、仓位校验、日志
  - 轮询间隔：30秒
  - 控制接口支持Bearer token认证

章节来源
- [dca/README.md:44-102](file://dca/README.md#L44-L102)
- [dca/config.py:34-51](file://dca/config.py#L34-L51)
- [dca/run.py:314-344](file://dca/run.py#L314-L344)

## 运行与维护
- 日常运维
  - 观察Dashboard健康状态与日志
  - 关注Telegram通知（余额不足、买入失败、系统异常）
  - 定期检查state文件完整性
- 暂停/恢复
  - 通过Dashboard控制接口或创建/删除state/paused标志文件
- 日志管理
  - logs/dca.log为主日志，支持按级别过滤
- 数据备份
  - state/*.json与equity_log.json定期备份

章节来源
- [dca/dashboard_server.py:367-398](file://dca/dashboard_server.py#L367-L398)
- [dca/run.py:136-168](file://dca/run.py#L136-L168)
- [dca/README.md:103-124](file://dca/README.md#L103-L124)

## 故障排除
- 常见错误
  - OKX API鉴权失败：检查.env中密钥与代理设置
  - 限价单被拒（post only）：引擎会自动下移价格重试
  - 余额不足：系统会标记并每日限通知一次
  - 订单未成交：自动撤单并记录原因
- 诊断步骤
  - 查看logs/dca.log最近日志
  - 使用--status查看持仓摘要
  - 通过/api/health检查服务状态
  - 核对state文件是否损坏（已支持损坏恢复）
- 通知排查
  - 确认TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID正确
  - 检查网络代理与限速机制

章节来源
- [dca/dca_engine.py:363-430](file://dca/dca_engine.py#L363-L430)
- [dca/run.py:81-101](file://dca/run.py#L81-L101)
- [dca/dashboard_server.py:333-350](file://dca/dashboard_server.py#L333-L350)
- [dca/notifier.py:74-100](file://dca/notifier.py#L74-L100)

## 策略优化与风控建议
- 定投金额与频率
  - 根据USDT余额与杠杆调整DAILY_QTY/DIP_QTY
  - 合理设置SCAN_INTERVAL与冷却时间
- 止损止盈规则
  - 当前系统以熔断（跌幅超5%暂停）为主，可结合外部监控（如drawdown_monitor）设定更细粒度风控
- 风险控制
  - 保持充足USDT余额，避免流动性风险
  - 定期校验仓位一致性，发现差异及时干预
- 性能调优
  - 调整Dashboard缓存与轮询间隔
  - 限制权益记录点数，避免磁盘膨胀
  - 使用代理与重试机制提升稳定性

[本节为通用指导，不直接分析具体文件]

## 与主交易系统集成
- 数据同步机制
  - DCA系统通过OKXClient直接与交易所交互，状态文件独立于主交易系统
  - 可通过API导出state与equity_log供主系统消费
- 集成建议
  - 在主系统中订阅DCA的买入记录与持仓摘要，实现统一视图
  - 使用心跳检测确保DCA服务可用性
  - 通过Telegram通知桥接两系统的告警通道

[本节为概念性说明，不直接分析具体文件]

## 结论
XNLH DCA定投系统以简洁可靠的架构实现了SPY永续合约的自动化定投，涵盖策略执行、状态管理、通知告警、数据可视化与监控。通过合理的配置与运维实践，可实现稳定高效的长期投资流程。建议结合回撤监控与风控策略进一步优化资金使用效率与风险控制。

[本节为总结性内容，不直接分析具体文件]