# Telegram Bot集成

<cite>
**本文引用的文件**   
- [alert.py](file://quant/trading/alert.py)
- [notifier.py](file://dca/notifier.py)
- [heartbeat.py](file://dca/heartbeat.py)
- [drawdown_monitor.py](file://dca/drawdown_monitor.py)
- [run.py](file://dca/run.py)
- [config.py](file://dca/config.py)
- [settings.py](file://quant/config/settings.py)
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
10. [附录：配置与部署清单](#附录配置与部署清单)

## 简介
本文件为XNLH量化交易系统的Telegram Bot集成接口文档。系统当前通过HTTP API向Telegram发送通知消息，覆盖交易信号、风控告警、系统状态报告与错误通知等场景。文档涵盖Bot配置（Token与群组）、消息类型与格式、命令交互机制、模板定制、多语言支持、频率限制与错误处理策略，以及生产环境部署与监控要点。

说明：
- 当前仓库未实现Telegram Webhook或长轮询的“接收用户指令”的Bot服务，仅实现了“发送消息”的能力。
- 如需交互式控制（如查询持仓、开关策略），可在现有Notifier基础上扩展Webhook/长轮询处理器，并复用统一的消息模板与权限模型。

## 项目结构
与Telegram通知相关的代码主要分布在以下模块：
- quant/trading/alert.py：交易侧基础通知封装
- dca/notifier.py：DCA子系统通知器（含去重、限速、代理）
- dca/heartbeat.py：心跳检测与异常告警（定时任务）
- dca/drawdown_monitor.py：回撤监控与阈值告警（定时/循环）
- dca/run.py：DCA主程序入口（启动、循环、每日报告）
- dca/config.py：DCA运行参数与Dashboard端口
- quant/config/settings.py：全局配置（含Telegram环境变量读取）

```mermaid
graph TB
subgraph "交易侧"
A["quant/trading/alert.py<br/>TelegramAlert"]
end
subgraph "DCA子系统"
B["dca/notifier.py<br/>Notifier + AlertLevel"]
C["dca/heartbeat.py<br/>心跳检测"]
D["dca/drawdown_monitor.py<br/>回撤监控"]
E["dca/run.py<br/>主流程/每日报告"]
F["dca/config.py<br/>运行参数"]
end
subgraph "全局配置"
G["quant/config/settings.py<br/>TELEGRAM_* 变量"]
end
A --> |"调用"| G
B --> |"使用"| G
C --> |"发送告警"| B
D --> |"发送告警"| B
E --> |"发送摘要/启停"| B
```

**图表来源** 
- [alert.py:12-96](file://quant/trading/alert.py#L12-L96)
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)
- [drawdown_monitor.py:45-261](file://dca/drawdown_monitor.py#L45-L261)
- [run.py:105-174](file://dca/run.py#L105-L174)
- [settings.py:133-134](file://quant/config/settings.py#L133-L134)

**章节来源**
- [alert.py:12-96](file://quant/trading/alert.py#L12-L96)
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)
- [drawdown_monitor.py:45-261](file://dca/drawdown_monitor.py#L45-L261)
- [run.py:105-174](file://dca/run.py#L105-L174)
- [config.py:1-51](file://dca/config.py#L1-L51)
- [settings.py:133-134](file://quant/config/settings.py#L133-L134)

## 核心组件
- TelegramAlert（交易侧）
  - 用途：发送策略信号、开平仓提醒、每日简报、错误报警
  - 能力：HTML格式化、超时控制、启用开关（基于环境变量）
- Notifier（DCA子系统）
  - 用途：买入通知、失败通知、每日摘要、系统启停、错误通知
  - 能力：消息去重（MD5+时间窗口）、发送限速（≥1条/秒）、HTTP代理、Session复用
- Heartbeat（心跳）
  - 用途：周期性健康检查，连续失败触发Telegram告警
- DrawdownMonitor（回撤监控）
  - 用途：按阈值触发回调警报，每日固定时间发送总结报告

**章节来源**
- [alert.py:12-96](file://quant/trading/alert.py#L12-L96)
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)
- [drawdown_monitor.py:45-261](file://dca/drawdown_monitor.py#L45-L261)

## 架构总览
下图展示了从业务模块到Telegram API的调用链路，以及各组件的职责边界。

```mermaid
sequenceDiagram
participant Engine as "业务引擎<br/>交易/DCA/监控"
participant Notifier as "Notifier<br/>dca/notifier.py"
participant Alert as "TelegramAlert<br/>quant/trading/alert.py"
participant TG as "Telegram API"
Engine->>Notifier : send(level, title, details)
Note over Notifier : 去重/限速/代理/Session
Notifier->>TG : POST sendMessage(chat_id, text, HTML)
TG-->>Notifier : 200 OK / 错误码
Engine->>Alert : signal/trade_open/trade_close/daily_report/error
Alert->>TG : POST sendMessage(...)
TG-->>Alert : 200 OK / 错误码
```

**图表来源** 
- [notifier.py:74-116](file://dca/notifier.py#L74-L116)
- [alert.py:18-45](file://quant/trading/alert.py#L18-L45)

## 详细组件分析

### TelegramAlert（交易侧通知）
- 关键方法
  - send(message): 通用发送，HTML格式，超时10s
  - signal(symbol, direction, score, confidence, reason): 策略信号
  - trade_open(symbol, direction, price, quantity): 开仓提醒
  - trade_close(symbol, pnl, pnl_pct, reason): 平仓提醒
  - daily_report(equity, pnl_pct, positions, trades_today): 每日简报
  - error(message): 系统异常
- 数据格式
  - 文本采用HTML标签（<b>、<pre>等）
  - 包含时间戳、标的、方向、数值、原因等字段
- 错误处理
  - 捕获异常并返回False；未启用时直接跳过

```mermaid
classDiagram
class TelegramAlert {
+send(message) bool
+signal(symbol, direction, score, confidence, reason) bool
+trade_open(symbol, direction, price, quantity) bool
+trade_close(symbol, pnl, pnl_pct, reason) bool
+daily_report(equity, pnl_pct, positions, trades_today) bool
+error(message) bool
}
```

**图表来源** 
- [alert.py:12-96](file://quant/trading/alert.py#L12-L96)

**章节来源**
- [alert.py:12-96](file://quant/trading/alert.py#L12-L96)

### Notifier（DCA通知器）
- 关键能力
  - 去重：对消息文本做MD5哈希，5分钟窗口内重复则丢弃
  - 限速：确保相邻两次发送间隔≥1秒
  - 代理：支持HTTP_PROXY环境变量
  - Session：复用连接提升性能
- 关键方法
  - send(level, title, details): 统一入口
  - notify_buy(...), notify_buy_failed(...), notify_daily_summary(...), notify_system_start(), notify_system_stop(), notify_error(...)
- 级别枚举
  - INFO/WARNING/CRITICAL/PROFIT/LOSS，对应不同Emoji前缀

```mermaid
classDiagram
class AlertLevel {
<<enum>>
INFO
WARNING
CRITICAL
PROFIT
LOSS
}
class Notifier {
-bot_token string
-chat_id string
-proxy string
-_session Session
-_last_send float
-_dedup_cache dict
-_dedup_window int
+send(level, title, details) bool
-_is_duplicate(text) bool
-_send_telegram(text) bool
+notify_buy(asset, price, size, cost_rmb, buy_count, reason) void
+notify_buy_failed(asset, error) void
+notify_daily_summary(summary) void
+notify_system_start() void
+notify_system_stop() void
+notify_error(error) void
}
Notifier --> AlertLevel : "使用"
```

**图表来源** 
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)

**章节来源**
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)

### Heartbeat（心跳检测）
- 功能：每5分钟检查本地健康接口，连续失败≥3次且距上次告警>15分钟时，发送Telegram告警
- 输出：包含失败次数、宕机时长、建议排查命令

```mermaid
flowchart TD
Start(["开始"]) --> CheckHealth["请求健康接口"]
CheckHealth --> Ok{"状态=ok?"}
Ok --> |是| Reset["重置失败计数/更新时间"] --> End(["结束"])
Ok --> |否| IncFail["失败计数+1"] --> Threshold{"fail_count>=3<br/>且距上次告警>15分钟?"}
Threshold --> |否| SaveState["保存状态"] --> End
Threshold --> |是| SendAlert["发送Telegram告警"] --> UpdateLastAlert["更新上次告警时间"] --> SaveState --> End
```

**图表来源** 
- [heartbeat.py:62-99](file://dca/heartbeat.py#L62-L99)

**章节来源**
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)

### DrawdownMonitor（回撤监控）
- 功能：获取历史高点与最新价，计算回撤百分比，达到阈值即告警；每日固定时间发送总结报告
- 通知：通过Notifier发送CRITICAL/INFO级别消息

```mermaid
sequenceDiagram
participant Cron as "定时任务"
participant Monitor as "DrawdownMonitor"
participant API as "OKX市场API"
participant Notifier as "Notifier"
participant TG as "Telegram API"
Cron->>Monitor : check_and_alert()
Monitor->>API : 获取K线与Ticker
API-->>Monitor : 数据
Monitor->>Monitor : 计算回撤与阈值判断
alt 触发阈值
Monitor->>Notifier : send(CRITICAL, 标题, 详情)
Notifier->>TG : sendMessage(...)
else 每日报告
Monitor->>Notifier : send(INFO, 日报标题, 汇总)
Notifier->>TG : sendMessage(...)
end
```

**图表来源** 
- [drawdown_monitor.py:131-224](file://dca/drawdown_monitor.py#L131-L224)
- [notifier.py:74-116](file://dca/notifier.py#L74-L116)

**章节来源**
- [drawdown_monitor.py:45-261](file://dca/drawdown_monitor.py#L45-L261)

### run.py（DCA主流程与每日报告）
- 功能：单次运行、循环模式、查看持仓、回测
- 通知：系统启停、买入成功/失败、每日摘要（9点）

```mermaid
sequenceDiagram
participant CLI as "命令行"
participant Run as "run.py"
participant Engine as "DCAEngine"
participant Notifier as "Notifier"
participant TG as "Telegram API"
CLI->>Run : --loop/--status/--backtest
alt --loop
Run->>Notifier : notify_system_start()
loop 每SCAN_INTERVAL秒
Run->>Engine : run_cycle()
Engine-->>Run : 结果
Run->>Notifier : notify_buy / notify_buy_failed
alt 每天9点
Run->>Notifier : notify_daily_summary(summary)
end
end
Run->>Notifier : notify_system_stop()
else --status
Run->>Engine : get_summary()
Run-->>CLI : 打印摘要
end
```

**图表来源** 
- [run.py:105-174](file://dca/run.py#L105-L174)
- [notifier.py:137-176](file://dca/notifier.py#L137-L176)

**章节来源**
- [run.py:105-174](file://dca/run.py#L105-L174)

## 依赖关系分析
- 环境变量依赖
  - TELEGRAM_BOT_TOKEN、TELEGRAM_CHAT_ID：所有通知模块均依赖
  - HTTP_PROXY：可选，用于网络代理
- 模块耦合
  - drawdown_monitor与heartbeat直接依赖Notifier
  - run.py在循环中调用Notifier进行启停与摘要通知
  - alert.py独立于DCA，供交易侧直接调用

```mermaid
graph LR
Settings["settings.py<br/>TELEGRAM_*"] --> Alert["alert.py"]
Settings --> Notifier["notifier.py"]
Config["dca/config.py"] --> Run["run.py"]
Run --> Notifier
Drawdown["drawdown_monitor.py"] --> Notifier
Heartbeat["heartbeat.py"] --> Notifier
```

**图表来源** 
- [settings.py:133-134](file://quant/config/settings.py#L133-L134)
- [config.py:1-51](file://dca/config.py#L1-L51)
- [run.py:105-174](file://dca/run.py#L105-L174)
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)
- [drawdown_monitor.py:45-261](file://dca/drawdown_monitor.py#L45-L261)
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)

**章节来源**
- [settings.py:133-134](file://quant/config/settings.py#L133-L134)
- [config.py:1-51](file://dca/config.py#L1-L51)
- [run.py:105-174](file://dca/run.py#L105-L174)
- [notifier.py:22-188](file://dca/notifier.py#L22-L188)
- [drawdown_monitor.py:45-261](file://dca/drawdown_monitor.py#L45-L261)
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)

## 性能与限流
- 连接复用：Notifier使用requests.Session减少握手开销
- 发送限速：至少1秒间隔，避免触发Telegram速率限制
- 消息去重：MD5+时间窗口，降低重复告警风暴
- 超时设置：默认10秒，防止阻塞
- 代理支持：通过HTTP_PROXY透传，适配受限网络环境

[本节为通用指导，不直接分析具体文件]

## 故障排查指南
- 常见症状
  - 收不到消息：检查TELEGRAM_BOT_TOKEN与TELEGRAM_CHAT_ID是否配置正确
  - 频繁失败：确认网络连通性与代理设置
  - 告警风暴：检查去重窗口与限速逻辑是否生效
- 定位步骤
  - 查看日志：Notifier与Heartbeat会记录发送失败与异常
  - 验证Token：使用最小化脚本测试sendMessage
  - 观察状态：心跳与回撤监控的状态文件可辅助定位
- 恢复建议
  - 修正环境变量后重启相关进程
  - 清理state文件中的异常状态（谨慎操作）
  - 调整告警阈值与频率，避免误报

**章节来源**
- [notifier.py:74-116](file://dca/notifier.py#L74-L116)
- [heartbeat.py:62-99](file://dca/heartbeat.py#L62-L99)

## 结论
当前XNLH系统在Telegram集成方面已具备稳定的“发送通知”能力，覆盖交易信号、风控告警、系统状态与错误通知。Notifier提供去重、限速、代理与Session优化，适合生产环境。若需交互式控制，建议在Notifier之上扩展Webhook/长轮询处理器，并复用统一模板与权限模型。

[本节为总结性内容，不直接分析具体文件]

## 附录：配置与部署清单
- 环境变量
  - TELEGRAM_BOT_TOKEN：Bot Token（从@BotFather获取）
  - TELEGRAM_CHAT_ID：目标群组或私聊ID
  - HTTP_PROXY：可选，代理地址
- 群组与权限
  - 将Bot加入目标群组，授予“发送消息”权限
  - 私聊模式下，先与Bot对话一次以获取chat_id
- 部署建议
  - systemd服务：将run.py与heartbeat.py纳入systemd管理
  - crontab：心跳与健康检查每5分钟执行
  - 日志与状态：集中到logs与state目录，便于审计与恢复
- 监控与告警
  - 心跳失败阈值与告警间隔已在heartbeat中内置
  - 回撤监控阈值可调，日报发送时间固定为每日9点

**章节来源**
- [settings.py:133-134](file://quant/config/settings.py#L133-L134)
- [run.py:105-174](file://dca/run.py#L105-L174)
- [heartbeat.py:45-99](file://dca/heartbeat.py#L45-L99)
- [drawdown_monitor.py:190-224](file://dca/drawdown_monitor.py#L190-L224)