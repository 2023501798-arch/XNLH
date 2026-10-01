<div align="center">
  <img src="assets/banner.svg" width="420" alt="XNLH — 慢工 · 细活">

  ![Python](https://img.shields.io/badge/-Python-3776AB?logo=python&logoColor=white&style=flat-square)
  ![Rust](https://img.shields.io/badge/-Rust-000000?logo=rust&logoColor=white&style=flat-square)
  ![Go](https://img.shields.io/badge/-Go-00ADD8?logo=go&logoColor=white&style=flat-square)

  > 慢工，细活 —— 一套为自己打造的模块化量化交易与投研平台。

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

## 文档地图

| 文档 | 定位 |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Agent 运行环境与执行基线铁律 |
| [`CLAUDE.md`](CLAUDE.md) | 平台全局宪法与架构总则 |
| [`GEMINI.md`](GEMINI.md) | 协作准则与沟通铁律 |
| `quant/docs/SYSTEM_MANUAL.md` | 生产运维全景手册与 SOP |
| `quant/docs/DECISIONS.md` | 架构决策流水账与故障复盘台账 |

## 协作方式

多 Agent 分支协作流：每个任务独立分支（`<harness>/<task-id>-<desc>`），提 PR 验收，`main` 为唯一发布基线，合入前须通过全部硬门禁。细则见 [`AGENTS.md`](AGENTS.md) §6。

## 目录结构

```
XNLH/
├── quant/          # Python 投研：因子、选股、只读看盘
├── quant-rs/       # Rust 生产：xnlh-real 实盘引擎、xnlh-ops 运维
├── quant-go/       # Go 管控：xnlh-ctl 工具箱
├── quant/docs/     # 台账：SYSTEM_MANUAL、DECISIONS、TASK_BOARD
├── AGENTS.md       # Agent 执行铁律
├── CLAUDE.md       # 平台宪法
└── GEMINI.md       # 协作准则
```

## 常用命令

```bash
python quant/scripts/code_check.py   # 13 道硬门禁，全绿才合入
```

---

<div align="center">

*Build the machine, let the machine work.*

</div>
