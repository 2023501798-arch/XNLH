<div align="center">
  <img src="assets/banner.svg" width="420" alt="XNLH">

  <p><strong>XNLH</strong>：Hyperliquid 上的预测市场与链上交易系统</p>

  [工作入口](#工作入口) · [现在的方向](#现在的方向) · [目录](#目录) · [文档地图](#文档地图) · [命令](#命令)
</div>

---

## 工作入口

| 你现在想做什么 | 打开这里 |
|---|---|
| 看还没做完的工作 | [任务面板](quant/docs/TASK_BOARD.md) |
| 查看最近一次记录的运行状态 | [运行状态](quant/docs/STATUS.md) |
| 查某件事为什么这样定、谁批准的 | [决策记录](quant/docs/DECISIONS.md) |
| 看现在做什么、不做什么、何时停 | [结果市场蓝图](quant/research/PM_BLUEPRINT.md) |
| 看系统以后的样子 | [平台远景](quant/research/PLATFORM_VISION.md) |

2026-11-08 以前的突破策略、选股、回测和历次发布证据，完整保存在 git 标签 `pre-restructure-20261108`。

---

## 现在的方向

在 Hyperliquid 结果市场的价格类合约上，用永续的实时价格和自己估的波动率算出公平价，报价偏离超过成本时挂单或吃单。先录数据、再验证、再小额实盘；每一步过关才往下走。详见[蓝图](quant/research/PM_BLUEPRINT.md)。

- **Rust（`quant-rs/`）**：交易所客户端、共用核心、告警、运维工具。预测市场的执行器以后放在这里。
- **Python（`quant/`）**：链上录制器、xyz 采集器、1m K 线同步、只读面板、研究、发布和备份。
- **服务器（最近记录：2026-11-18）**：录制器、采集器、面板和相关定时任务已停用并移除；主机与环境文件事项见[任务面板](quant/docs/TASK_BOARD.md)。此处不表示实时状态。

---

## 目录

```text
XNLH/
├── quant/          Python：config、core、hl、data、dashboard、scripts、research、services、tests
├── quant-rs/       Rust：hl-client、quant-core、telegram、xnlh-ops
├── contracts/      资产编号和市场日历的单一来源，生成 Python 和 Rust 两边的表
├── archive/        历史台账、已结束方案与结题研究（分区见 archive/README.md）
├── AGENTS.md       Agent 行为边界和授权
├── CLAUDE.md       系统结构、数据读写和改动对照表
└── GEMINI.md       编码和沟通规范
```

---

## 文档地图

| 文件 | 管什么 |
|:---|:---|
| [`AGENTS.md`](AGENTS.md) | Agent 能做什么、要问什么、绝不能做什么 |
| [`CLAUDE.md`](CLAUDE.md) | 系统结构、数据读写、改哪里看哪里 |
| [`GEMINI.md`](GEMINI.md) | 编码和沟通规范 |
| [`quant/README.md`](quant/README.md) | Python 各目录和脚本 |
| [`quant-rs/README.md`](quant-rs/README.md) | Rust 各包 |
| [`quant/docs/TASK_BOARD.md`](quant/docs/TASK_BOARD.md) | 还没做完的工作 |
| [`quant/docs/STATUS.md`](quant/docs/STATUS.md) | 现在的运行状态和最近的变更 |
| [`quant/docs/DECISIONS.md`](quant/docs/DECISIONS.md) | 决策与发布记录；历史台账见 `archive/ledgers/` |
| [`quant/research/README.md`](quant/research/README.md) | 研究文件和研究纪律 |
| [`quant/research/REGISTRY.md`](quant/research/REGISTRY.md) | 试过的所有候选，含失败的 |

> 活跃文档不超过 20 篇。研究规格和结果放 `quant/research/studies/<日期>/`，不占名额。

---

## 命令

```bash
# 门禁（合入 main 前必跑）
python quant/scripts/code_check.py --full

# Python 测试
python -m pytest quant/tests -q

# Rust 测试
cd quant-rs && cargo test --workspace --offline
```
