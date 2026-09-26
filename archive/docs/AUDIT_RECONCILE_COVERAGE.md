---
doc_id: AUD-001
title: 对账脚本覆盖完整性扫描 (T-AUDIT-1) + 后续审计记录（样本盘点 / Go 第三方验收）
type: log
status: archived
owner: quant-team
created_utc: 2026-09-22T14:09:00Z
updated_utc: 2026-09-23T10:45:00Z
supersedes: null
related:
  - TASK_BOARD.md
  - GO_OPS_CONTRACT.md
  - quant-rs/README.md
---

# AUD-001 — 对账脚本覆盖完整性扫描与后续审计记录

> **原始任务**: `TASK_BOARD.md` 待办 `T-AUDIT-1`（MAP-001 §7.4 未扫描边界）。
> **方法**: **纯只读**。枚举 `quant/scripts/` 全部脚本与 `xnlh-ops` 全部子命令，按域
> 映射「Python 侧工具 ↔ Rust 侧对应 ↔ Go 侧对应」，对每个候选缺口在 `quant-rs/` 与
> `quant-go/` 内 grep 取证。本报告只登记事实与证据，不改任何生产代码、不碰
> `quant/research/`。
> **记录沿革**:
> 记录一（2026-09-22）：T-AUDIT-1 覆盖扫描（cf57470 提交）
> 记录二（2026-09-23）：#11 实盘样本量盘点（云端只读）
> 记录三（2026-09-23）：quant-go 第三方独立验收（只读 + 门禁复跑）
> 记录四（2026-09-23）：T-OPS-04 `xnlh-ctl deploy` 独立复验（66244ad 之后由并行会话交付）

## 记录一 · 覆盖矩阵（2026-09-22 首扫，2026-09-23 刷新）

### 一、基准枚举（2026-09-23 10:45 UTC 实测）

- `quant/scripts/*.py` = **29 个活跃 + 2 个已归档**（`archive/split_databases.py`、
  `archive/test_monday_signal_order.py`，2026-09-23 由并行会话移入，与记录一「不纳入」
  判定一致；矩阵合计仍 31 行，被归档两行标注）。`CLAUDE.md` 计数已于同日对齐
  （原写 34 已修正）。
- `xnlh-ops` = **17 个子命令**（`quant-rs/bins/xnlh-ops/src/main.rs` `enum Commands`）。
- `xnlh-ctl`（Go）= **5 个已交付命令**（`check` / `account` / `probe` / `trades` /
  `deploy`——T-OPS-04 于 `205a919` 交付并经记录四独立复验）+ **4 个在册待办**
  （`liquidity` T-OPS-02 / `diff` T-OPS-03 / `serve` T-OPS-05 / `rotate` T-OPS-06）。
- Rust 工作区二进制 = 6 个：`xnlh-real / xnlh-ops / backtest-cli / rolling-cli /
  portfolio-cli / hl-sync`。

复现命令（实测输出见括号；rg 14.1.0，**必须显式路径**+`-g` glob，无路径根递归本机
实测漏文件；`target/` 被 .gitignore 自动排除）：

```bash
ls quant/scripts/*.py | wc -l                                    # 29 (活跃)
ls quant/scripts/archive/*.py | wc -l                            # 2  (归档)
rg -n "enum Commands" quant-rs/bins/xnlh-ops/src/main.rs         # 17 子命令
find quant-go -name '*.go' -not -path '*/bin/*' | wc -l          # 11 个 Go 源文件 (含 deploy_test.go)
```

### 二、覆盖矩阵（按域，三列对照）

判定列：`✓` Rust 有对应实现；`△` 部分对应（口径/边界不同）；`✗` **缺口**（见第三节）；
`—` 不纳入（一次性/归档/演练/DevOps）；`档` 已归档。

| # | Python 脚本 | 域 | Python 侧职能 | Rust 侧对应 | Go `xnlh-ctl` | 判定 |
|:---|:---|:---|:---|:---|:---|:---:|
| 1 | `compare_rust_py.py` | 信号 | 双引擎逐笔同源判官 | `backtest-cli` + `signal-parity` | — (契约: 判官留 Python) | ✓ |
| 2 | `compare_rolling_rust_py.py` | 信号 | 滚动选股闭环双引擎对账 | `rolling-cli` | — (同上) | ✓ |
| 3 | `compare_equity_curves.py` | 信号 | 逐 bar 权益三序列对账 | `backtest-cli --equity-out` | — (同上) | ✓ |
| 4 | `archive/test_monday_signal_order.py` | 信号 | 周一信号→下单全链模拟 (08-24) | `smoke-order` (常态化上位替代) | — | 档 |
| 5 | `verify_ops_parity.py` | 账本 | Python/Rust ops 四域 100% 对账门禁 | `breadth --json/--dump-series` | — (判官留 Python) | ✓ |
| 6 | `oos_parity.py` | 门禁 | 实盘 vs 回测反事实，30 笔预注册门禁 | 无 | — | ✗ G3 |
| 7 | `risk_envelope_sim.py` | 出场 | 连亏熔断/MDD/日亏历史推演 | 无（研究豁免；实盘由 `breaker.rs` 执行） | — | — |
| 8 | `shadow_breakout.py` | 出场 | 离线 Shadow 双轨账本 runner | 无（`shadow_ledger.db` 未启用） | — | — |
| 9 | `compare_trades.py` | 账本 | 实盘 vs 回测孪生逐笔对账 | `fills`/`reconcile`（仅链上↔账本） | `trades`（**读取侧已接管**；孪生回放仍 Python） | ✗ G2 |
| 10 | `fresh_start_audit.py` | 账本 | 开闸前闸门点名审计 (08-24 P0) | `doctor`/`preflight` 覆盖主要面 | `probe` 部分覆盖 | — |
| 11 | `audit_hl_account.py` | 链上核验 | 链上净值/保证金/持仓/挂单只读审计 | `doctor`（持仓/SL/孤儿单交叉） | `account`（零私钥全 11 DEX，已交付） | ✓ |
| 12 | `audit_hl_liquidity.py` | 链上核验 | L2 三道硬门禁审计（T-03） | 无 | `liquidity`（**T-OPS-02 承接中**，todo） | ✗ G1* |
| 13 | `check_breadth.py` | 门禁 | 面包度门禁人工复判 | `breadth`（契约级同源） | — | ✓ |
| 14 | `verify_universe_gates.py` | 选池 | AssetScore v2 四道门禁核验 | `universe-engine` score（判据集不同，非生产） | `rotate`（T-OPS-06 todo，含数据管线移植） | △ |
| 15 | `backfill_hl_history.py` | 数据 | 历史 K 线批量回填（割接前一次性） | `refresh`（日常化上位替代） | — | △ |
| 16 | `sync_market_data.py` | 数据 | L2 采集 rsync+1min 聚合 | 无（研究豁免聚合） | — | — |
| 17 | `market_collector.py` | 数据 | 云端在役 L2 采集服务 | 无（唯一 Python 常驻生产服务，见 O2） | — | — |
| 18 | `archive/split_databases.py` | 数据 | 币安/HL 分库（一次性完成） | 无需 | — | 档 |
| 19 | `_server_migrate.py` | 数据 | 时间戳格式迁移（一次性） | 无需 | — | — |
| 20 | `init_trading_db.py` | 数据 | 割接时纯净账本初始化（一次性） | 无需 | — | — |
| 21 | `healthcheck.py` | 部署 | 云端 SSH 全系统体检 | `preflight` 覆盖本地 8 项 | `check`（本地 DB/断路器/新鲜度段） | △ |
| 22 | `deploy.py` | 部署 | Python 侧增量部署 + cron 管理 | 无 | `deploy`（**205a919 已交付**，计划级对账 0 差异；真实发布未首跑） | △ |
| 23 | `deploy_rust_binary.py` | 部署 | Rust 二进制热替换 | 无（DevOps 层） | — | — |
| 24 | `code_check.py` | 门禁 | 聚合门禁（现 12 道） | cargo test + C-09 + 契约审计 | **GO 门禁已接入（第 12 道）** | △ |
| 25 | `param_audit.py` | 门禁 | Python 侧参数一致性 + 跨端 50 项 | C-09 启动断言 | — (判官留 Python) | ✓ |
| 26 | `rust_contract_audit.py` | 门禁 | RUST_ENGINE_CONTRACT 静态审计 | 元工具（审 Rust 的 Python 工具） | — | — |
| 27 | `testnet_rehearsal_hl.py` | 演练 | 割接前 testnet 全生命周期演练 | `smoke-order` 承接下单链路 | — | △ |
| 28 | `hl_setup_agent.py` | 演练 | Agent 钱包生成/授权辅助 | 无需（一次性） | — | — |
| 29 | `backtest_hl_baseline.py` | 回测 | HL 真实数据官方基准回测 | `backtest-cli` 为引擎本体 | — (回测不归 Go) | △ |
| 30 | `backtest_perf_snapshot.py` | 回测 | 当前口径双版本业绩快照 | 无（业务口径报告） | — | — |
| 31 | `verify_integration.py` | 选池/信号 | Python 全链集成验证（第 8 门） | cargo test 110 项 | — | △ |

> \* G1 在记录一为「Rust 缺」；2026-09-23 Go 层立项 T-OPS-02 正式承接，缺口状态
> 改为「承接中」（Python 工具与白名单零消费方事实不变，见第三节）。
> 计数：**✓7 / △8 / —11 / 档2 = 31**（29 活跃 + 2 归档），与 `ls` 枚举逐一比对无遗漏。

### 三、缺口清单（记录一结论 + 2026-09-23 状态更新）

**G1 — L2 流动性门禁审计（链上核验域）→ 状态：T-OPS-02 承接中**

- Python 侧: `audit_hl_liquidity.py`（spread ≤20bps / top5 depth ≥$2k / $1k 滑点 ≤0.15%，
  输出 `hl_liquid_whitelist.json`）。
- Rust 侧（记录一证据，实测）：`rg -ni 'spread|depth|slip_pct' quant-rs -g '*.rs'` →
  4 命中全非 L2 语义（`breadth.rs` B_DEEP 常量、`universe-engine` 单测合成 bar）；
  `rg -n 'hl_liquid_whitelist' quant-rs` → 0；`rg -n 'hl_liquid_whitelist' quant` →
  7 命中全为写方/分发方/引用方，**零消费方**。
- 更新（2026-09-23）：TASK_BOARD 2026-09-23 轮次 `T-OPS-02` 明确「替代零消费方工具
  `quant/scripts/audit_hl_liquidity.py`」，Go `xnlh-ctl liquidity` 立项（todo）。
  迁移完成前 Gap 事实维持。

**G2 — 实盘 vs 回测孪生逐笔对账（账本对账域）→ 状态：未解锁（样本不足），读取侧已被 Go 部分接管**

- Python 侧: `compare_trades.py`；Rust `fills`/`reconcile` 只覆盖链上↔账本。
- 证据：`rg -ni 'compare_trades|live.?twin' quant-rs -g '*.rs'` → 1 命中且为注释
  （`main.rs:533` 自称与 compare_trades.py 同源，实现范围仅为链上↔账本，注释与实现
  有表述差——已登记，未改代码）。
- 更新：Go `xnlh-ctl trades`（已交付）接管**平仓表读取与指标汇总**；孪生回放
  （回测引擎反事实）按契约仍留 Python。样本进度见记录二（7/30）。

**G3 — OOS 反事实门禁（门禁域）→ 状态：未解锁（样本不足，同 #11）**

- 证据：`rg -ni 'oos|counterfactual' quant-rs -g '*.rs'` → 1 命中为单测函数名噪声
  （`test_never_loosens`）；`quant-go` 同样 0 实现（设计使然：判官留 Python）。

### 四、不纳入清单及理由

一次性/归档类: `archive/split_databases.py`（09-15 已执行完，09-23 归档）、
`archive/test_monday_signal_order.py`（下单链路已由 `smoke-order` 常态化，09-23 归档）、
`_server_migrate.py`、`init_trading_db.py`、`hl_setup_agent.py`、
`testnet_rehearsal_hl.py`（割接前演练，下单链路已被 smoke-order 承接）。

研究豁免层: `sync_market_data.py`、`market_collector.py`（采集/聚合）、
`risk_envelope_sim.py`、`shadow_breakout.py`（未启用）、`backtest_perf_snapshot.py`
（业务口径报告）。

DevOps Python 层（设计如此）: `healthcheck.py`、`deploy.py`、`deploy_rust_binary.py`；
元工具: `rust_contract_audit.py`；聚合器: `code_check.py`（其门禁对象已有 Rust/Go 对应）。

### 五、顺带观察

- **O1**（已更新）: `code_check.py` 头部自述「聚合十道检查」——记录一发现时实际 11 道，
  现已 **12 道**（并行会话在途加入 GO 门禁；其提交后头部陈旧差距进一步拉大，
  属对方在途改动，未代改）。
- **O2**: `market_collector.py` 仍是唯一 Python 常驻生产服务（`deploy.py` FILES 在列），
  三线终态要求清退，归 T-OPS-08。
- **O3**: `verify_universe_gates.py` 与 Rust `universe-engine` 门禁判据集不同
  （DEC-20260919-03 已记载）；Go `rotate`（T-OPS-06）明令照搬 Python 门槛制。
- **O4**（已关闭）: `CLAUDE.md` 目录树「scripts 34」→ 已于 2026-09-23 修正为
  「29 + archive/ 2）。
- **O5**（部分关闭）: `code_check` GO 门禁的 `go test ./...` 半边原为空转（5 包全
  `[no test files]`）；T-OPS-04 补了 `deploy_test.go`，`pkg/ops` 已有真实测试并通过，
  但 `config/db/hyperliquid/cmd` 4 包仍零测试——绿色仍属半空转，见记录四。

---

## 记录二 · #11 实盘样本量盘点（2026-09-23，云端只读）

- **方法**: 经 `ssh xnlh-aliyun`（别名自带代理）以 `mode=ro` URI 只读打开
  `/opt/xnlh/data/trading_log.db`，临时脚本落 `/tmp` 用完即删；未触碰任何其他资源。
- **口径**: 观察期自 2026-09-21 00:00 UTC 起（T-75 观察期开启）。窗口
  2026-09-21 00:00 → 09-23 10:40 UTC（≈2.4 个自然日）。

| 指标 | 值 |
|:---|:---|
| 观察期内已平仓样本 | **7 笔**（entry=7, closed=7，无在途） |
| 分日 | 09-21: 5 笔（+8.1523）/ 09-22: 1 笔（+0.3721）/ 09-23: 1 笔（−0.2378） |
| 方向 | LONG 5 / SHORT 2（做空恢复后已有 2 个空头样本） |
| 出场类型 | timeout 5 / eod 1 / **breakeven 1**（保本锁已有实证样本） |
| 观察期内净盈亏 | **+8.2866 USDC**（含费） |
| signals EXECUTED（同窗） | 7 条（与 trades 7 笔 1:1，信号链路口径一致） |
| 最新权益 | 799.08824（09-23 10:40 UTC，空仓） |

**与 #11 / G2 / G3 解锁条件对照**：

- `oos_parity.py` 预注册门禁 = **30 笔** → 当前 7 笔，**差 23 笔**；
- 板面 #11 口径 =「跑满一两周」→ 时间窗才 2.4 天；
- 当前节奏 ≈ 2.9 笔/日（受 Breadth Gate ON 期与休市日压制），线性外推 30 笔约需
  **8 个交易日，预计 10-01 前后**达标；
- **G2（compare_trades 逐笔孪生）现在技术上就能跑**（工具不要求 30 笔），但 7 笔的
  统计功效不足以支撑结论——建议 09-29 轮换后再跑一次作为中检；
- **独立交叉验证**: 09-23 KORU SHORT −0.2378 与 STATUS 2026-09-23「做空恢复后首个
  完整空头循环闭合 −0.238 USDC」逐位吻合；权益 799.08824 与 T-OPS-01 声称
  「$799.09」吻合（governance 账实一致）。

---

## 记录三 · quant-go 第三方独立验收（2026-09-23，只读 + 门禁复跑）

- **对象**: `quant-go/` 工作区版本（尚未提交，`git status` = `??`；以在途文件为验收
  对象，随并行会话提交态变化需复验）。对照 `quant/docs/GO_OPS_CONTRACT.md`
  （GO-CONTRACT-001）四大红线 + 第 12 道门禁。
- **方法**: 全量阅读 9 个 Go 源文件 + rg 敏感模式 + 实际复跑 vet/test/build
  （go1.22.2，`GOTOOLCHAIN=local`）。

| 红线 | 判定 | 证据 |
|:---|:---:|:---|
| 1. 绝对只读 (`mode=ro`) | **PASS** | 全仓唯一 `sql.Open` 位于 `pkg/db/trading_log.go:56`，DSN `file:%s?mode=ro`；`check/probe/trades` 三个消费方全部经 `OpenReadOnly`；`rg -i 'INSERT|UPDATE|DELETE|CREATE TABLE|DROP|ALTER' quant-go` → **0 命中** |
| 2. 零私钥 | **PASS** | `rg -i 'private.?key|PRIVATE_KEY|signTx|signL1Action|eth_account' quant-go -g '*.go'` → **0 命中**；`account` 仅需公钥地址（`HL_MASTER_ADDRESS`/`--account`）；链上端点仅 `clearinghouseState`/`spotClearinghouseState`/`frontendOpenOrders`（Info 只读） |
| 3. T-25 现货兜底 | **PASS** | `pkg/hyperliquid/client.go:305-345`：主 DEX `accountValue <= 0` → 查 `spotClearinghouseState` → USDC `total` 入 `accVal`、`total-hold` 入可提取（下限 0）、`BalanceSource` 标记来源；**无 Σ per-dex 累加**（跨 DEX 仅遍历持仓/挂单，不平衡求和），与契约逐条吻合；与 T-OPS-01 声称「$799.09」及记录二实测 799.08824 三方一致 |
| 4. 退出码约定 | **PASS** | `cmd/xnlh-ctl/main.go`：无参/未知子命令/flag 解析失败/配置加载失败/运行错误 → `os.Exit(1)`；`check` 命令 CRIT+`--strict` → 1，否则 0（`pkg/ops/check.go:185-196`） |
| 第 12 道门禁复跑 | vet ✓ / test ⚠ / build ✓ | `go vet ./...` 无输出（干净）；`go test ./...` → **5 个包全部 `[no test files]`，空转**（退出 0 不构成测试证据）；`go build -o bin/xnlh-ctl ./cmd/xnlh-ctl` → 成功，单静态二进制 **13,706,233 B（~13.1MiB）**，与契约 ~15MB 一致；依赖 `modernc.org/sqlite v1.33.1` 纯 Go 无 CGO ✓，`go.mod` 锁定 `go 1.22` ✓ |

**验收结论**：四条红线 **全部通过**，契约符合性无保留。保留意见一条：Go 侧
（当时）零单元测试，`code_check` GO 门禁的 test 半边是空转——「12/12 PASS」中属于 Go 的
那一项只证明了能编译、无静态问题，不证明行为正确；当前真实护栏是 Strangler 对账
纪律（T-OPS-01 的「现货兜底逐比特吻合」即其兑现）。该保留意见已由 T-OPS-04 部分
兑现（deploy_test.go 交付，见记录四）。
另注：`trades` 命令 usage 自称「替代 compare_trades.py」——仅读取侧
成立（见 G2），孪生判官按契约留 Python，措辞建议后续收窄。

---

## 记录四 · T-OPS-04 `xnlh-ctl deploy` 独立复验（2026-09-23）

- **对象**: `205a919`（并行会话交付，验收时**尚未推送**，ahead 1）。方法：只读
  复跑 + 代码走查，未对任何生产服务器发起操作。

| 复验项 | 判定 | 独立证据（亲手复跑/阅读，非引用交付方声明） |
|:---|:---:|:---|
| 提交面卫生 | **PASS** | `git show --stat 205a919` = 6 文件（deploy.go 735 行 / deploy_test.go 117 行 / main.go / paths.go / GO_OPS_CONTRACT.md / TASK_BOARD.md），无 research 夹带；`.env` 未被跟踪且命中 `.gitignore:2`（交付方中途自觉暂存区移除，正确）；`quant-go/bin/` 未入跟踪 |
| 计划级对账（交付方头条声明） | **PASS** | 亲手复跑：`python deploy.py --dry-run` vs `xnlh-ctl deploy --dry-run` 各 85 行，`diff` 0 差异，双方 MD5 均 `3e979ee660bcc415b4511387a0294b8a` |
| 断链拦截 | **PASS** | `deploy.go:568-580`：清单文件本地缺失 → `[MISSING]` + 退出码 1 |
| 脏树拒绝 | **PASS** | `deploy.go:284` 拒绝 + `:596` `return 6`；`--allow-dirty` 显式放行在 `:265` |
| 代理穿透 | **PASS** | `deploy.go:68-69` 双端口候选（7897/10808）+ `:335-349` 探测 + 全失败 `return 2`（与契约 §4 新退出码一致）；`scp -O` 在 `:377` 有码有注释 |
| MD5 fail-closed | **PASS** | `deploy.go:626-679`：重启服务前批量比对远端/本地 MD5，不匹配即中止不重启 |
| dry-run 无副作用 | **PASS** | `deploy.go:589` `(dry-run, 未执行)` 早退，无远端交互 |
| 契约同步 | **PASS** | GO_OPS_CONTRACT.md 新增 §4 退出码 1/2/6 与 §5 发布断链四红线，与代码逐条对得上 |
| Go 测试 | **△** | `go test ./...`：`pkg/ops` 由 `[no test files]` 变 `ok`（deploy_test.go）；其余 4 包仍零测试——记录三保留意见**部分关闭** |

**复验结论**：**T-OPS-04 通过独立验收**；交付方头条声明（计划级逐比特 0 差异）经独立
复现为真，护栏四要素全部落在代码而非注释。**保留意见**：① 真实发布路径（非 dry-run）
从未对生产首跑，写链路真实行为仍属未验证领域，首次真实 `deploy` 应按 RUN-003 同规格
盯防；② Go 测试覆盖仍偏科（ops 有、4 包无），GO 门禁 test 半边只是不再全空；
③ `205a919` 尚未推送远端，推送节奏需主力会话确认。

---

## 六、验收标准（本报告的复现与核验方式）

1. 枚举：`ls quant/scripts/*.py | wc -l` = 29；`ls quant/scripts/archive/*.py | wc -l` = 2；
   `rg -n "enum Commands" quant-rs/bins/xnlh-ops/src/main.rs` = 17。
2. 三条缺口证据命令均可复跑（第三节），任一在 `quant-rs/` 或 `quant-go/` 跑出
   非注释真实实现即推翻该条。
3. 记录二样本数：经 `ssh xnlh-aliyun` 只读查询 `/opt/xnlh/data/trading_log.db`
   `trades` 表（`mode=ro`），观察期 closed=7；可用 STATUS 里程碑交叉验证。
4. 记录三门禁复跑：`cd quant-go && GOTOOLCHAIN=local go vet ./... && go test ./...
   && go build -o bin/xnlh-ctl ./cmd/xnlh-ctl`（go1.22.2；`go test` 预期输出
   no test files）。
5. rg 纪律：显式路径 + `-g` glob；无路径根递归本机实测不可靠。

## 七、结论与维护说明

- 记录一结论（2026-09-22）：31 脚本入表，真缺口 3 条，无阻塞项。下游已兑现：
  2 个「不纳入」脚本完成物理归档（记录一判定 → 09-23 执行）、G1 获 T-OPS-02 立项承接。
- 记录二结论（2026-09-23）：观察期 7/30 笔，差 23 笔；G2 可低功效预跑，G3/#11
  预计 10-01 前后达标。
- 记录三结论（2026-09-23）：quant-go 四红线 PASS；Go 测试零覆盖致第 12 门禁
  半空转，已列保留意见。
- 记录四结论（2026-09-23）：T-OPS-04 `xnlh-ctl deploy` **独立验收通过**——计划级
  对账亲手复现 0 差异（MD5 `3e979ee6…`）、四护栏落码、脏树 exit 6/代理 exit 2/断链
  exit 1 齐全；保留：真实发布未首跑、测试覆盖偏科、`205a919` 未推送。
- 维护触发点：T-OPS-02/05/06 交付时更新 Go 列；首次真实 `xnlh-ctl deploy` 上线后
  补一次写链路验证；#11 达标（~10-01）时重跑记录二并考虑 G2 正式对账；
  T-OPS-08 云端 Python 清退完成后本报告可归档退役。

---
*三次记录均为只读 + 文档操作，未碰生产代码与 `quant/research/`。证据命令在
WSL (Ubuntu-24.04) 仓库根目录可复现。*
