# Agent Hub多智能体系统

<cite>
**本文引用的文件**   
- [quant/agent_hub/__init__.py](file://quant/agent_hub/__init__.py)
- [quant/agent_hub/db.py](file://quant/agent_hub/db.py)
- [quant/agent_hub/registry.py](file://quant/agent_hub/registry.py)
- [quant/agent_hub/bus.py](file://quant/agent_hub/bus.py)
- [quant/agent_hub/handoff.py](file://quant/agent_hub/handoff.py)
- [quant/agent_hub/lifecycle.py](file://quant/agent_hub/lifecycle.py)
- [quant/agent_hub_cli.py](file://quant/agent_hub_cli.py)
- [quant/tests/test_agent_hub.py](file://quant/tests/test_agent_hub.py)
- [quant/agent_hub/HANDOFF_GUIDE.md](file://quant/agent_hub/HANDOFF_GUIDE.md)
</cite>

## 更新摘要
**所做更改**   
- 更新了故障排查指南章节，新增基于HANDOFF_GUIDE.md中12个坑点的详细排查方法
- 增强了最佳实践部分，整合了信号去重和异常处理的正确实现方式
- 完善了交接文档生成器的说明，强调实时状态抓取功能
- 更新了CLI工具的使用示例，包含更多实际应用场景

## 目录
1. [简介](#简介)
2. [项目结构](#项目结构)
3. [核心组件](#核心组件)
4. [架构总览](#架构总览)
5. [详细组件分析](#详细组件分析)
6. [依赖关系分析](#依赖关系分析)
7. [性能与可扩展性](#性能与可扩展性)
8. [故障排查指南](#故障排查指南)
9. [结论](#结论)
10. [附录：使用示例与最佳实践](#附录使用示例与最佳实践)

## 简介
Agent Hub 是 XNLH 量化系统中的"多智能体编排与交接"基础设施，提供：
- 智能体注册与生命周期管理（含自动退休与代际接棒）
- 任务注册、进度追踪与自动重分配
- 智能体间通信总线（点对点与按角色路由）
- 自动生成岗位交接手册（Markdown），并嵌入实盘系统实时状态快照
- 完整的 CLI 工具链与自动化测试用例

该子系统通过 SQLite 持久化所有状态，确保在上下文压缩达到阈值时，旧智能体无缝退休，新智能体自动继承任务与上下文。

## 项目结构
Agent Hub 位于 quant/agent_hub 目录下，采用模块化的职责划分：
- db.py：数据库初始化与连接管理
- registry.py：智能体与任务的注册表 API
- bus.py：智能体间消息总线
- handoff.py：交接文档生成器（含远程服务器状态抓取）
- lifecycle.py：生命周期管理与自动轮换调度
- __init__.py：对外统一导出入口
- agent_hub_cli.py：命令行工具，覆盖注册、心跳、退休、任务、消息等全部操作
- tests/test_agent_hub.py：端到端集成测试，验证完整流程
- HANDOFF_GUIDE.md：交接与防呆手册模板，包含12个历史经典坑点

```mermaid
graph TB
subgraph "Agent Hub 模块"
DB["db.py<br/>SQLite 初始化与连接"]
REG["registry.py<br/>Agent/Task 注册表"]
BUS["bus.py<br/>消息总线"]
HOF["handoff.py<br/>交接文档生成器"]
LIF["lifecycle.py<br/>生命周期与轮换"]
INIT["__init__.py<br/>统一导出"]
CLI["agent_hub_cli.py<br/>CLI 工具"]
TEST["tests/test_agent_hub.py<br/>集成测试"]
GUIDE["HANDOFF_GUIDE.md<br/>交接与防呆手册"]
end
INIT --> DB
INIT --> REG
INIT --> BUS
INIT --> HOF
INIT --> LIF
LIF --> REG
LIF --> BUS
LIF --> HOF
BUS --> REG
BUS --> DB
HOF --> REG
HOF --> DB
CLI --> INIT
TEST --> INIT
```

**图表来源**
- [quant/agent_hub/__init__.py:1-22](file://quant/agent_hub/__init__.py#L1-L22)
- [quant/agent_hub/db.py:1-93](file://quant/agent_hub/db.py#L1-L93)
- [quant/agent_hub/registry.py:1-155](file://quant/agent_hub/registry.py#L1-L155)
- [quant/agent_hub/bus.py:1-70](file://quant/agent_hub/bus.py#L1-L70)
- [quant/agent_hub/handoff.py:1-236](file://quant/agent_hub/handoff.py#L1-L236)
- [quant/agent_hub/lifecycle.py:1-112](file://quant/agent_hub/lifecycle.py#L1-L112)
- [quant/agent_hub_cli.py:1-344](file://quant/agent_hub_cli.py#L1-L344)
- [quant/tests/test_agent_hub.py:1-136](file://quant/tests/test_agent_hub.py#L1-L136)
- [quant/agent_hub/HANDOFF_GUIDE.md:1-161](file://quant/agent_hub/HANDOFF_GUIDE.md#L1-L161)

## 核心组件
- 数据库层（db.py）
  - 负责 SQLite 路径解析、连接池式获取、以及四张核心表的初始化：agents、tasks、messages、archives
  - 支持环境变量 XNLH_DATA_DIR 指定数据目录，默认落至 data/agent_system.db
- 注册表（registry.py）
  - AgentRegistry：智能体的注册、查询、状态更新、压缩计数递增
  - TaskRegistry：任务创建、进展更新、按角色/智能体查询、退休时任务重分配
- 消息总线（bus.py）
  - 支持点对点发送与按 role_id 路由到当前 ACTIVE 的智能体
  - 未读拉取与自动标记已读；对话历史查询
- 交接文档生成器（handoff.py）
  - 通过 SSH 远程读取交易库（equity、trades、shadow_positions、服务状态）
  - 生成 Markdown 交接手册，包含实时权益、持仓、胜率、回撤、服务状态等
- 生命周期管理器（lifecycle.py）
  - 记录活动与上下文压缩计数，超过阈值触发退休与代际接棒
  - 执行交接全流程：生成文档、归档轨迹、注册新一代、重分配任务、发送通知
- CLI（agent_hub_cli.py）
  - 提供 register、status、heartbeat、retire、task、send、inbox、list-agents、list-archives、whoami 等命令
  - 支持 --role-id 自动解析当前 ACTIVE Agent，降低使用门槛
- 测试（tests/test_agent_hub.py）
  - 覆盖注册、任务、消息、自动退休与交接、任务重分配、通知消息等全链路断言

**章节来源**
- [quant/agent_hub/db.py:1-93](file://quant/agent_hub/db.py#L1-L93)
- [quant/agent_hub/registry.py:1-155](file://quant/agent_hub/registry.py#L1-L155)
- [quant/agent_hub/bus.py:1-70](file://quant/agent_hub/bus.py#L1-L70)
- [quant/agent_hub/handoff.py:1-236](file://quant/agent_hub/handoff.py#L1-L236)
- [quant/agent_hub/lifecycle.py:1-112](file://quant/agent_hub/lifecycle.py#L1-L112)
- [quant/agent_hub_cli.py:1-344](file://quant/agent_hub_cli.py#L1-L344)
- [quant/tests/test_agent_hub.py:1-136](file://quant/tests/test_agent_hub.py#L1-L136)

## 架构总览
Agent Hub 以 SQLite 为单一事实源，围绕"智能体—任务—消息—归档"的闭环设计，实现上下文老化驱动的自动退休与无缝接棒。

```mermaid
classDiagram
class AgentRegistry {
+register_agent(role_id, role_name, generation, max_compression_threshold) str
+get_agent(agent_id) dict|None
+get_active_agent_by_role(role_id) dict|None
+increment_compression(agent_id, delta) int
+set_agent_status(agent_id, status, handoff_doc_path) void
}
class TaskRegistry {
+create_task(title, role_id, priority, assigned_agent_id) str
+update_task_progress(task_id, progress_summary, deliverables, status) void
+get_tasks_by_agent(agent_id) dict[]
+get_active_tasks_by_role(role_id) dict[]
+reassign_tasks(old_agent_id, new_agent_id) void
}
class MessageBus {
+send(sender_agent_id, receiver_id, msg_type, content) str
+receive_unread(agent_id) dict[]
+get_conversation_history(agent1_id, agent2_id, limit) dict[]
}
class HandoffGenerator {
+generate_handoff_document(old_agent, next_generation, custom_notes) str
+fetch_live_system_state() dict
}
class AgentLifecycleManager {
+record_activity(agent_id, compression_increment) tuple~int,bool~
+execute_relay_handoff(old_agent_id, custom_notes, transcript_path) dict
+check_and_relay_if_needed(agent_id, custom_notes) dict|None
}
AgentLifecycleManager --> AgentRegistry : "使用"
AgentLifecycleManager --> TaskRegistry : "使用"
AgentLifecycleManager --> MessageBus : "使用"
AgentLifecycleManager --> HandoffGenerator : "使用"
MessageBus --> AgentRegistry : "按角色路由"
HandoffGenerator --> AgentRegistry : "读取任务"
HandoffGenerator --> TaskRegistry : "读取任务"
```

**图表来源**
- [quant/agent_hub/registry.py:1-155](file://quant/agent_hub/registry.py#L1-L155)
- [quant/agent_hub/bus.py:1-70](file://quant/agent_hub/bus.py#L1-L70)
- [quant/agent_hub/handoff.py:1-236](file://quant/agent_hub/handoff.py#L1-L236)
- [quant/agent_hub/lifecycle.py:1-112](file://quant/agent_hub/lifecycle.py#L1-L112)

## 详细组件分析

### 数据库与表模型（db.py）
- 表结构
  - agents：智能体注册信息（ID、岗位、代数、状态、压缩计数、阈值、时间戳、退休时间与交接文档路径）
  - tasks：任务信息（ID、标题、岗位、指派智能体、状态、优先级、进展、产物、时间戳）
  - messages：消息（ID、发送者、接收者、类型、内容、已读标志、发送时间）
  - archives：归档（ID、智能体、岗位、代数、转录路径、交接摘要、归档时间）
- 连接与初始化
  - get_connection：返回 sqlite3.Row 的行工厂连接，超时 30s
  - init_agent_db：若表不存在则创建，返回实际数据库路径

**章节来源**
- [quant/agent_hub/db.py:1-93](file://quant/agent_hub/db.py#L1-L93)

### 注册表（registry.py）
- AgentRegistry
  - register_agent：生成唯一 agent_id（含 role_id 与 generation），写入 agents 表
  - get_active_agent_by_role：按 role_id 查找最新 ACTIVE 智能体（按 generation 与 created_at 排序）
  - increment_compression：原子增加压缩计数并回写
  - set_agent_status：支持 ACTIVE/HANDOVER/RETIRED，并在 RETIRED 时写入 retired_at 与 handoff_doc_path
- TaskRegistry
  - create_task：若未指定 assigned_agent_id，则自动分配给该 role 的 ACTIVE 智能体
  - update_task_progress：支持更新进展、产物（JSON）、状态
  - reassign_tasks：将旧智能体的未完成任务转交给新智能体

**章节来源**
- [quant/agent_hub/registry.py:1-155](file://quant/agent_hub/registry.py#L1-L155)

### 消息总线（bus.py）
- send：支持直接发送给 agent_id，或按 role_id 路由到当前 ACTIVE 智能体；写入 messages 表
- receive_unread：拉取未读并按批标记已读，避免重复处理
- get_conversation_history：双向对话历史查询（限制条数）

**章节来源**
- [quant/agent_hub/bus.py:1-70](file://quant/agent_hub/bus.py#L1-L70)

### 交接文档生成器（handoff.py）
- fetch_live_system_state：通过 SSH 访问远程服务器，读取交易库 equity、trades、shadow_positions 与服务状态，计算回撤与胜率
- _format_live_state_section：将状态字典格式化为 Markdown 行
- generate_handoff_document：根据老智能体的任务与进度，结合实时系统状态，生成 Markdown 交接手册并落盘

**章节来源**
- [quant/agent_hub/handoff.py:1-236](file://quant/agent_hub/handoff.py#L1-L236)

### 生命周期管理器（lifecycle.py）
- record_activity：增加压缩计数并判断是否达到退休门限
- execute_relay_handoff：完整退休与接棒流程
  - 生成交接文档
  - 标记老智能体为 RETIRED 并归档
  - 注册新一代智能体（Gen N+1）
  - 重分配未完成的任务
  - 发送交接通知消息
- check_and_relay_if_needed：检查条件并自动触发交接

**章节来源**
- [quant/agent_hub/lifecycle.py:1-112](file://quant/agent_hub/lifecycle.py#L1-L112)

### CLI 工具（agent_hub_cli.py）
- 命令分类
  - 智能体管理：register、status、heartbeat、retire、list-agents、whoami
  - 任务管理：task add/update/done/list
  - 消息管理：send、inbox
- 特性
  - 支持 --role-id 自动解析 ACTIVE Agent
  - heartbeat 支持 --delta 增量压缩计数与 --notes 备注
  - retire 支持手动触发退休与交接

**章节来源**
- [quant/agent_hub_cli.py:1-344](file://quant/agent_hub_cli.py#L1-L344)

### 集成测试（tests/test_agent_hub.py）
- 覆盖场景
  - 智能体注册与查询
  - 任务创建与进展更新
  - 智能体间消息收发与未读标记
  - 模拟上下文压缩达到阈值触发退休
  - 自动交接、任务重分配、通知消息
  - 交接文档落盘与内容校验

**章节来源**
- [quant/tests/test_agent_hub.py:1-136](file://quant/tests/test_agent_hub.py#L1-L136)

## 依赖关系分析
- 模块耦合
  - lifecycle 强依赖 registry、bus、handoff，形成"调度中心"
  - bus 依赖 registry（按角色路由）与 db（持久化）
  - handoff 依赖 registry（任务读取）与 db（路径与环境）
- 外部依赖
  - SQLite 本地存储
  - SSH 远程访问交易库（handoff 模块）
- 潜在风险
  - SSH 不可达导致交接文档中系统状态 unavailable
  - 并发写入同一 SQLite 文件需保证事务隔离（当前为短事务提交）

```mermaid
graph LR
LIF["lifecycle.py"] --> REG["registry.py"]
LIF --> BUS["bus.py"]
LIF --> HOF["handoff.py"]
BUS --> REG
BUS --> DB["db.py"]
HOF --> REG
HOF --> DB
```

**图表来源**
- [quant/agent_hub/lifecycle.py:1-112](file://quant/agent_hub/lifecycle.py#L1-L112)
- [quant/agent_hub/bus.py:1-70](file://quant/agent_hub/bus.py#L1-L70)
- [quant/agent_hub/handoff.py:1-236](file://quant/agent_hub/handoff.py#L1-L236)
- [quant/agent_hub/registry.py:1-155](file://quant/agent_hub/registry.py#L1-L155)
- [quant/agent_hub/db.py:1-93](file://quant/agent_hub/db.py#L1-L93)

## 性能与可扩展性
- 数据库
  - SQLite 适合轻量级、单进程读写；高并发写入建议引入 WAL 模式或迁移至 PostgreSQL
- 消息总线
  - 当前为同步写入；未来可引入异步队列（如 Redis/RabbitMQ）提升吞吐
- 交接文档
  - SSH 调用存在网络延迟与失败风险；可增加重试与缓存机制
- 扩展点
  - 支持更多角色与任务类型
  - 接入外部监控（Prometheus/Grafana）统计压缩计数与交接频率
  - 支持多实例部署与分布式锁

## 故障排查指南
**更新** 基于HANDOFF_GUIDE.md中的12个历史经典坑点，新增以下详细排查方法：

### 信号去重相关故障
- **坑点7：信号去重锁不能拦 FLAT 平仓信号**
  - 症状：FLAT 信号被错误拦截，导致持仓无法平仓
  - 排查：检查 `alpha_engine.py` 中的去重逻辑，确认只拦截全新开仓而非平仓信号
  - 修复：去重应在 `engine.py` 的开仓环节做，反转信号应豁免去重

- **坑点11：last_signal_hour 必须在订单成交后才保存**
  - 症状：下单失败后信号锁已写入，本周期内无法重试
  - 排查：检查 `_save_last_signal_hour()` 调用时机
  - 修复：使用 `_pending_signal_symbols` 集合暂存，在订单 FILLED 后再保存

### 异常处理相关故障
- **坑点12：check_exits 必须独立 try/except**
  - 症状：`run_cycle()` 异常导致出场监控被跳过
  - 排查：检查异常处理块的结构
  - 修复：`run_cycle()`、`check_exits()`、`sync_dashboard_state()` 各自独立 try/except

### 数据一致性问题
- **坑点2：OHLCV 与 Open Interest 必须做 inner 交叉求交集**
  - 症状：OI 数据缺失导致时间轴索引错位
  - 排查：检查 `d6.join(o6, how='inner')` 是否正确
  - 修复：确保价格 K 线与持仓量同时做 inner join

- **坑点4：CCXT openInterestValue 字段语义变化**
  - 症状：OI 数据单位错误，因子输入完全错误
  - 排查：运行 `validation/check_oi_values.py` 检查 ratio 是否正常
  - 修复：校验 `oi_value / oi` ratio 是否约等于当前价格

### 日志与状态同步问题
- **坑点8：日志不能每 10 秒刷屏**
  - 症状：日志表数据过多，影响性能
  - 排查：检查 signals、decision_log、event_log 的去重逻辑
  - 修复：signals 表每个 symbol 每 6H 只写一条，decision_log 只在实际下单时写入

- **坑点10：sync_dashboard_state() 不能双写**
  - 症状：dashboard 状态重复写入
  - 排查：检查 `run()` 循环和 `run_cycle()` 中的调用位置
  - 修复：只在 `run()` 循环中调用一次

### 其他常见问题
- 找不到 ACTIVE Agent：确认已通过 register 注册且状态为 ACTIVE
- 交接文档无法生成：检查 SSH 密钥与服务器可达性，查看 handoff 模块日志
- 任务未重分配：确认任务状态为 PENDING/IN_PROGRESS/PAUSED，且旧智能体已 RETIRED
- 消息未送达：确认 receiver_id 是否为有效的 agent_id 或 role_id；检查 read_status

**章节来源**
- [quant/agent_hub_cli.py:1-344](file://quant/agent_hub_cli.py#L1-L344)
- [quant/tests/test_agent_hub.py:1-136](file://quant/tests/test_agent_hub.py#L1-L136)
- [quant/agent_hub/HANDOFF_GUIDE.md:32-92](file://quant/agent_hub/HANDOFF_GUIDE.md#L32-L92)

## 结论
Agent Hub 提供了稳健的多智能体生命周期管理与交接能力，通过 SQLite 持久化与 CLI 工具链，实现了上下文老化驱动的自动退休与无缝接棒。其模块化设计与完善的测试覆盖，为后续扩展与生产部署奠定了坚实基础。特别是 HANDOFF_GUIDE.md 中总结的12个历史经典坑点，为系统稳定性提供了宝贵的经验指导。

## 附录：使用示例与最佳实践
**更新** 基于最新的防呆手册，增强最佳实践指导：

### 常用命令
- 注册智能体：python agent_hub_cli.py register --role-id QUANT_ANALYST --role-name "量化分析师" --generation 1 --threshold 30
- 查看状态：python agent_hub_cli.py status --role-id QUANT_ANALYST
- 心跳记录：python agent_hub_cli.py heartbeat --role-id QUANT_ANALYST --delta 1 --notes "修复了信号偏差"
- 手动退休：python agent_hub_cli.py retire --role-id QUANT_ANALYST --notes "系统稳定，准备交接"
- 任务管理：python agent_hub_cli.py task add --role-id QUANT_ANALYST --title "优化参数" --priority HIGH
- 消息发送：python agent_hub_cli.py send --from QUANT_ANALYST_G1_xxx --to RISK_MONITOR --msg "止损系数设为5%"
- 查看未读：python agent_hub_cli.py inbox --role-id QUANT_ANALYST

### 最佳实践
- 每次对话轮次结束调用 heartbeat 记录压缩计数
- 重大变更前后进行 MD5 一致性校验与 OI 数据检查
- 交接前确保活跃任务进展与产物已更新
- 交接后由新智能体继续推进任务，并遵循 HANDOFF_GUIDE.md 中的防呆规则

### 运维诊断工具箱
**新增** 基于HANDOFF_GUIDE.md的标准诊断流程：
1. 本地与云端代码 MD5 一致性校验：`python quant\scripts\verify_local_cloud_md5.py`
2. OI 数据正确性检查：`cd quant; python validation\check_oi_values.py`
3. 5-Gate 因子验证：`cd quant; python validation\run_factor_validation.py`
4. 9-Gate 回测审计：`cd quant; python validation\strategy\run_all.py`
5. 云端系统全量死角与服务审计：`ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84 "/opt/xnlh/.venv/bin/python /opt/xnlh/scripts/full_system_audit.py"`
6. 回测与实盘信号镜像比对：`cd quant; python validation\verify_btc_signal.py`

**章节来源**
- [quant/agent_hub_cli.py:1-344](file://quant/agent_hub_cli.py#L1-L344)
- [quant/agent_hub/HANDOFF_GUIDE.md:95-123](file://quant/agent_hub/HANDOFF_GUIDE.md#L95-L123)
- [quant/agent_hub/HANDOFF_GUIDE.md:126-133](file://quant/agent_hub/HANDOFF_GUIDE.md#L126-L133)