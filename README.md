<div align="center">
  <img src="assets/banner.svg" width="420" alt="XNLH">

  ![Python](https://img.shields.io/badge/-Python-3776AB?logo=python&logoColor=white&style=flat-square)
  ![Rust](https://img.shields.io/badge/-Rust-000000?logo=rust&logoColor=white&style=flat-square)
  ![Go](https://img.shields.io/badge/-Go-00ADD8?logo=go&logoColor=white&style=flat-square)

  <p><strong>XNLH</strong>：多资产永续合约量化交易系统 (Multi-Asset Quantitative Trading System)</p>

  [工作入口](#工作入口) · [系统概述](#系统概述) · [架构分层](#架构分层与职责边界) · [设计约束](#核心不变量与设计约束) · [文档地图](#文档地图与资产台账-全仓-20-篇权威事实源) · [核心风控](#核心风控参数) · [命令参考](#验证与门禁命令)
</div>

---

## 工作入口

| 你现在想做什么 | 打开这里 |
|---|---|
| 看当前任务、待验候选与已完成记录 | [任务面板](quant/docs/TASK_BOARD.md) |
| 分清主干、已部署版本与本地候选 | [版本状态](quant/docs/STATUS.md)（生产记录按标注时点阅读） |
| 看整套系统怎么运转、各模块负责什么 | [阶段知识总览](archive/docs/SYSTEM_KNOWLEDGE_20261101.md) · [数据流示意](archive/docs/SYSTEM_FLOW_20261028.md) |
| 查某项设计为什么这样定 | [决定文档](quant/docs/DECISIONS.md) |
| 查过去的调查、修复、验收与研究依据 | [归档主题目录](archive/docs/INDEX.md) |
| 维护共用日历、资产身份或参数定义 | [共同底座清单](contracts/manifest.json) |

文档分工：任务板管工作，STATUS 管带时点的版本记录，DECISIONS 管决定理由，归档保留详细依据。源码合入、产物构建、生产部署和当前运行分别核实。

---

## 系统概述

XNLH 是一套面向去中心化永续合约市场的多资产量化交易系统。系统采用三语言强解耦分层架构：
- **生产撮合与风控核心 (Rust)**：执行低延迟订单状态机、多级止损止盈调度、硬性风控熔断与确定性历史回放。
- **离线投研与选股引擎 (Python)**：执行 Alpha 因子计算、长周期高保真事件驱动回测、双周轮换选股评分与只读监控服务。
- **机动运维与管控工具 (Go)**：执行生产二进制与配置部署流、三端双向对账校验、运行时健康探测与应急管控。

系统各层通过单一事实源数据拓扑解耦，严格隔离外部未清洗变量，杜绝跨层隐式渗透与权限越界。

---

## 架构分层与职责边界

```mermaid
flowchart TB
    subgraph Research["Python 离线投研层 (quant/)"]
        FEAT["因子研发与特征工程"]
        UNIV["AssetScore v2 双周选池"]
        BT["SLTP 逐笔高保真回测"]
        DASH["只读作战看板 (mode=ro)"]
    end

    subgraph Production["Rust 生产交易核心 (quant-rs/)"]
        REAL["xnlh-real 实盘撮合引擎"]
        GATE["市场广度与流动性硬门禁"]
        RISK["风控熔断器 (Breaker)"]
        OPS_RS["xnlh-ops 定时状态同步"]
    end

    subgraph Control["Go 运维管控层 (quant-go/)"]
        CTL["xnlh-ctl 命令行管控工具箱"]
        RECON["verify_ops_parity 生产对账"]
        DEPLOY["原子部署与版本守护"]
    end

    Research -->|参数签名 & 资产池| Production
    Control -->|健康巡检 & 部署守护| Production
    Production -->|交易日志 & 状态镜像| Research
```

---

## 核心不变量与设计约束

1. **时区唯一性**：全系统时间戳强制统一为 **UTC** (`YYYY-MM-DD HH:MM:SS`)，禁止本地时区混用。
2. **信号物理同源**：生产撮合与离线回测严格共用同一信号计算函数，杜绝实盘与回测逻辑分叉。
3. **零前视截断**：特征与信号计算严禁引用当前 Bar 闭合后的任何未来数据。
4. **资金物理隔离**：Master 钱包冷存资金所有权，生产云端仅挂载无提现权限的 Agent 代理交易私钥。
5. **单进程独占锁**：实盘交易进程启动必须获取独占锁文件 (`real_engine.lock`)，杜绝多实例并发双重发单。
6. **故障即熔断 (Fail-Closed)**：网络异常、数据延迟或校验不一致时自动降级或停止开仓，禁止裸跑默认兜底值。

---

## 文档地图与资产台账 (全仓 20 篇权威事实源)

| 序号 | 类别 | 文件路径 | 核心定位与单一事实 |
|:---:|:---|:---|:---|
| 1 | 顶层契约 | [`CLAUDE.md`](CLAUDE.md) | 全局架构宪法、任务→文件映射表、生产DB读写矩阵、风控参数硬限制 |
| 2 | 顶层契约 | [`AGENTS.md`](AGENTS.md) | Agent 执行基线、分级验证规则、仓库整洁纪律、Always/Ask First/Never 护栏 |
| 3 | 顶层契约 | [`GEMINI.md`](GEMINI.md) | 沟通规范、工程铁律（卫语句/强类型边界/有效错误） |
| 4 | 仓库总览 | [`README.md`](README.md) | 项目定位、三线架构全景、全仓文档地图与资产台账、常用命令 |
| 5 | 多语言系统 | [`quant-go/README.md`](quant-go/README.md) | Go 外测机动运维工具集 (`xnlh-ctl`) 16 子命令参考与只读红线 |
| 6 | 多语言系统 | [`quant-rs/README.md`](quant-rs/README.md) | Rust 生产核心：`xnlh-real` 撮合引擎、`xnlh-ops` 运维、核心 crate 拓扑 |
| 7 | 全局事实源 | [`quant/docs/STATUS.md`](quant/docs/STATUS.md) | 实盘运行状态、账户资金概况、现役选股池标的与策略监控指标 |
| 8 | 全局事实源 | [`quant/docs/TASK_BOARD.md`](quant/docs/TASK_BOARD.md) | 任务调度总看板、各工单状态（OPEN / ACTIVE / BLOCKED / DONE） |
| 9 | 全局事实源 | [`quant/docs/DECISIONS.md`](quant/docs/DECISIONS.md) | 架构与业务决策不可推翻台账、生产发布流水记录 (ADR) |
| 10 | Python 总包 | [`quant/README.md`](quant/README.md) | Python 离线投研与周二选股子系统总览与目录结构 |
| 11 | 脚本工具 | [`quant/scripts/README.md`](quant/scripts/README.md) | 现役脚本职责矩阵（门禁校验、生产发布、回测执行与对账工具） |
| 12 | 量化投研 | [`quant/research/README.md`](quant/research/README.md) | 离线因子研发与画像分析定位说明 |
| 13 | 量化投研 | [`quant/research/REGISTRY.md`](quant/research/REGISTRY.md) | Alpha 因子候选与淘汰登记册 |
| 14 | 选股引擎 | [`quant/universe/README.md`](quant/universe/README.md) | 选股池引擎：AssetScore v2 评分体系、双周轮换状态机与硬门禁 |
| 15 | 交易核心 | [`quant/trading/README.md`](quant/trading/README.md) | 现役共享模块、冻结参考职责与兼容导入边界 |
| 16 | 因子框架 | [`quant/trading/factors/README.md`](quant/trading/factors/README.md) | 插件化 Alpha 因子框架接口契约与开发规范 |
| 17 | 数据存储 | [`quant/data/README.md`](quant/data/README.md) | 数据存储分层、清洗契约与单一事实源拓扑 |
| 18 | 回测系统 | [`quant/backtest/README.md`](quant/backtest/README.md) | SLTP 高保真回测引擎使用说明与预设冻结参数 |
| 19 | 协议接入 | [`quant/hl/README.md`](quant/hl/README.md) | Hyperliquid L1 接入封装、只读客户端与 Agent Wallet 签名 |
| 20 | 监控看板 | [`quant/dashboard/README.md`](quant/dashboard/README.md) | 作战监控看板运行规范（全局只读 `mode=ro`） |

> **规则约束**：全仓活跃文档上限严格限制在 20 篇之内，严禁随意增生。`quant/research/` 内的研究规格、登记与报告不占名额，须在 `quant/research/README.md` 留索引，研究结束后归入 `archive/`。历史探索产物一律收拢至 `archive/`。

---

## 目录结构

```text
XNLH/
├── quant/              # Python 离线投研、选股打分、回测管线与只读看板
│   ├── backtest/       # SLTP 高保真事件驱动回测引擎与管线算子
│   ├── universe/       # AssetScore v2 动态选股、评分与双周轮换
│   ├── trading/        # 现役共享模块、信号构建与旧兼容层
│   ├── reference/      # 冻结执行参考（仅用于本地审计与基准对照）
│   ├── dashboard/      # Web 监控看盘服务（全局只读 mode=ro）
│   └── docs/           # 业务事实源：STATUS、TASK_BOARD、DECISIONS
├── quant-rs/           # Rust 生产执行系统
│   ├── bins/           # 生产二进制：xnlh-real（撮合执行）、xnlh-ops（数据同步与运维）
│   └── crates/         # 基础库：hl-client（Hyperliquid 协议）、signal-builder 等
├── quant-go/           # Go 运维管控与命令行工具集（xnlh-ctl）
├── contracts/          # 共用日历、资产身份与有效参数的单源规则和派生数据
├── archive/            # 阶段知识、设计与验收依据、研究材料及退役实现
├── AGENTS.md           # 自动化工具与 Agent 执行规程与操作护栏
├── CLAUDE.md           # 系统总体架构契约、数据库读写矩阵与风控参数
└── GEMINI.md           # 编码规范、工程约束与沟通交互准则
```

---

## 核心风控参数

| 参数项 | 设定值 | 行为契约 |
|---|---|---|
| **单标的仓位上限** | 20% | 2.0x 杠杆下单标的最大名义敞口 40%，全仓满载 5 标的 (200% 名义敞口) |
| **累计最大回撤熔断** | 10% | 权益高位回撤达到 10% 触发全局停机告警并终止开仓 |
| **单日亏损熔断** | 5% | 单日亏损达 5% 立即终止当日交易 |
| **连续亏损熔断** | 6 笔 | 连续发生 6 笔亏损触发交易挂起，强制冷却 12 小时 |
| **出场保护机制** | 多级执行 | Plan C 保本锁 (+1.5% 触发 / +0.2% 挂出)、硬止损 3%、移动跟踪 1.5%、止盈 8%、持仓上限 3 小时强平、当日收盘强平 (EOD) |

---

## 验证与门禁命令

所有测试与脚本均在 WSL (Ubuntu-24.04) 环境下执行：

```bash
# 1. 运行快速单测
pytest quant/tests/test_shm_gate_cache.py

# 2. 全量发布门禁 (13 道校验：语法/契约/对账/盲测/单元测试)
python quant/scripts/code_check.py --full

# 3. 生产双端对账校验
python quant/scripts/verify_ops_parity.py
```
