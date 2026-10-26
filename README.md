<div align="center">
  <img src="assets/banner.svg" width="420" alt="XNLH">

  ![Python](https://img.shields.io/badge/-Python-3776AB?logo=python&logoColor=white&style=flat-square)
  ![Rust](https://img.shields.io/badge/-Rust-000000?logo=rust&logoColor=white&style=flat-square)
  ![Go](https://img.shields.io/badge/-Go-00ADD8?logo=go&logoColor=white&style=flat-square)

  > 个人量化交易系统 —— Rust 跑实盘，Go 做运维，Python 做投研。

  [架构](#架构一览) · [规矩](#两条规矩) · [文档](#文档地图) · [协作](#协作方式) · [命令](#常用命令)
</div>

---

这是我给自己造的一套交易机器：Rust 在生产环境里跑实盘，Go 管运维和应急，Python 退到后面做因子研究和看盘。机器负责干活，人负责想清楚。

## 架构一览

三线并行，各管一摊，互不越界。

```mermaid
flowchart TB
    PY["Python 投研层 · quant/<br/>因子研究 · 选股打分 · 只读看盘"]
    GO["Go 机动管控 · xnlh-ctl<br/>部署 · 运维工具箱 · 应急管控"]
    RS["Rust 生产核心 · xnlh-real / xnlh-ops<br/>实盘撮合 · 交易风控 · 定时运维"]
    PY -->|投研沉淀| RS
    GO -->|部署与管控| RS
```

## 两条规矩

- 简单清晰可控，胜过聪明复杂。
- 一次特例，不配一条新规则。

## 文档地图与资产台账 (全仓 20 篇权威事实源)

| 序号 | 类别 | 文件路径 | 核心定位与单一事实 |
|:---:|:---|:---|:---|
| 1 | 顶层契约 | [`CLAUDE.md`](CLAUDE.md) | 全局架构宪法、任务→文件映射表、生产DB读写矩阵、风控参数硬限制 |
| 2 | 顶层契约 | [`AGENTS.md`](AGENTS.md) | Agent 执行基线、分级验证规则、仓库整洁纪律、Always/Ask First/Never 护栏 |
| 3 | 顶层契约 | [`GEMINI.md`](GEMINI.md) | 沟通三件事规范、代码工程铁律（卫语句/强类型边界/有用报错） |
| 4 | 仓库总览 | [`README.md`](README.md) | 项目定位、三线架构全景、全仓文档地图与资产台账、常用命令 |
| 5 | 多语言系统 | [`quant-go/README.md`](quant-go/README.md) | Go 外测机动运维工具集 (`xnlh-ctl`) 16 子命令参考与只读红线 |
| 6 | 多语言系统 | [`quant-rs/README.md`](quant-rs/README.md) | Rust 生产核心：`xnlh-real` 撮合引擎、`xnlh-ops` 运维、7 大核心 crate |
| 7 | 全局事实源 | [`quant/docs/STATUS.md`](quant/docs/STATUS.md) | 实盘运行状态、账户资金概况、现役选股池标的与策略监控指标 |
| 8 | 全局事实源 | [`quant/docs/TASK_BOARD.md`](quant/docs/TASK_BOARD.md) | 任务调度总看板、各工单状态（OPEN / ACTIVE / BLOCKED / DONE） |
| 9 | 全局事实源 | [`quant/docs/DECISIONS.md`](quant/docs/DECISIONS.md) | 架构与业务决策不可推翻台账、生产发布流水记录 (ADR) |
| 10 | Python 总包 | [`quant/README.md`](quant/README.md) | Python 离线投研与周二选股子系统总览与目录结构 |
| 11 | 脚本工具 | [`quant/scripts/README.md`](quant/scripts/README.md) | 现役 19 脚本职责矩阵（6 门禁判官 + 5 生产发布 + 2 回测 + 6 对照组） |
| 12 | 量化投研 | [`quant/research/README.md`](quant/research/README.md) | 离线因子研发与画像分析定位说明 |
| 13 | 量化投研 | [`quant/research/REGISTRY.md`](quant/research/REGISTRY.md) | Alpha 因子候选与淘汰登记册 |
| 14 | 选股引擎 | [`quant/universe/README.md`](quant/universe/README.md) | 选股池引擎：AssetScore v2 评分体系、双周轮换状态机与硬门禁 |
| 15 | 交易核心 | [`quant/trading/README.md`](quant/trading/README.md) | 现役共享模块、冻结参考职责与兼容导入边界 |
| 16 | 因子框架 | [`quant/trading/factors/README.md`](quant/trading/factors/README.md) | 插件化 Alpha 因子框架接口契约与开发规范 |
| 17 | 数据存储 | [`quant/data/README.md`](quant/data/README.md) | 数据存储分层、清洗契约与根目录单一事实源拓扑 |
| 18 | 回测系统 | [`quant/backtest/README.md`](quant/backtest/README.md) | SLTP 高保真回测引擎使用说明与预设冻结参数 |
| 19 | 协议接入 | [`quant/hl/README.md`](quant/hl/README.md) | Hyperliquid L1 接入封装、只读客户端与 Agent Wallet 签名 |
| 20 | 监控看板 | [`quant/dashboard/README.md`](quant/dashboard/README.md) | 作战监控看板运行规范（全局只读 `mode=ro`） |

> **规则约束**：全仓活跃文档上限 20 篇，严禁随意增生。`quant/research/` 内的研究规格、登记与报告不占名额，须在 `quant/research/README.md` 留索引，研究结束后归入 `archive/`。历史探索与退役文档一律收拢至 `archive/`。

## 协作方式

多 Agent 分支协作流：每个任务独立分支（`<harness>/<task-id>-<desc>`），提 PR 验收，`main` 为唯一发布基线，合入前须通过全部硬门禁。细则见 [`AGENTS.md`](AGENTS.md)。

## 目录结构

```
XNLH/
├── quant/          # Python 投研：因子、选股、只读看盘
│   ├── trading/    # 现役共享模块与旧导入兼容入口
│   ├── reference/  # 冻结执行参考，仅供本地审计与回归
│   └── docs/       # 业务事实源：STATUS、TASK_BOARD、DECISIONS
├── quant-rs/       # Rust 生产：xnlh-real 实盘引擎、xnlh-ops 运维
├── quant-go/       # Go 管控：xnlh-ctl 工具箱
├── archive/        # 历史沉淀：已归档文档、研报、报告与脚本
├── AGENTS.md       # Agent 执行铁律
├── CLAUDE.md       # 平台宪法
└── GEMINI.md       # 协作准则
```

## 常用命令

```bash
python quant/scripts/code_check.py          # 日常快速检查
python quant/scripts/code_check.py --full   # 13 道硬门禁，全绿才合入
```

---

<div align="center">

*Build the machine, let the machine work.*

</div>
