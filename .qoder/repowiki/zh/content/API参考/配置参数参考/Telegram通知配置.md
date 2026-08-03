# Telegram通知配置

<cite>
**本文引用的文件**   
- [dca/notifier.py](file://dca/notifier.py)
- [quant/trading/alert.py](file://quant/trading/alert.py)
- [quant/config/settings.py](file://quant/config/settings.py)
- [dca/heartbeat.py](file://dca/heartbeat.py)
- [dca/drawdown_monitor.py](file://dca/drawdown_monitor.py)
- [dca/run.py](file://dca/run.py)
- [dca/README.md](file://dca/README.md)
- [quant/docs/PHASE2_CONFIG_REPORT.md](file://quant/docs/PHASE2_CONFIG_REPORT.md)
</cite>

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与限流](#性能与限流)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：环境变量与模板说明](#附录环境变量与模板说明)

## 简介
本文件为XNLH量化交易系统的Telegram通知功能提供完整配置与使用文档。重点覆盖以下方面：
- TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID环境变量的获取、安全存储与权限配置
- 通知消息格式、触发条件与频率限制
- Bot创建与Chat ID获取的完整步骤，以及最佳实践
- 通知内容自定义方法、消息模板配置与错误处理机制
- Telegram API限流处理与重试机制的配置建议

## 项目结构
XNLH系统中与Telegram通知相关的代码分布在DCA子系统与量化交易子系统两处：
- DCA子系统：notifier.py（统一通知器）、drawdown_monitor.py（回撤监控通知）、heartbeat.py（心跳健康检查通知）、run.py（启动流程集成）
- 量化交易子系统：trading/alert.py（交易信号与开平仓通知）、config/settings.py（全局配置读取）

```mermaid
graph TB
subgraph "DCA子系统"
A["dca/run.py"] --> B["dca/notifier.py"]
C["dca/drawdown_monitor.py"] --> B
D["dca/heartbeat.py"] --> E["HTTP请求(直接调用API)"]
end
subgraph "量化交易子系统"
F["quant/trading/alert.py"] --> G["HTTP请求(直接调用API)"]
H["quant/config/settings.py"] --> I["环境变量读取<br/>TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID"]
end
B --> J["Telegram API: sendMessage"]
E --> J
G --> J
```

图表来源
- [dca/notifier.py:1-188](file://dca/notifier.py#L1-L188)
- [dca/drawdown_monitor.py:45-244](file://dca/drawdown_monitor.py#L45-L244)
- [dca/heartbeat.py:40-78](file://dca/heartbeat.py#L40-L78)
- [quant/trading/alert.py:1-96](file://quant/trading/alert.py#L1-L96)
- [quant/config/settings.py:130-135](file://quant/config/settings.py#L130-L135)

章节来源
- [dca/README.md:53-64](file://dca/README.md#L53-L64)
- [quant/docs/PHASE2_CONFIG_REPORT.md:150-156](file://quant/docs/PHASE2_CONFIG_REPORT.md#L150-L156)

## 核心组件
- Notifier（DCA通知器）
  - 负责统一发送Telegram消息，内置去重与限速逻辑，支持HTML解析模式
  - 暴露多种业务通知方法：买入成功/失败、每日摘要、系统启停、错误告警
- TelegramAlert（交易通知器）
  - 面向交易事件的通知封装，包含策略信号、开仓、平仓、日报与异常报警
- settings（全局配置）
  - 从环境变量读取TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID，供各模块使用
- heartbeat（心跳健康检查）
  - 独立的健康检查脚本，直接调用Telegram API进行状态上报
- drawdown_monitor（回撤监控）
  - 基于OKX数据计算回撤并触发警报，通过Notifier发送Telegram消息

章节来源
- [dca/notifier.py:39-188](file://dca/notifier.py#L39-L188)
- [quant/trading/alert.py:12-96](file://quant/trading/alert.py#L12-L96)
- [quant/config/settings.py:130-135](file://quant/config/settings.py#L130-L135)
- [dca/heartbeat.py:45-59](file://dca/heartbeat.py#L45-L59)
- [dca/drawdown_monitor.py:45-244](file://dca/drawdown_monitor.py#L45-L244)

## 架构总览
下图展示了Telegram通知在系统中的整体交互流程：配置读取、消息构建、发送与错误处理。

```mermaid
sequenceDiagram
participant App as "应用进程"
participant Settings as "配置(settings)"
participant Notifier as "Notifier/TelegramAlert"
participant TG as "Telegram API"
App->>Settings : 读取 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID
Settings-->>App : 返回环境变量值
App->>Notifier : 构造消息文本(HTML)
Notifier->>TG : POST /sendMessage (chat_id, text, parse_mode=HTML)
TG-->>Notifier : HTTP 200/错误码
Notifier-->>App : 返回发送结果(成功/失败)
```

图表来源
- [quant/config/settings.py:130-135](file://quant/config/settings.py#L130-L135)
- [dca/notifier.py:74-100](file://dca/notifier.py#L74-L100)
- [quant/trading/alert.py:18-31](file://quant/trading/alert.py#L18-L31)

## 详细组件分析

### Notifier（DCA通知器）
- 初始化与启用判断
  - 从环境变量或参数注入bot_token与chat_id；若任一为空则禁用通知并记录警告
- 去重与限速
  - 基于消息文本MD5哈希实现5分钟窗口内去重
  - 每次发送前检查时间间隔，确保至少1秒一次，避免触发平台限流
- 发送流程
  - 使用requests.Session复用连接，支持HTTP_PROXY代理
  - 设置parse_mode=HTML以支持富文本
  - 捕获异常并记录错误日志
- 业务方法
  - notify_buy / notify_buy_failed：买入成功/失败通知
  - notify_daily_summary：每日持仓与盈亏摘要
  - notify_system_start / notify_system_stop：系统启停通知
  - notify_error：错误告警

```mermaid
classDiagram
class Notifier {
+string bot_token
+string chat_id
+bool enabled
+send(level, title, details) bool
+notify_buy(asset, price, size, cost_rmb, buy_count, reason) void
+notify_buy_failed(asset, error) void
+notify_daily_summary(summary) void
+notify_system_start() void
+notify_system_stop() void
+notify_error(error) void
-_is_duplicate(text) bool
-_send_telegram(text) bool
}
```

图表来源
- [dca/notifier.py:39-188](file://dca/notifier.py#L39-L188)

章节来源
- [dca/notifier.py:1-188](file://dca/notifier.py#L1-L188)

### TelegramAlert（交易通知器）
- 初始化与启用判断
  - 从环境变量读取token与chat_id，未配置时禁用
- 发送流程
  - 直接POST到Telegram API，parse_mode=HTML
  - 异常捕获并打印失败信息
- 业务方法
  - signal：策略信号生成通知
  - trade_open / trade_close：开仓与平仓通知
  - daily_report：每日交易简报
  - error：系统异常报警

```mermaid
classDiagram
class TelegramAlert {
+string token
+string chat_id
+bool enabled
+send(message) bool
+signal(symbol, direction, score, confidence, reason) bool
+trade_open(symbol, direction, price, quantity) bool
+trade_close(symbol, pnl, pnl_pct, reason) bool
+daily_report(equity, pnl_pct, positions, trades_today) bool
+error(message) bool
}
```

图表来源
- [quant/trading/alert.py:12-96](file://quant/trading/alert.py#L12-L96)

章节来源
- [quant/trading/alert.py:1-96](file://quant/trading/alert.py#L1-L96)

### heartbeat（心跳健康检查）
- 直接从环境变量读取TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID
- 支持HTTP_PROXY代理
- 发送健康状态消息，异常静默处理

章节来源
- [dca/heartbeat.py:45-59](file://dca/heartbeat.py#L45-L59)

### drawdown_monitor（回撤监控）
- 使用Notifier发送回调警报与每日报告
- 从OKX拉取K线与Ticker数据，计算回撤百分比
- 阈值触发后发送Telegram消息，并持久化已触发阈值以避免重复

章节来源
- [dca/drawdown_monitor.py:45-244](file://dca/drawdown_monitor.py#L45-L244)

### run.py（启动流程集成）
- 加载.env环境变量
- 启动Notifier并发送系统启停通知
- 每日定时发送持仓摘要与资金费更新
- 异常捕获并通过Notifier发送错误告警

章节来源
- [dca/run.py:20-219](file://dca/run.py#L20-L219)

## 依赖关系分析
- 环境变量读取
  - dca模块：通过os.getenv读取TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID、HTTP_PROXY
  - quant模块：通过settings.py集中读取TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID
- 外部依赖
  - requests用于HTTP请求，Session复用连接
  - dotenv用于加载.env文件（dca子模块）
- 内部耦合
  - drawdown_monitor依赖Notifier
  - run.py依赖Notifier与Engine状态管理

```mermaid
graph LR
Env[".env / 环境变量"] --> Run["dca/run.py"]
Env --> Heartbeat["dca/heartbeat.py"]
Env --> Drawdown["dca/drawdown_monitor.py"]
Env --> Settings["quant/config/settings.py"]
Run --> Notifier["dca/notifier.py"]
Drawdown --> Notifier
Settings --> Alert["quant/trading/alert.py"]
Notifier --> TG["Telegram API"]
Heartbeat --> TG
Alert --> TG
```

图表来源
- [dca/run.py:20-219](file://dca/run.py#L20-L219)
- [dca/heartbeat.py:45-59](file://dca/heartbeat.py#L45-L59)
- [dca/drawdown_monitor.py:45-244](file://dca/drawdown_monitor.py#L45-L244)
- [quant/config/settings.py:130-135](file://quant/config/settings.py#L130-L135)
- [dca/notifier.py:1-188](file://dca/notifier.py#L1-L188)
- [quant/trading/alert.py:1-96](file://quant/trading/alert.py#L1-L96)

章节来源
- [dca/README.md:53-64](file://dca/README.md#L53-L64)
- [quant/docs/PHASE2_CONFIG_REPORT.md:150-156](file://quant/docs/PHASE2_CONFIG_REPORT.md#L150-L156)

## 性能与限流
- 去重机制
  - Notifier对相同文本在5分钟内去重，降低重复通知压力
- 限速控制
  - 每次发送前检查时间间隔，保证至少1秒一次，避免触发Telegram平台限流
- 连接复用
  - 使用requests.Session保持连接，减少握手开销
- 代理支持
  - 支持HTTP_PROXY环境变量，便于网络受限环境部署
- 超时与重试
  - 当前实现设置timeout=10s，未内置重试；建议在调用层增加指数退避重试（如最多3次，间隔2-4-8秒）

章节来源
- [dca/notifier.py:59-100](file://dca/notifier.py#L59-L100)
- [quant/trading/alert.py:18-31](file://quant/trading/alert.py#L18-L31)
- [dca/heartbeat.py:45-59](file://dca/heartbeat.py#L45-L59)

## 故障排查指南
- 常见错误与定位
  - 未配置环境变量：Notifier会记录“Telegram 未配置”警告；检查TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID是否设置
  - 发送失败：查看日志中的HTTP状态码与响应体片段，确认chat_id与token是否正确
  - 网络问题：检查HTTP_PROXY设置与网络连通性
  - 限流触发：降低发送频率或增加去重窗口
- 调试建议
  - 开启DEBUG级别日志，观察去重与发送过程
  - 使用curl或Postman测试Telegram API端点，验证token与chat_id有效性
  - 在本地运行单测或最小化脚本复现问题

章节来源
- [dca/notifier.py:55-100](file://dca/notifier.py#L55-L100)
- [quant/trading/alert.py:18-31](file://quant/trading/alert.py#L18-L31)
- [dca/heartbeat.py:45-59](file://dca/heartbeat.py#L45-L59)

## 结论
XNLH系统的Telegram通知功能通过统一的Notifier与专用的TelegramAlert模块实现，具备去重、限速、代理支持与HTML富文本能力。环境变量集中管理，便于多环境部署。建议在生产环境中完善重试机制与更细粒度的限流策略，以提升稳定性与可观测性。

## 附录：环境变量与模板说明

### 环境变量
- TELEGRAM_BOT_TOKEN：Telegram Bot Token，用于鉴权访问Bot API
- TELEGRAM_CHAT_ID：目标聊天ID（个人或群组），用于指定接收方
- HTTP_PROXY：可选代理地址，用于网络受限环境

章节来源
- [dca/README.md:53-64](file://dca/README.md#L53-L64)
- [quant/config/settings.py:130-135](file://quant/config/settings.py#L130-L135)
- [quant/docs/PHASE2_CONFIG_REPORT.md:150-156](file://quant/docs/PHASE2_CONFIG_REPORT.md#L150-L156)

### 消息模板与触发条件
- DCA通知（Notifier）
  - 买入成功：包含标的、价格、数量、成本、买入次数与触发原因
  - 买入失败：包含错误信息
  - 每日摘要：汇总各标的价格、持仓、均价、盈亏、年化、持仓天数与买入次数
  - 系统启停：记录系统启动与停止时间
  - 错误告警：输出异常堆栈或错误信息
- 交易通知（TelegramAlert）
  - 策略信号：方向、因子值、置信度与原因
  - 开仓/平仓：方向、均价/盈亏、数量与原因
  - 每日简报：净值、今日盈亏、持仓数与交易笔数
  - 异常报警：异常内容与时间戳

章节来源
- [dca/notifier.py:102-177](file://dca/notifier.py#L102-L177)
- [quant/trading/alert.py:33-96](file://quant/trading/alert.py#L33-L96)

### Bot创建与Chat ID获取步骤
- 创建Bot
  - 在Telegram中与@BotFather对话，使用/newbot命令创建新Bot，获得Token
- 获取Chat ID
  - 将Bot添加至目标群组或私聊，发送任意消息
  - 通过Telegram API getUpdates接口或第三方工具获取chat_id
- 权限配置
  - 群组场景需授予Bot“发送消息”权限
  - 私聊场景无需额外权限，但需确保用户主动与Bot交互过

[本节为概念性指导，不直接分析具体文件]

### 安全最佳实践
- 将TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID存入.env文件，并确保.gitignore忽略该文件
- 不在代码中硬编码敏感信息，仅通过环境变量注入
- 生产环境建议使用密钥管理服务（如Vault、云厂商KMS）托管凭证
- 限制Bot权限，仅授予必要能力（如发送消息）

章节来源
- [dca/README.md:22-23](file://dca/README.md#L22-L23)
- [dca/README.md:53-64](file://dca/README.md#L53-L64)

### 限流与重试配置建议
- 限流
  - 保持至少1秒一次的发送间隔（Notifer已实现）
  - 合理设置去重窗口（默认5分钟），避免高频重复
- 重试
  - 在调用层实现指数退避重试（例如最多3次，间隔2-4-8秒）
  - 对网络异常与HTTP非200状态码进行区分处理
- 代理
  - 配置HTTP_PROXY环境变量，确保网络可达

章节来源
- [dca/notifier.py:74-100](file://dca/notifier.py#L74-L100)
- [dca/heartbeat.py:45-59](file://dca/heartbeat.py#L45-L59)