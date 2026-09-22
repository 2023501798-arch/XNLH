---
doc_id: AUD-001
title: 对账脚本覆盖完整性扫描 (T-AUDIT-1) — Python 对账工具 vs Rust xnlh-ops 覆盖矩阵
type: log
status: active
owner: quant-team
created_utc: 2026-09-22T14:09:00Z
updated_utc: 2026-09-22T14:09:00Z
supersedes: null
related:
  - TASK_BOARD.md
  - quant-rs/README.md
---

# AUD-001 — 对账脚本覆盖完整性扫描 (T-AUDIT-1)

> 任务来源: `TASK_BOARD.md` 待办 `T-AUDIT-1`（MAP-001 §7.4 未扫描边界）。
> 方法: **纯只读**。枚举 `quant/scripts/` 全部脚本与 `xnlh-ops` 全部子命令，按域
> 映射「Python 侧工具 ↔ Rust 侧对应」，对每个候选缺口在 `quant-rs/` 内 grep 取证。
> 本报告只登记事实与证据，不改任何生产代码、不碰 `quant/research/`。

## 一、基准枚举（实测，2026-09-22 14:09 UTC）

- `quant/scripts/*.py` = **31 个**（`CLAUDE.md` 目录树写的「34 个」是陈旧计数，未随之更新）。
- `xnlh-ops` = **17 个子命令**：`breadth / heartbeat / reconcile / rotate / cancel-all /
  doctor / report / fills / signals / preflight / smoke-order / signal-parity /
  features / score / evaluate / sltp-parity / refresh`（`quant-rs/bins/xnlh-ops/src/main.rs`
  `enum Commands`）。
- Rust 工作区二进制 = 6 个：`xnlh-real / xnlh-ops / backtest-cli / rolling-cli /
  portfolio-cli / hl-sync`。

复现命令（实测输出见括号；rg 14.1.0，显式路径+`-g` glob 可靠，`.gitignore` 自动排除
`target/`；**不要用无路径的 rg 从仓库根递归**，本机实测会漏文件）：

```bash
ls quant/scripts/*.py | wc -l                                    # 31
rg -n "enum Commands" quant-rs/bins/xnlh-ops/src/main.rs         # 子命令定义入口 (17)
ls quant-rs/bins/*/src/main.rs                                   # 6 个二进制
```

## 二、覆盖矩阵（按域）

判定列：`✓` Rust 有对应实现；`△` 部分对应（口径/边界不同，注明）；`✗` **Rust 缺**（见第三节）；`—` 不纳入（一次性/归档/演练/DevOps，理由见第四节）。

| # | Python 脚本 | 域 | Python 侧职能 | Rust 侧对应 | 判定 |
|:---|:---|:---|:---|:---|:---:|
| 1 | `compare_rust_py.py` | 信号 | 双引擎逐笔同源判官 | `backtest-cli` + `xnlh-ops signal-parity`（Rust 导出序列，Python 判官） | ✓ |
| 2 | `compare_rolling_rust_py.py` | 信号 | 滚动选股闭环双引擎对账 | `rolling-cli` + `portfolio-engine/rolling.rs` | ✓ |
| 3 | `compare_equity_curves.py` | 信号 | 逐 bar 权益三序列对账 (T-65) | `backtest-cli --equity-out`（T-65 新增导出） | ✓ |
| 4 | `test_monday_signal_order.py` | 信号 | 周一信号→下单全链模拟 (08-24) | `xnlh-ops smoke-order`（常态化上位替代：主网 post-only 空放冒烟） | △ |
| 5 | `verify_ops_parity.py` | 账本 | Python/Rust ops 四域 100% 对账门禁 | `xnlh-ops breadth --json/--dump-series`（被调用方） | ✓ |
| 6 | `oos_parity.py` | 门禁 | 实盘 vs 回测反事实，30 笔预注册门禁 | 无 | ✗ G3 |
| 7 | `risk_envelope_sim.py` | 出场 | 连亏熔断/MDD/日亏历史推演 (08-23) | 无（研究豁免层，风险包络现由引擎 `breaker.rs` 实盘执行） | — |
| 8 | `shadow_breakout.py` | 出场 | 离线 Shadow 双轨账本 runner | 无（`shadow_ledger.db` 未启用即未生成，SYSTEM_MANUAL §六；实盘信号由引擎直驱） | — |
| 9 | `compare_trades.py` | 账本 | 实盘 vs 回测孪生逐笔对账 | `fills`（链上 userFills↔账本）+ `reconcile`（链上↔账本）覆盖**链上↔账本**，不覆盖**实盘↔回测口径** | ✗ G2 |
| 10 | `fresh_start_audit.py` | 账本 | 开闸前闸门点名审计 (08-24 P0) | `doctor` 第 5 项（熔断/快照新鲜度）+ `preflight` 覆盖主要面 | — |
| 11 | `audit_hl_account.py` | 链上核验 | 链上净值/保证金/持仓/挂单只读审计 | `doctor`（持仓跟踪/SL 归属/孤儿单/熔断交叉比对） | ✓ |
| 12 | `audit_hl_liquidity.py` | 链上核验 | L2 三道硬门禁审计（spread≤20bps / top5 depth≥$2k / $1k 滑点≤0.15%，T-03） | 无 | ✗ G1 |
| 13 | `check_breadth.py` | 门禁 | 面包度门禁人工复判 | `xnlh-ops breadth`（契约级同源：`breadth.rs` 头注「契约来源 check_breadth.py」） | ✓ |
| 14 | `verify_universe_gates.py` | 选池 | AssetScore v2 四道门禁（Exp30D/PF30D/DecayTrend/Volume%）核验 | `universe-engine` score 阶段 `GateReject` + gated 明细，但**判据集不同**（Bars/ZeroVol/ATR/NonPositivePrice）；Rust 选股非生产（DEC-20260919-03） | △ |
| 15 | `backfill_hl_history.py` | 数据 | 历史 K 线批量回填（割接前一次性） | `xnlh-ops refresh`（全宇宙增量拉新，日常化上位替代） | △ |
| 16 | `sync_market_data.py` | 数据 | L2 采集 rsync+1min 聚合（研究数据底座） | 无（采集/聚合属研究豁免层，非对账） | — |
| 17 | `market_collector.py` | 数据 | 云端在役 L2 采集服务（WS/REST 双引擎） | 无（注意：这是当前**唯一 Python 常驻生产服务**，见观察 O2） | — |
| 18 | `split_databases.py` | 数据 | 币安/HL 分库（09-14/15 一次性完成） | 无需（一次性运维动作） | — |
| 19 | `_server_migrate.py` | 数据 | 时间戳格式迁移（一次性，服务器端执行） | 无需 | — |
| 20 | `init_trading_db.py` | 数据 | 割接时纯净账本初始化（一次性） | 无需 | — |
| 21 | `healthcheck.py` | 部署 | 云端 SSH 全系统体检（服务/池/数据/MD5） | `preflight` 覆盖本地 8 项；SSH/MD5 属 Python DevOps 层，Rust 设计上不做 | — |
| 22 | `deploy.py` | 部署 | Python 侧增量部署 + cron 管理 | 无（DevOps Python 层，设计如此） | — |
| 23 | `deploy_rust_binary.py` | 部署 | Rust 二进制热替换（脏树拒绝+重建+回滚） | 无（DevOps Python 层，设计如此） | — |
| 24 | `code_check.py` | 门禁 | 十一道聚合门禁（BLIND/DATA/SYNTAX/F821/PARAM_AUDIT/TESTS/CONTRACT/INTEGRAT/RUST_PARITY/OPS_PARITY/RUST_CONTRACT） | `cargo test` + C-09 启动断言 + 本仓 `rust_contract_audit.py`（Python 审 Rust 的元工具，交叉设计） | △ |
| 25 | `param_audit.py` | 门禁 | Python 侧参数一致性 + 跨端 50 项审计 | C-09 参数哈希 fail-closed 启动断言（Rust 侧对应） | ✓ |
| 26 | `rust_contract_audit.py` | 门禁 | RUST_ENGINE_CONTRACT 10 条静态审计（ERROR 阻断） | 元工具（审 Rust 的 Python 工具，设计如此） | — |
| 27 | `testnet_rehearsal_hl.py` | 演练 | 割接前 testnet 全生命周期演练 | `smoke-order` 承接下单链路验证；完整生命周期演练无常态对应（一次性） | △ |
| 28 | `hl_setup_agent.py` | 演练 | Agent 钱包生成/授权辅助 | 无需（一次性工具） | — |
| 29 | `backtest_hl_baseline.py` | 回测 | HL 真实数据官方基准回测 | `backtest-cli` 为引擎本体；判官在 Python | △ |
| 30 | `backtest_perf_snapshot.py` | 回测 | 当前口径双版本业绩快照（STATUS 复现入口） | 无（业务口径报告，双引擎互证由 #2 承担） | — |
| 31 | `verify_integration.py` | 选池/信号 | 选股↔交易 Python 全链集成验证（A 选股/B 数据/C 信号/D 执行/E 状态，code_check 第 8 门） | `cargo test` 工作区 110 项 + `signal-parity`/`sltp-parity`（Rust 侧自检与同源导出；不同质：本工具验 Python 蓝本链路） | △ |

> 计数说明：31 行 = `ls quant/scripts/*.py` 枚举的 31 个脚本，逐一入表无遗漏。

**自查**：`ls quant/scripts/*.py` 逐文件名与本矩阵脚本列比对，31/31 命中
（比对时间 2026-09-22 14:09 UTC；漏一个都对不起这份表格的存在意义）。

## 三、Rust 缺清单（缺口登记）

### G1 — L2 流动性门禁审计无 Rust 对应（链上核验域）

- Python 侧: `audit_hl_liquidity.py`（T-03，三道硬门禁：spread ≤ 20bps / top5 depth ≥ $2,000 /
  $1,000 滑点 ≤ 0.15%，输出 `hl_liquid_whitelist.json`）。
- Rust 侧 grep 证据（`rg`，实测命中数见括号）：
  - `rg -ni 'spread|depth|slip_pct' quant-rs -g '*.rs'` → **4 命中，无一为 L2 盘口语义**：
    `breadth.rs:36` 的 `B_DEEP` 常量（面包度条件③的"depth"纯属同名）、`main.rs:457` 其打印行、
    `universe-engine/src/lib.rs:502-503` 单测合成 bar 的 `spread`（测试数据构造）；
  - `rg -n 'hl_liquid_whitelist' quant` → **7 命中全部为写方/分发方/引用方**
    （`audit_hl_liquidity.py` 写 ×2、`deploy.py` 分发、`research/…/hl_depth_capacity.py`
    注释声明不写它、本报告与 TASK_BOARD 引用），`rg -n 'hl_liquid_whitelist' quant-rs`
    → **0 命中**。**Rust 引擎与 Python 引擎均无任何读取方**。
- 结论: Liquidity Gate 在生产链路上**无自动执行点**——它是割接前一次性审计产物，
  白名单落盘后无人消费。OPEN-3 门禁描述（STATUS.md Gates and Guards）与现状存在口径差。
- 处置建议: 登记 P3 观察项；若要常态化，须在 `xnlh-real` 入场前新增 L2 检查（设计变更，
  单独立项，遵守 QPS 纪律——先算调用量再改 API 调用数）。

### G2 — 实盘 vs 回测孪生逐笔对账无 Rust 对应（账本对账域）

- Python 侧: `compare_trades.py`（拉云端 `trading_log.db` + 本地 SLTPEngine 同窗回放，逐笔对齐）。
- Rust 侧: `fills` 与 `reconcile` 覆盖的是**链上 userFills ↔ 本地账本**闭合；
  `rolling-cli`/`backtest-cli` 是离线回测，无「拉实盘账本自动回放孪生」的工具。
- 证据: `rg -ni 'compare_trades|live.?twin' quant-rs -g '*.rs'` → **1 命中且为注释**：
  `xnlh-ops/src/main.rs:533`「子模块 3: 对账清单 (Reconcile) — 与 compare_trades.py / reconcile
  同源」。**注释与实现范围存在表述差**：注释暗示 reconcile 覆盖 compare_trades 职能，
  但 reconcile 实现（`reconcile.rs`）是**链上持仓/挂单 ↔ 本地账本**归属核对，
  不含「拉实盘账本 + 回放孪生引擎逐笔对齐」——后者只有 Python 侧有。
  建议后续把该注释措辞收窄为「链上↔账本对账」，避免误导（已登记，未改代码）。
- 结论: 「实盘是否还在按回测假设工作」这一问，Rust 侧无工具回答。与板面 #11
  （WAIT-SAMPLE，等 1-2 周样本）同源。
- 处置建议: 样本充足后与 #11 合并立项（P2）；当前 Python 工具可继续用（它读云端库，
  本地跑，不构成生产依赖）。

### G3 — OOS 反事实门禁无 Rust 对应（门禁域）

- Python 侧: `oos_parity.py`（预注册 GO/STOP 判据，30 笔后评估；cron 模式可推 Telegram）。
- 证据: `rg -ni 'oos|counterfactual' quant-rs -g '*.rs'` → **1 命中为噪声**：
  `crates/sltp-engine/src/lib.rs:1069` 单测函数名 `test_never_loosens`（子串巧合），无实现。
- 结论: 缺口确认；但该工具本身 status = blocked（样本不足，#11 同源）。
- 处置建议: 与 G2/#11 合并为「实盘-回测漂移监控」单项，样本门槛达成后立项。

## 四、不纳入清单及理由

一次性/归档类（任务已完成或无常态需求）: `split_databases.py`（09-15 已执行完）、
`_server_migrate.py`（一次性）、`init_trading_db.py`（割接一次性）、
`hl_setup_agent.py`（钱包开通一次性）、`testnet_rehearsal_hl.py`（割接前演练，
下单链路已由 `smoke-order` 常态化承接）。

研究豁免层（`quant/research` 边界外但属研究数据/方法，非生产对账）:
`sync_market_data.py`、`market_collector.py`（采集与聚合）、`risk_envelope_sim.py`
（风险包络推演，实盘由 `breaker.rs` 执行）、`shadow_breakout.py`（shadow 账本未启用）、
`backtest_perf_snapshot.py`（业务口径报告）。

DevOps Python 层（设计如此，Rust 不涉 SSH）: `healthcheck.py`、`deploy.py`、
`deploy_rust_binary.py`；元工具: `rust_contract_audit.py`（Python 审 Rust，交叉设计）；
`code_check.py` 为聚合器（其门禁被审计对象本身已有 Rust 对应或原生实现）。

## 五、顺带观察（不属缺口，登记备查）

- **O1**: `code_check.py` 头部自述「聚合十道检查」，实际已 11 道（`RUST_CONTRACT` 于
  `ca6feb1` 接入，line 126-128）——头部注释陈旧一行，未改（本次只读）。
- **O2**: `market_collector.py` 是当前唯一 Python 常驻生产服务（`deploy.py` FILES 在列）。
  与「生产撮合纯 Rust」不冲突（采集属数据层），但 SYSTEM_MANUAL §二未标注其豁免地位，
  建议后续文档轮次注明。
- **O3**: `verify_universe_gates.py` 与 Rust `universe-engine` 门禁判据集不同（已在
  DEC-20260919-03 记载），本矩阵仅登记差异事实，不构成行动项。
- **O4**: `CLAUDE.md` 目录树「scripts: 34 个」→ 实际 31（本地清理 39→34 之后的又一轮
  清理未同步文档），建议下次文档轮次顺手改。

## 六、验收标准（本报告的复现与核验方式）

1. 枚举可复现: `ls quant/scripts/*.py | wc -l` = 31；`rg -n "enum Commands"
   quant-rs/bins/xnlh-ops/src/main.rs` 列出 17 子命令；`ls quant-rs/bins/*/src/main.rs` = 6。
2. 三条缺口各有可复跑 rg 证据命令（第三节各行，均已附带实测命中数与命中行号）：
   - G1: `rg -ni 'spread|depth|slip_pct' quant-rs -g '*.rs'` = 4 命中且全非 L2 语义；
     `rg -n 'hl_liquid_whitelist' quant-rs` = 0（零消费方）；
   - G2: `rg -ni 'compare_trades|live.?twin' quant-rs -g '*.rs'` = 1 命中且为注释非实现；
   - G3: `rg -ni 'oos|counterfactual' quant-rs -g '*.rs'` = 1 命中且为单测函数名噪声。
   任一命令在 `quant-rs/` 跑出**非注释的真实实现**即推翻该条缺口。
3. 不纳入清单中每个脚本的理由以文件头 docstring 为依据（本次已逐个读头部取证，
   2026-09-22）。
4. 本报告为 `type: log`（AUD-001），登记于 INDEX.md；结论同步 `TASK_BOARD.md`
   T-AUDIT-1 条目（[x] + 结论 + 本路径）。
5. rg 使用纪律: 显式路径 + `-g '*.rs'`；无路径根递归本机实测不可靠（漏文件）。

## 七、结论

- 31 个 Python 脚本全部入表：**✓ Rust 有对应 7 个、△ 部分对应 7 个、— 不纳入 14 个、
  ✗ 真缺口 3 条**。
- 三条缺口：G1（L2 流动性审计，附白名单零消费方洞见）、G2（实盘↔回测孪生对账）、
  G3（OOS 反事实门禁）。G2/G3 同源于 #11 样本不足，合并跟踪；G1 为独立设计议题（P3）。
- **无阻塞项**——生产链路现有 Rust 覆盖（fills/reconcile/doctor/breadth/C-09/parity）
  已闭合资金路径对账；本清单缺口均属观测/研究增强域。

---
*扫描执行: 只读（Read/Glob/Grep + git log），未执行任何写操作，未触碰 quant/research/
与生产代码。证据命令均在 WSL (Ubuntu-24.04) 与仓库根目录可复现。*
