# XNLH 全面整理方案（待 user 确认）

> 2026-11-08 claude 写。user：“能复用的留下来改造，不能复用的直接归档，让整套系统干净一下”。方向见 [平台远景](PLATFORM_VISION.md)。改造期间引擎保持停止，每个阶段单独提交、能单独回退。

## 现状

- 仓库 1,972 个文件，`archive/` 占 1,616 个（32 MB），在用代码约 350 个。
- 文档：`DECISIONS.md` 2,344 行、`TASK_BOARD.md` 283 行、`STATUS.md` 245 行，另有 13 份分目录 README。
- 突破策略散在：`quant/universe/`（选股）、`quant/trading/`（信号、状态、换池桥）、`quant/backtest/` 的预设和算子、`quant/hl/rotation_driver.py`、`signal_auditor.py`、Rust `signal-builder`、门禁里的参数审计、盲测、对账几项、服务器上的选股和门控定时任务、面板的信号、选股池、入场倒计时卡片。

## 去留原则

| 去向 | 判断 |
|---|---|
| 保留改造 | 任何策略都要用：交易所客户端、执行与风控核心、记账与对账、行情采集与录制、备份、告警、发布、面板框架、研究工具 |
| 归档 | 只为突破策略存在：选股、突破信号、门控、突破回测预设与参数指纹、换池、突破专用的门禁项和面板卡片 |
| 移出主干 | 历次发布的证据材料（`archive/docs` 等），打标签留在 git 历史里，主干不再带着 |

## 目标结构（顶层不改名，服务器路径 `/opt/xnlh/quant` 不变）

```
AGENTS.md CLAUDE.md GEMINI.md README.md   规则和入口
docs/          决策、状态、任务、平台远景、运维手册（从 quant/docs 移来，旧决策按月归档）
contracts/     机器可读的契约，删掉突破策略的
quant-rs/      hl-client、quant-core、telegram 保留；xnlh-real 留执行、风控、记账，策略位暂空；xnlh-ops 留体检、对账、发布用的命令
quant/
  data/        采集器、录制器、1m 同步、行情库访问
  research/    定价、数据读取、登记表；每次研究放进 studies/<日期>/
  dashboard/   面板，突破卡片换成录制器和账户状态
  ops/         发布、备份、服务器连接、门禁（从 scripts 移来）
  services/    systemd 单元和 crontab
  tests/
```

## 阶段（每个阶段：提交 → 门禁 → 合入 → 汇报）

| 阶段 | 内容 | 碰生产吗 |
|---|---|---|
| 0 | 给当前 main 打标签 `pre-restructure-20261108`，任何时候都能整体退回 | 否 |
| 1 | 服务器：停每周二选股和 07:15 门控；全宇宙小时线刷新单独保留（H1、H2 要用）；删掉已暂停的突破推送行 | **是，单独确认** |
| 2 | 代码：突破相关的 Python 和 Rust 挪进归档；引擎换成空策略位，编译、测试通过 | 否 |
| 3 | 门禁重做：留语法、契约、Python 和 Rust 测试、文档检查；去掉只对突破有意义的参数审计、盲测、回测对账 | 否 |
| 4 | 文档：三份台账只留当前和最近，旧内容按月归档；13 份 README 合并成每个顶层目录一份 | 否 |
| 5 | 目录：`quant/scripts` 拆成 `data/` 和 `ops/`；研究按日期归进 `studies/` | 否 |
| 6 | 证据材料移出主干，打标签保存 | 否 |
| 7 | 运维：体检和心跳改成看录制器、备份、面板；面板换卡片；服务器上同步部署 | **是，单独确认** |

## 修订 v2（2026-11-08，user：整套系统只为预测市场和链上服务，待 user 确认）

主干里每个文件都要能回答“它和预测市场、链上有什么关系”，答不上的归档。由此改动：

- **交易引擎 `xnlh-real` 整体归档**，不再留空策略位。它的大部分代码是突破的持仓生命周期（止损、保本、跟踪、超时、收盘强平），预测市场要的是同时维护一组限价单、管库存、到期结算，另写专门的执行器更干净。
- **拆出来留下的零件**：`hl-client`（签名、下单、WebSocket、资产编号）；`quant-core` 加上交易时段、记账、熔断思路；`telegram`；`xnlh-ops` 只留账户体检、成交、日报和发布用的命令。
- **一并归档**：`signal-builder`、`sltp-engine`、`portfolio-engine`、`backtest-cli`、`quant-pyo3`；Python 的 `quant/universe`、`quant/trading` 的突破部分、`quant/backtest`、`quant/core/rust_accel.py`；趋势跟踪和 H1、H2 这些传统量化候选（研究记录保留在 `studies/` 和登记表里）。
- **目标结构**：`docs/`（规则、决策、状态、任务、蓝图、远景）；`quant-rs/`（客户端、核心、告警、运维工具，以后加预测市场执行器）；`quant/data/`、`quant/research/`（含 `studies/`）、`quant/dashboard/`、`quant/ops/`、`quant/tests/`。
- **生产**：停用并移除 `xnlh-real` 的服务和二进制、改面板，到那一步单独确认。账户资金不动。

## 执行顺序（v2 盘点后定，2026-11-08）

- **2a 已完成**（6701f657）：交易时段和 Telegram 告警搬到 `quant/core/`，发布清单已加。
- **剩下合成一步，在一条分支上做完再合入**：Rust 归档（`xnlh-real`、`backtest-cli`、`signal-builder`、`sltp-engine`、`portfolio-engine`、`quant-pyo3`，工作区只留 `quant-core`、`hl-client`、`telegram`、`xnlh-ops`）；Python 归档（`quant/universe`、`quant/trading`、`quant/backtest`、`quant/core/rust_accel.py`、策略参数契约及其生成器、相关脚本和测试）；门禁收成语法、未定义名字、Python 测试、Rust 测试、契约生成检查、文档检查；面板后端只留账户、录制器、数据、服务、备份。分开做的话，中间为了让突破代码离开 Rust 能跑而改的东西，下一步又要删，白做。
- **新面板的卡片先问 user**，再动 `panel.js` 和模板。
- 合入 main 不等于部署；服务器上停用移除 `xnlh-real`、发布新面板，单独确认。

## 进度更新（2026-11-08 晚）

分支 `claude/T-RESTRUCTURE-2-onchain` 做完了合成的一步：Rust 工作区只留 4 个包；Python 归档选股、突破、回测和只为引擎服务的脚本；门禁收成六道；面板换成五张卡；研究按日期归进 `studies/`；README 合并到每个顶层目录一份；`CLAUDE.md` 按现状重写。剩下：

- **服务器（单独确认）**：停用并移除 `xnlh-real` 的服务和二进制；发布新面板、采集器和 1m 同步的新版本（它们引用了 `quant/core/`）；面板环境加上公开的账户地址 `XNLH_ACCOUNT_ADDRESS`。
- **`xnlh-ops` 精简**：心跳、对账、信号统计、体检里围绕旧引擎的部分，改成看录制器、备份和账户。
- **心跳和体检推送**：改完后重新打开。

## 进度（2026-11-08）

- 已完成：阶段 0（标签）、6（证据材料移出，1,973 → 361 个文件）、1（服务器定时任务）、4 的台账部分（三份台账只留当前内容，旧的在 `quant/docs/history/`）。
- 剩下的只由 Claude 做，不交给其他模型。

## 剩余阶段的细则（盘点后修订）

盘点发现 `quant/trading` 和 Rust `signal-builder` 里，突破代码和共用代码混在一起：交易时段判断 `classify_session` / `SessionType` 被采集器、1m 同步、面板、交易所客户端、引擎的收盘强平和日历共用。所以顺序改为先抽离、再归档：

1. **2a 抽离共用（Python）**：`classify_session` 及其时段表、`alert`、`db` 里共用的部分搬到 `quant/core/`；所有引用改过去；跑全部测试。服务器上的采集器和 1m 同步要同时发布新版本，否则下次单独发布会缺模块，发布时一起做。
2. **2b 抽离共用（Rust）**：`classify_session`、`SessionType`、`dedup_bars_keep_last` 从 `signal-builder` 搬进 `quant-core`；引擎和 `xnlh-ops` 改引用；`cargo test` 全过。
3. **2c 归档突破（Python）**：`quant/universe/`、`quant/trading/` 剩下的部分、`quant/backtest/` 的预设和管道算子、`quant/hl/rotation_driver.py`、`signal_auditor.py`、`check_breadth.py`、`run_modular_backtest.py`、`backtest_hl_baseline.py`、`compare_trades.py`，以及只测这些的测试。
4. **2d 归档突破（Rust）**：`signal-builder` 的突破部分、`backtest-cli`、`portfolio-engine` 的滚动回测、`xnlh-ops signals`；引擎的 `BreakoutFactor` 换成空策略（永远不出信号），`gate.rs` 的门控和 `pool.rs` 换池改为不再强制；引擎测试里用到突破的改成用测试专用的假策略。
5. **3 门禁**：和 2c、2d 同一个提交。去掉 PARAM_AUDIT、BLIND、RUST_PARITY、INTEGRATION 里只对突破有意义的部分；保留语法、契约、DATA、OPS_PARITY 里和执行有关的部分、Python 与 Rust 测试、文档检查；门禁总数和名单写进 `code_check.py` 头部。
6. **5 目录**：研究按日期进 `quant/research/studies/2026-11-08/`（这些脚本依赖已归档模块，写明“在标签 pre-restructure-20261108 下复现”）；`quant/scripts` 拆成 `data/` 和 `ops/`，systemd 单元里的模块路径同步改，和阶段 7 一起发布；13 份 README 合并成每个顶层目录一份。
7. **7 运维与面板（生产，单独确认）**：心跳和体检改成看录制器、备份、面板；面板去掉信号、选股池、入场倒计时卡片，换成录制器和账户状态；采集器、1m 同步、面板一起按新路径发布。

## 不在这次做的

- 不改服务器上的目录结构和服务名。
- 不接新策略：结果市场的执行模块等研究通过后再做。
- 不动生产账本 `trading_log.db` 的表结构。

## 风险

- 门禁里好几项检查会随突破一起消失，阶段 3 之前先确认剩下的检查仍然覆盖执行和记账。
- 目录搬家会让旧链接失效，阶段 5 用脚本统一改引用，再跑一遍文档检查。
- 任何一步出问题，退回上一个标签。
