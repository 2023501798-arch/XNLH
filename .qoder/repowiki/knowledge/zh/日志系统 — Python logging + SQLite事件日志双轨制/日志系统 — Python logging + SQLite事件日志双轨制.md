---
kind: logging_system
name: 日志系统 — Python logging + SQLite事件日志双轨制
category: logging_system
scope:
    - '**'
source_files:
    - dca/run.py
    - dca/drawdown_monitor.py
    - dca/notifier.py
    - quant/trading/event_log.py
    - quant/trading/engine.py
---

本仓库的日志系统采用**双轨制**：面向人类可读的控制台/文件日志（Python `logging`）与面向机器可回放的结构化事件日志（SQLite `event_log` 表），两者互补覆盖运行期诊断与事后审计需求。

## 1. 控制台/文件日志（Python logging）
- **框架**：标准库 `logging`，未引入第三方日志框架（如 loguru、structlog）。
- **配置方式**：各子系统在启动时自行调用 `logging.basicConfig()` 或创建 `RotatingFileHandler`，格式统一为 `%(asctime)s [%(name)s] %(levelname)s: %(message)s`（DCA）或 `%(asctime)s [%(levelname)s] %(message)s`（部分数据采集脚本）。
- **根 logger 命名空间**：
  - DCA 模块使用 `dca.*` 前缀（`dca.run`、`dca.loop`、`dca.main`、`dca.engine`、`dca.notifier`、`dca.equity`、`dca.dashboard`），由 `dca/run.py` 中的 `setup_logging()` 统一设置级别（通过环境变量 `LOG_LEVEL` 控制，默认 INFO）并附加控制台 handler。
  - 数据采集脚本（如 `quant/data/ws_collector_v3.py`、`quant/data/fetch_orderbook_v4.py`）各自独立 `basicConfig`，logger 名为 `ws`、`orderbook` 等。
- **输出目标**：
  - 控制台 stdout（systemd 捕获后写入 `dca/dca.log`）。
  - 文件：`dca/logs/` 目录下按模块分文件（`dca.log`、`drawdown_monitor.log`）；`quant/logs/` 下存放 `quant.log`、`alpha_factory.log`、`shadow.log` 等历史日志。
- **轮转策略**：DCA 启动脚本中导入了 `logging.handlers.RotatingFileHandler`，但当前 `setup_logging()` 仅添加 StreamHandler，未启用文件轮转。

## 2. 结构化事件日志（SQLite event_log）
- **核心模块**：`quant/trading/event_log.py` 定义 `EventLog` 类与 `EventType` 枚举，所有交易生命周期事件均写入 `trading_log.db` 的 `event_log` 表。
- **事件类型**：涵盖信号（`SIGNAL_GENERATED/APPROVED/REJECTED`）、订单（`ORDER_SUBMITTED/FILLED/FAILED`）、仓位（`POSITION_OPENED/CLOSED`）、退出（止损/止盈/移动止损/超时/信号退出）、系统（`ENGINE_STARTED/STOPPED/HEALTH_CHECK/CAPITAL_UPDATED`）及错误（`API_FAILED/CIRCUIT_BREAKER`）。
- **字段结构**：`timestamp`(UTC ISO)、`event_type`、`trade_id`、`symbol`、`data`(JSON 序列化)、`created_at`，并对 `trade_id`、`event_type`、`timestamp` 建索引。
- **批量写入**：提供 `log_batch(events)` 原子批量插入，保证关键路径（下单→成交→建仓）多事件的原子性。
- **查询接口**：支持按 trade_id、event_type、最近 N 条查询，便于对账与回放。

## 3. 架构与约定
- **分层职责**：`TradingEngine`（`quant/trading/engine.py`）作为编排层，在每个交易阶段显式调用 `event_log.*` 方法记录事件，同时用 `print(f'  [Engine] ...')` 输出人类可读日志；监控层 `Monitor` 负责将信号、意图、订单、交易记录落库到 `signals`、`decisions`、`orders`、`trades` 等表。
- **去重与幂等**：FLAT 信号在同一 6H 周期内去重（内存 `_last_logged_signals` + DB 检查），避免重启重复记账。
- **告警通道**：DCA 模块通过 `notifier.Notifier`（Telegram Bot）发送结构化通知，带 `AlertLevel` 分级（INFO/WARNING/CRITICAL/PROFIT/LOSS）与 emoji 前缀，内置 5 分钟消息去重与限速。
- **Drawdown 监控**：`dca/drawdown_monitor.py` 独立进程，使用 `logging.basicConfig` 写 `drawdown_monitor.log`，并通过 Telegram 推送回撤阈值警报。

## 4. 约定与约束
- **日志级别**：DCA 根 logger 级别由环境变量 `LOG_LEVEL` 控制（默认 INFO）；采集脚本硬编码 `level=logging.INFO`。
- **时间戳**：事件日志统一使用 UTC ISO 字符串（`datetime.now(timezone.utc).isoformat()`），确保跨时区一致性。
- **结构化数据**：所有 `data` 字段必须为 JSON 可序列化字典，禁止直接写入对象或二进制。
- **无全局日志配置中心**：每个子系统自行初始化 logger，缺乏统一的 `logging.config.dictConfig` 集中管理，存在格式不一致风险。
- **未实现**：日志轮转（RotatingFileHandler 已导入但未使用）、异步写入、日志聚合（如 ELK/Loki）、结构化 JSON 行格式（目前为 human-readable 文本）。