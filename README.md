# XNLH

> 慢工，细活 —— 一套为自己打造的模块化量化交易与投研平台。

**XNLH** 以三线架构运行：Rust 扛生产实盘，Go 做机动运维，Python 退守因子投研与看盘。各管一摊，互不越界。

## 架构一览

| 层次 | 载体 | 职责 |
|---|---|---|
| **Rust 生产核心** | `quant-rs/`（`xnlh-real`、`xnlh-ops`） | 实盘撮合、交易风控、定时运维 |
| **Go 机动管控** | `quant-go/`（`xnlh-ctl`） | 运维工具箱、代码部署、应急管控 |
| **Python 投研** | `quant/` | 因子研究、选股打分、只读看盘 |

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

## 本地门禁

```bash
python quant/scripts/code_check.py   # 13 道硬门禁，全绿才合入
```

---

*Build the machine, let the machine work.*
