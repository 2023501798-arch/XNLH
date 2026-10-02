---
doc_id: CON-001
title: XNLH 平台全局宪法与架构总则
type: constitution
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-01T16:18:14Z
supersedes: null
related:
  - AGENTS.md
  - quant/docs/SYSTEM_MANUAL.md
  - quant/docs/STATUS.md
---

# XNLH — 模块化多资产量化交易与投研平台

> **现行生产基线**: 纯 Rust 生产双引擎 (`xnlh-real` + `xnlh-ops`) 负责云端实盘撮合与定时运维；Python 负责离线因子投研沙盒、只读监控大屏与周二选股打分；Go (`xnlh-ctl`) 负责机动运维、代码部署与应急管控。

---

## 一、三线架构与职责分工

| 层次 | 核心载体 | 进程/调度 | 职责边界 |
|---|---|---|---|
| **Rust 生产核心** | `quant-rs/` (`xnlh-real`, `xnlh-ops`) | `xnlh-real.service` (常驻)<br/>`xnlh-ops` (cron 调度) | **实盘撮合与交易风控**：每小时整点拉 K 线、Dual-Mode 1H 突破下单、保本损挂单、超时平仓；每日 07:15 面包度计算、每 5min 心跳、链上逐笔对账。 |
| **Python 分析与看盘** | `quant/` (`dashboard/`, `universe/`, `research/`) | `xnlh-dashboard.service` (端口 5002)<br/>`run_daily.py` (周二 12:15 cron) | **数据展示与选股打分**：Web 作战大屏纯只读渲染；每周二 12:15 UTC 跑全市场数据保鲜与 AssetScore v2 打分，按 14 天周期写入新标的池。 |
| **Go 机动管控** | `quant-go/` (`xnlh-ctl`) | 单静态二进制 (10.2MiB)<br/>手动按需调用 | **外部运维工具箱**：零私钥全系统秒级体检 (`check`)、跨 DEX 链上资产审计 (`account`)、数据库差分核对 (`diff`)、安全快照拉取 (`sync`) 与应急轻量面板 (`serve`)。 |

---

## 二、数据库读写权限矩阵 (经过代码全量扫描核实)

生产环境数据库位于云端单一事实源 `/opt/xnlh/data/` 与 `/opt/xnlh/quant/universe/`（WAL 模式，本地对应 `data/` 与 `quant/universe/`）：

| 数据库 | 真实路径 (云端 / 本地) | 数据表 | 写入方 (明确职责) | 只读方 | 职责与约束 |
|---|---|---|---|---|---|
| **`trading_log.db`** | `/opt/xnlh/data/`<br/>`data/` | `trades`, `equity`, `position_snapshots` | **Rust `xnlh-real` (独占)** | Python 看板、`compare_trades.py`、Go `xnlh-ctl` | 生产交易账本、实时净值流水与持仓快照。任何 Python 生产任务**绝对零写入**这些表。 |
| **`trading_log.db`** | `/opt/xnlh/data/`<br/>`data/` | `shadow_state` | **Rust `xnlh-real`**<br/>*(注: `run_daily.py` 周二镜像写入 `breadth_gate_state`; `oos_parity.py --auto` 告警去重写入 `oos_gate_last_alert`)* | Python 看板、`doctor` | 风控状态机与大盘门禁快照。 |
| **`trading_log.db`** | `/opt/xnlh/data/`<br/>`data/` | `pool_symbols` | **Python `run_daily.py`**<br/>*(注: 待 Rust rotate 完成对账后接管)* | Rust `xnlh-real`、Python 看板、`heartbeat` | 当前生效的交易资产池 (5 标的)。仅在双周换池时单事务原子覆写。 |
| **`alpha_os.db`** | `/opt/xnlh/data/`<br/>`data/` | `ohlcv_1h` (标的 K 线) | **Rust `xnlh-real`** (整点池内 5 标的)<br/>**Rust `xnlh-ops breadth`** (每日 07:15 全宇宙拉新)<br/>**Python `run_daily.py`** (周二 12:15 全宇宙拉新) | Python 看板、策略信号计算 | 驱动实盘突破信号与大盘面包度判定的行情总库。 |
| **`alpha_os.db`** | `/opt/xnlh/data/`<br/>`data/` | `breadth_gate_state` | **Rust `xnlh-ops breadth`** (每日 07:15 主写)<br/>**Python `run_daily.py`** (周二 12:15 同步判定) | Rust `xnlh-real` (开盘前读取门禁状态) | 判定 20 日线宽度并写入门禁状态。 |
| **`hyperliquid_1h.db`** | `/opt/xnlh/data/`<br/>`data/` | `ohlcv_1h` | **Python `run_daily.py`** (周二 12:15 数据保鲜) | 选股引擎、离线回测 | 交易所历史 1H K 线库。 |
| **`universe.db`** | `/opt/xnlh/quant/universe/`<br/>`quant/universe/` | `symbols`, `rolling_eval`, `context_features`, `asset_scores`, `kv`, `state_log` | **Python `run_daily.py` (独占)** | `xnlh-ops rotate` (只读对账)、看板 | 选股引擎内部状态机、历史评估与打分台账。 |

> **面板与旧模块隔离铁律**: 
> 1. `quant/dashboard/app.py` 全代码保持 0 写入；目标连接方式为 SQLite `mode=ro`。现状记录：主要查询连接启用 `PRAGMA query_only=ON`，另有 4 个仅执行 SELECT 的连接尚未设该 PRAGMA，因此实现尚未完全达到 `mode=ro` 标准；新增连接前应一并收口。systemd 限制内存 `MemoryMax=512M`。
> 2. `quant/trading/` 中的历史 Python 实盘引擎及其写入模块（如 `engine.py`、`drawdown_monitor.py`、`shadow_exchange.py`）保持冻结，禁止作为 Python 交易进程在生产复活。**生产依赖例外：** 周二生产任务 `quant.universe.run_daily` 当前会调用 `quant/trading/state.py`，仅按 key 更新 `trading_log.db.shadow_state` 中的 `breadth_gate_state` 镜像；该模块不可按“废弃代码”删除、移动或改动其契约，除非先迁移生产调用并完成核验。云端生产交易仍只由 Rust `xnlh-real` 执行。

---

## 三、资金安全与风控客观事实

### 1. 资金权限边界
- **Master 钱包**: 资金离线冷存，**不在云端存放私钥**。
- **Agent 临时钱包**: 云端仅注入授权的 Agent 私钥。**无提现/转账权限**，消除了直接盗币风险；但持有开平仓权限，为防止恶意对倒或穿仓，依赖下方硬编码风控限制。

### 1a. Agent 操作生产的硬规则 (2026-10-01 用户定稿, 优先级高于任何任务进度)

> **任何 `sudo`、生产服务器上的写操作 (部署/重启/改文件/改 systemd 与 crontab)、凭据文件的读写，必须先逐条说明内容并等用户明确同意；没有明确同意不得执行。**
>
> **"先说一句再动手"不满足本条 —— 必须是"等用户明确同意"。**
>
> 只读取证 (`systemctl status` / `journalctl` / `tail` 日志 / 读代码与本地文档) 不受此限；但读**生产数据库**仍须单独取得同意，且必须走 `.backup` 副本、不得直连主库 (原因见 `T-OPS-22`: 本地 `data/` 是陈旧快照，曾致"09-29 假回撤"误判)。

**背景 (为何写进宪法而不是靠自觉)**: 2026-09-30 面板加固过程中，agent 连续执行了 `sudo cp` 覆盖生产 `app.py` 与 systemd unit、`sudo systemctl restart xnlh-dashboard` 等数步，用户看到的是**结果**而非逐步确认。agent 持有 admin SSH key + `sudo NOPASSWD`，无任何技术限制。用户 2026-10-01 决定暂不收紧权限 (见 `T-SEC-01`)，故以本硬规则把约束落到 agent 每次都会读取的文件里 —— **零成本，但不依赖自觉**。触发条件 (加资金前 / 长时间无人看管前 / 规模或杠杆数量级变化) 见 `TASK_BOARD.md` 的 `T-SEC-01`。

### 1b. Multi-Agent & Harness Identity Baseline / 多Agent身份与分支铁律

> ⚠ **部署权归口 (2026-10-02 追加, 与 `AGENTS.md` §7.3 同义, 两处必须同步阅读)**: **只有 `omp` 拥有生产部署权**; 其他 harness 不得部署或重启任何服务。每次部署必须取得**用户明确批准**, 并记录四要素: 来源 commit 哈希 / `git diff <commit> -- 相关文件` 为空 / `binary sha256` / 批准人与时刻。风控路径 (`xnlh-real/src/{engine,breaker,gate}.rs`、`hl-client`、下单与仓位路径) 合入 `main` 前需用户确认。并行 harness 各用独立 `git worktree`, 不得共用 `/mnt/d/XNLH`。本条的 `GEMINI.md` 镜像待补 (2026-10-02 时有未提交修改, 未触碰)。

1. **Harness 身份自认**: 任何 Agent/Harness 开展工作前必须自认唯一标识符（当前注册：`agy` Antigravity / `codex` Codex / `dsh` DeepSeek / `muse` Muse / `omp` OpenHands / `mimo` Mimo，新 Agent 统一用全小写英文代号）。
2. **分支隔离与命名**: 严禁直接在 `main` 上开发或直推 `main`。所有任务必须在 `<harness>/<task-id>-<desc>` 分支开展（例：`muse/T-OPS-23-closure`，`dsh/T-FIX-18-logic`，`agy/T-OPS-20-test-isolation`）。严禁跨 Harness 篡改或强推他人分支。
3. **主干门禁与生产锚定**: `main` 为唯一受保护发布基线。分支提 PR 或本地合入前，必须在 WSL 跑通 13 道硬门禁（`code_check.py`）；生产部署二进制严格基于 `main` 分支已验证的 commit SHA，严禁从未合入的特性分支直接部署上线。

### 2. 现役风控参数与硬限制 (`quant-rs/bins/xnlh-real/src/config.rs` & `breaker.rs`)
- **单标的仓位硬顶**: `WEIGHT_PER_ASSET = 0.20`（单笔保证金分配为总资金的 20%，在 2.0x 杠杆下名义敞口上限为 40%，5 仓严格等权打满 200% 名义杠杆）。
- **累计最大回撤熔断**: `MAX_DRAWDOWN_LIMIT = 0.10`（高位回撤 ≥10% 自动熔断停机，写入 `shadow_state` 并推 Telegram 告警）。
- **单日亏损熔断**: `DAILY_LOSS_LIMIT = 0.05`（单日亏损 ≥5% 自动熔断停机）。
- **连续亏损熔断**: `CONSECUTIVE_LOSS_LIMIT = 6`（连续亏损 6 笔自动熔断停机）。
- **熔断冷却期**: `COOLDOWN_HOURS = 12`（熔断后强制冷却 12 小时方可重置）。
- **战术出场控制**:
  - 交易所保本损 Trigger 挂单（Plan C：浮盈 +1.5% 触发，挂在成本价 +0.2% 缓冲处）；
  - 固定硬止损 3%（`FIXED_SL = 0.03`）；
  - 动态跟踪止损 1.5%（`TRAILING_SL = 0.015`）；
  - 止盈 8%（`TAKE_PROFIT = 0.08`）；
  - 最大持仓时间 3 小时（`MAX_HOLD_HOURS = 3`，超时市价强平）；
  - 当日收盘强平（`EOD`，杜绝休市隔夜跳空风险）。

---

## 四、资产池选拔机制与轮换接管安排

1. **打分模型**: AssetScore v2 三维复合打分（长期趋势 40% + 近期健康度 35% 带 T-74 小样本豁免 + 波动率/ATR 25%）。
2. **轮换周期**: 依托七态慢速状态机，**以 14 天（双周）为实际生效换防周期**。每周二 12:15 UTC 触发打分，未满 14 天仅保鲜不换池。
3. **2026-09-29 轮换接管过渡策略**:
   - **crontab 现状核查**: 生产环境目前**只有一条**轮换任务（`15 12 * * 2 cd /opt/xnlh && .venv/bin/python -m quant.universe.run_daily`），Rust `xnlh-ops rotate` 未上 cron，不存在双写竞争。
   - **12:15 UTC 换池执行**: 继续由成熟稳定的 **Python `run_daily.py` 兜底执行**换池写入（预期将 ARM 换为 ORCL），绝不在开盘前火线换枪。
   - **跑前自动备份**: 云端每日 03:00 UTC 自动快照 `trading_log.db` 与 `universe.db`；换池前可再次确认当前 `pool_symbols` 状态。
   - **12:35 ~ 13:00 UTC 窗口**: 空仓平静期，通过 `deploy_rust_binary.py` 部署包含 `cb7a52f`（带 `--write` 与平仓安全 guard）的最新 Rust 二进制。
   - **双轨 Dry-Run 校验**: 运行 `/opt/xnlh/bin/xnlh-ops rotate --full` 比对 Top 5 结果，对账无误后择日通过 `deploy.py --install-cron` 正式切换调度，切换后再更新本文档写权限矩阵。

---

## 五、导航地图与上下文速查

### 1. 核心规范文档导航

| 文档 | 作用与定位 |
|---|---|
| `AGENTS.md` | WSL 原生执行铁律、环境配置与核心量化准则 (CON-002) |
| `quant/docs/SYSTEM_MANUAL.md` | 生产运维全景手册、服务管理、故障排查与 SOP |
| `quant/docs/DECISIONS.md` | 架构决策流水账 (DEC-xxx) 与故障复盘台账 |
| `quant/docs/RUST_ENGINE_CONTRACT.md` | Rust 生产引擎架构与执行契约 (RUST-CONTRACT-001) |
| `quant/docs/GO_OPS_CONTRACT.md` | Go 外部运维工具架构与红线契约 (GO-CONTRACT-001) |
| `quant/docs/STATUS.md` | 生产基线现行状态快照 (STA-001) |

### 2. 上下文地图 (改什么看哪些文件)

```text
改交易参数 → quant/trading/strategy_config.py + presets.py (双端哈希同步) → SYSTEM_MANUAL.md
改策略因子 → quant/trading/factors/ (继承 BaseFactor 并注册) → quant-rs/crates/signal-builder/
大盘门禁   → quant/scripts/check_breadth.py (Python原型) ↔ quant-rs/bins/xnlh-ops/ (07:15 生产写)
回测对账   → quant/scripts/compare_trades.py (实盘vs回测) | compare_rust_py.py (双引擎物理对账)
改看板     → quant/dashboard/app.py → terminal_v6.html / panel.js (必须 mode=ro，禁改库)
生产部署   → quant/scripts/deploy.py (Python/配置) | deploy_rust_binary.py (Rust 二进制)
```

---

## 六、标准化常用命令 (禁止手搓临时脚本)

所有本地命令必须在 **WSL (Ubuntu-24.04)** 下执行：

```bash
# 1. 全系统一键健康体检 (14 项全绿标准: 本地门禁/云端服务/时效/代码MD5)
python quant/scripts/healthcheck.py --quick

# 2. 本地全量代码规范与测试门禁 (13 道门禁全通)
python quant/scripts/code_check.py

# 3. 实盘与回测逐笔同源对账
python quant/scripts/compare_trades.py --limit 15

# 4. 链上全 DEX 持仓与挂单逐笔对账 (纯只读)
python quant/scripts/audit_hl_account.py

# 5. 代码与配置部署上云 (仅更新 Python 文件与静态资源，不重建实盘引擎)
python quant/scripts/deploy.py --no-restart-real

# 6. Rust 生产二进制编译与部署上云 (带备份/冒烟/回退保护)
python quant/scripts/deploy_rust_binary.py

# 7. 本地与云端数据库状态差分核对 (Go 单静态工具)
quant-go/bin/xnlh-ctl diff
```

---

## 七、开发铁律与禁止事项

1. **禁止跳过验证直接上线策略**：回测 → Shadow 观察 → 实盘，严禁未经回测直接写进生产。
2. **禁止事后拟合加过滤器**：任何针对历史走势临时起意的过滤条件，必须先过 14 天无前视滚动回测检验，证伪严禁上线。
3. **禁止在工作区复活已弃用模块**：历史废弃代码已移出工作树封存于 Git 历史，严禁重新导入。
4. **禁止在 Windows PowerShell / CMD 直接跑 Python/测试脚本**：必须经由 `wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && <cmd>"`。
5. **禁止私钥或敏感配置硬编码入库**：私钥仅存放在 `.env` 并受 `.gitignore` 保护，只读审计脚本一律使用公钥地址。
6. **部署必须先本地后云端**：严禁在云端服务器直接 `git pull` 或手动改动生产代码；必须本地测试通过后通过标准部署脚本同步。
7. **分支基点必须显式声明**：新建分支一律先 `git fetch origin`，再 `git checkout -b <harness>/<task-id>-<desc> origin/main`；禁止裸 `git checkout -b` 从当前分支岔出。提 PR 前 `git log --oneline origin/main..<branch>` 自查，独有提交必须全是自己的（2026-10-02 `omp` 分支误带 agy 提交 `9c452f5` 事故教训）。
