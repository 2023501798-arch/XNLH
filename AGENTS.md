---
doc_id: CON-002
title: XNLH Agent 运行环境与执行基线铁律
type: constitution
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-02T00:50:00Z
supersedes: null
related:
  - CLAUDE.md
---

# XNLH Agent Operation Guidelines

> **CRITICAL ENVIRONMENT RULE / 环境铁律**:
> All commands, tests, backtests, and python scripts for this project **MUST be executed in WSL (Ubuntu-24.04)**.
> **DO NOT** execute Linux scripts directly in Windows PowerShell / CMD.

### 1. Working Directory Mapping
- Windows: `D:\XNLH`
- WSL: `/mnt/d/XNLH` (Physical files are 100% synchronized in real-time)

### 2. Command Execution Standard
When executing terminal commands from Windows host:
```bash
wsl -d Ubuntu-24.04 bash -lc "<command>"
```
> ⚠ **2026-09-21 实测更正**：本节旧版给出的 `wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "<cmd>"`
> 形式在本机**直接失败**（`Wsl/ERROR_PATH_NOT_FOUND`，退出码 127，表现为"找不到 python"）。
> 该发行版默认 cwd 已是 `/mnt/d/XNLH`，**省略 `--cd`** 即可；需要绝对路径时在命令内 `cd` 或写全路径。
> 另两条实测事实：venv 解释器 = `/home/man_shan_ji/xnlh-venv/bin/python`（在 PATH 内）；
> WSL 原生错误信息是 **UTF-16**，经 Git Bash 管道会得到 NUL 字节，加 `| tr -d '\0'` 才可读。
> 需要显式指定工作目录时统一写 `bash -lc "cd /mnt/d/XNLH && <cmd>"`。

### 3. Python Environment
- Python Virtualenv: `~/xnlh-venv` in WSL
- `python`, `pytest`, `pip` are in global `PATH`.

### 4. Core Quantitative Rules
1. **Timezone**: System-wide timezone is **UTC ONLY**.
2. **Signal Parity**: Backtest and live logic MUST remain behaviorally identical around the current signal function `build_breakout_opening_signal`; Rust/Python parity is verified by the dedicated comparison scripts (the former `build_dual_mode_opening_signal` name is obsolete).
3. **Process Lock**: Live execution code MUST acquire process lock (`flock`) on the first line.
4. **Persistence**: All critical states (capital, positions, peak prices) MUST be persisted to SQLite immediately after change.
5. **Deployment**: Complete and verify locally before deployment. Use `python quant/scripts/deploy_rust_binary.py` for Rust production binaries; `deploy.py` is not the Rust binary deployment path.
6. **Production Runtime Boundary**: Live trading execution runs exclusively in compiled Rust `xnlh-real`; migrated operations run through `xnlh-ops`. As of 2026-09-29, Tuesday universe selection/rotation still runs through the existing production `quant.universe.run_daily` cron; Rust cron takeover remains blocked on T-OPS-07 (Rust seven-state transition parity). Preserve that dependency until a separately verified cutover. Do not launch a Python live trading engine in production.

### 5. Standardized Operation Commands (禁止手搓临时脚本)
- **Rust 生产运维全套命令 (`xnlh-ops`)**:
  ```bash
  # 面包度每日增量拉新与判定落库 (07:15 UTC; 2026-09-22 由 12:15 错峰, 见 SYSTEM_MANUAL §4.4-2)
  quant-rs/target/release/xnlh-ops breadth --refresh --write
  # 系统心跳与健康度三级监控 (每 5 分钟)
  quant-rs/target/release/xnlh-ops heartbeat
  # 链上持仓与挂单逐笔对账
  quant-rs/target/release/xnlh-ops reconcile
  # 14 天资产池慢速轮换 (全流程 5 步: refresh → evaluate → score → features → rotate + 写池)
  # rotate 写入前置：T-OPS-07 七态状态机迁移并完成双轨对账；在此之前不得切换生产 cron
  quant-rs/target/release/xnlh-ops rotate --full --write
  ```
- **Hyperliquid 官方生产基准回测 (HL 真实数据 + 费率 + 面包度门禁 + Plan C)**:
  ```bash
  python quant/scripts/backtest_hl_baseline.py
  ```
  基线结果: **+21.21% ($500 -> $606.04)** (真实 HL 1H 行情、HL 0.0086% 费率、Plan C 保本损、8% 止盈、Breadth Gate 拦截，138 笔，MDD -8.62%).
- **币安历史基准滚动回测 (无保本损旧基准)**:
  ```bash
  python -m quant.universe.rolling_backtest --mode v2 --pool 5 --days 14
  ```
  基线结果: **+9.07% ($500 -> $545.34)** (全自动、零前视、含8月崩盘期压力测试).
- **实盘 vs 回测逐笔同源对账单**:
  ```bash
  python quant/scripts/compare_trades.py --limit 15
  ```
- **Python vs Rust 双引擎物理同源对账**:
  ```bash
  python quant/scripts/compare_rust_py.py
  ```
- **四道硬门禁全景实证核验**:
  ```bash
  python quant/scripts/verify_universe_gates.py
  ```
- **全系统一键体检门禁**:
  ```bash
  python quant/scripts/code_check.py
  python quant/scripts/healthcheck.py
  ```

### 6. Multi-Agent & Harness Identity Baseline / 多Agent身份与分支铁律
1. **Harness 身份自认**: 任何 Agent 开展工作前必须自认唯一标识符（当前注册：`agy` Antigravity / `codex` Codex / `dsh` DeepSeek / `muse` Muse / `omp` OpenHands / `mimo` Mimo，新 Agent 统一用全小写英文代号）。
2. **分支隔离与命名**: 严禁直接在 `main` 上开发或直推 `main`。所有任务必须在 `<harness>/<task-id>-<desc>` 分支开展（例：`muse/T-OPS-23-closure`，`agy/T-OPS-20-test-isolation`）。严禁跨 Harness 篡改或强推他人分支。
3. **主干门禁与生产锚定**: `main` 为唯一受保护发布基线。分支提 PR 或本地合入前，必须在 WSL 跑通 13 道硬门禁（`code_check.py`）；生产部署二进制严格基于 `main` 分支已验证的 commit SHA，严禁从未合入的特性分支直接部署上线。
4. **建分支必须显式指定基点**: 一律先 `git fetch origin`，再用 `git checkout -b <harness>/<task-id>-<desc> origin/main` 创建分支。裸 `git checkout -b <branch>` 会从**当前所在分支**岔出——若当时停留在别人的特性分支上，会把对方未合入的提交夹带进自己的分支（2026-10-02 实测事故：`omp/T-DOC-03-panel-id-dedup` 误带 agy 的 `9c452f5`，靠 `git log --oneline main..omp/...` 发现后删除重建）。
5. **提 PR 前自查基点**: `git log --oneline origin/main..<branch>`，独有提交必须全部属于自己；一旦发现别人的提交，立即删除重建，不得将错就错提 PR。
6. **worktree 建完必须补 gitignored 资产与编译产物, 否则门禁假红**: `git worktree add` 只恢复被跟踪的文件, `data/*.db`、`quant/universe/universe.db` 与 `quant-rs/target/` 都**不在**版本库内。不补就跑 `code_check.py`, 会 FAIL 掉 `BLIND` / `DATA` / `INTEGRATION` / `RUST_PARITY` / `OPS_PARITY` 五项 (`no such table: asset_scores`、`alpha_os.db 0 字节`、`xnlh-ops binary not found`) — 那是环境缺失, **不是回归**, 但极易被误判成回归从而回滚正确代码 (2026-10-02 T-DOC-07 实证: 同一份纯文档改动, 未补资产 8/13, 补齐后 13/13)。
   - 固定四步: ① `ln -sfn /mnt/d/XNLH/data/<name>.db <wt>/data/<name>.db` (对 `alpha_os.db` / `hyperliquid_1h.db` 等, 以及 `quant/universe/universe.db`); ② 若 `<wt>/data/trading_log.db` 是残留实体文件而非软链, 改为软链 (磁盘残留可能只有 13 张表, 缺 `position_snapshots`/`pool_symbols`); ③ `cargo build --release --bin xnlh-real --bin xnlh-ops --bin backtest-cli`; ④ 复跑 `code_check.py` 必须 13/13 才算环境就绪。
   - 另注: WSL `/mnt/d` 上直接 SQLite 读 `alpha_os.db` 会报 `disk I/O error` (见 `T-OPS-20`), 拷到 `/tmp` 才正常 — 这也是 `verify_live_universe_parity.py` 尚未接门禁的原因之一。

### 7. Agent 日常工作流铁律 (2026-10-02 用户定稿, 从 T-DB-01 部署事故与多 agent 踩踏现场提炼)

1. **Commit message 必须写"为什么", 不只写"是什么"**: 半年后回看, `Merge remote-tracking branch 'origin/X' into main` 这种系统默认信息无法回答"当时解决了什么冲突、为什么这样解"。格式: `<type>(<scope>): <做了什么> — <为什么/代价>`. 合并提交必须写明冲突内容与取舍依据, 不得留默认信息。(`18f6ae8` 是反例: 只留下 `resolve AGENTS.md §6 conflict`, 冲突实质已不可考。)

2. **部署前记下生产正在跑的 SHA, 回退时不用翻垃圾堆**: 每次部署前先记录**当前生产**的 `binary sha256` + **来源 commit** (二元组), 与部署后新值一起写入 `TASK_BOARD.md` 状态锚点。`deploy_rust_binary.py` 已自动留 `.bak-<sha>` 备份, 但"该回退到哪个 sha"仍依赖人事先记下。

3. **只有 `omp` 一个 harness 拥有生产部署权**: 其他 harness (`agy` / `muse` / `codex` / `dsh` / `mimo`) **不得部署**, 不得在服务器上写入或重启任何服务。这不是信任问题, 是**避免两个 agent 在无协调的情况下先后替换生产二进制** —— 2026-10-01~02 已发生一次 (omp 15:48 UTC 部署 `7bad98f3` 后, agy 19:52 UTC 部署 `cbd76bd8`, omp 无任何告警通道), 与"改了没提交"同源但后果更大: 前者丢一个补丁, 后者让生产跑着无人审批过的二进制。
   - **每次部署必须取得用户明确批准**, 且部署记录四要素齐全: ① 来源 commit 哈希; ② `git diff <commit> -- 相关文件` 为空 (干净树证明); ③ `binary sha256`; ④ 批准人与部署时刻。
   - **硬约束 (2026-10-03 用户定稿)**: 凡涉及替换生产二进制 (含部署与回滚), **必须在执行 `sudo mv` 替换之前**, 把**前基线** (`peak_equity` / kill switch / `consecutive_losses` / capital / equity 节拍与最近时间戳 / gate 状态 / 当前运行 binary sha256) 与**回滚命令** (含 `.bak-*` 命名与原子替换写法) 一并贴给用户**并转 Sonnet 确认**; 收到明确的"**执行**"指令后才可替换。替代方案 (只是"先说一句") 不满足本条。
   - **免等待判定 (2026-10-03 用户定稿, 防硬约束被误泛化)**: 上述硬约束**只覆盖"替换生产二进制"**。其余改动 — 纯文档 (`TASK_BOARD.md` / `DECISIONS.md` / `SYSTEM_MANUAL.md` / `INDEX.md` / `README`)、工单与状态翻牌、测试 (含只改 `#[cfg(test)]`)、Go 工具 — **跑通 `code_check.py` 13/13 后直接提交并合入 main, 汇报一声即可, 禁止逐次停下来等确认**。
     - 依据: 本条上文已明文"风控路径合入 main 前需用户确认…**其余 (文档/测试/Go 工具) 走 §6.3 的 code_check 13 道门禁即可**"; `GEMINI.md` 工程要求第 7 条同样要求变更聚焦、单一职责。等待 only 适用于不可逆的生产写入。
     - 反面实例 (2026-10-02/03): `T-DOC-08`~`T-DOC-13` 六个纯文档/工单提交逐次停下来等一句"合", 把本可异步流转的文档维护变成六轮阻塞往返 — 属**过度防卫**, 不是谨慎。
     - **例外 (2026-10-03 用户定稿, 防免等待被扩大滥用)**:
       1. **规则文件不适用免等待, 但可攒批 (2026-10-03 拟定; ⚠ 待用户确认 — 见下"机械判定")**: 对 `AGENTS.md` / `CLAUDE.md` / `GEMINI.md` 的任何修改 — 包括新增、删改、以及"放宽权限"性质的调整 — **不能走免等待直接合入**; 需用户过目 (这三份决定每个 agent 能做什么, 改它们等于改自己的授权范围)。
          - **放宽权限的修改** (新增免等待范围、削弱既有约束、放宽部署/写生产权限) **必须单独、即时提出确认**, 不得混在批次里;
          - **其余** (纯措辞修正、补充"为什么"的事实、收紧约束) **可攒在一起, 每天最多问用户一次**, 在固定汇报点一并给出 diff 摘要与合入请求;
          - 依据: `1ae3741` 修改的正是 `AGENTS.md` 本身却走了免等待, 属自扩权限 — 这是立本条的原因; 其后 `T-DOC-14`/`T-DOC-15` 逐次单独确认虽合规但造成多余往返, 故追加攒批机制。
          - ⚠ **本条自身即待用户确认 (T-DOC-16 自指问题, 由 dsh 验收指出)**: `26280c4` 把例外 1 从"任何规则文件修改都必须先取得用户确认"改为"非放宽类可攒批、每天最多问一次" — **这削弱了例外 1 原本的约束**, 按其自身定义属放宽权限, 本应单独即时提出确认, 而不该由执行者自行归类后合入。与 `1ae3741` 同型 (改变审批规则的提交由执行者自己判断归类并放行)。**在用户明确确认前, 本条应按原措辞执行: 规则文件的任何修改都先取得用户确认。**
          - **机械判定 (2026-10-03 dsh 建议, 避免依赖执行者自行判断)**:
            - **凡修改 §7.3, 或修改规则文件审批流程本身的提交, 一律单独确认** (不得攒批、不得自行合入);
            - **diff 中删除或弱化"必须 / 须 / 禁止 / 不得 / 需用户确认"等字眼, 或新增"免 / 可直接 / 无需 / 可攒批"等字眼的, 一律按放宽权限处理** — 命中即需单独确认, 与执行者的主观归类无关;
            - 该判定为**字面规则**, 不要求理解意图; 宁可误报为放宽权限 (多问一次), 不可漏报 (自行放行)。
       2. **会写生产服务器 / 对公网开放端口的 Go 工具不适用免等待**: `xnlh-ctl` 的 `deploy` / `sync` / `diff`(快照写入) 等会写生产服务器的子命令, 以及 `serve` (可对公网监听的灾备面板, `T-OPS-25` 收过其绑定与鉴权) — 这些即使只是 Go 侧改动也**须先取得用户确认**。纯只读 / 纯本地构建类 Go 改动 (如 `check` 内部逻辑、单测) 仍适用免等待。
       3. **声称"只改测试"必须附 diff 证明**: 若提交主张"只动 `#[cfg(test)]` / tests 目录", 必须在该提交的说明里附 `git diff` 证据, 证明确实只落在测试块或 tests 目录内、不含非测试代码行。`breaker.rs` 这类风控文件的测试与实现同文件, 自称不足为凭。(先例: `T-TEST-02` 就是这么做的 — `git diff` 仅 4 行目录名构造。)
       4. **目录搬迁与重构不适用免等待**: Python / Rust / Go 的目录级搬迁、模块拆分、import 路径重写 (如 `T-OPS-18` 的 `quant` 退役代码入 `legacy/` 与 `hl/__init__.py` 拆分) — 会被生产进程加载, 属行为变更, **须先出计划 (含 `T-OPS-23` 的 import 闭包重算) 并取得用户确认**。
     - 例外与免等待的关系: 免等待是**默认** (13/13 后直接合), 例外是**否决** (命中任一条即回到需确认)。判不准时按需确认处理。   - **风控路径合入 `main` 前需用户确认**: `xnlh-real/src/{engine,breaker,gate}.rs`、`hl-client`、下单与仓位路径。其余 (文档/测试/Go 工具) 走 §6.3 的 `code_check` 13 道门禁即可。
   - **并行 harness 各用独立 `git worktree`**, 不得共用同一工作树 (`/mnt/d/XNLH`) —— 共用一个树时, "改了没提交"与"误带他人提交"两类事故都会发生。
   - 若需真正拦住而非依赖自觉: 收走其他 harness 的 SSH key 与 `sudo NOPASSWD` (见 `T-SEC-01`, 用户当前决定推迟; 再次触发时应重新评估)。

4. **TASK_BOARD.md 状态当天更新, 不得口头传递**: 多 agent 时代"谁在干什么"不能靠对话记忆。开工改状态 (`open` → `in_progress`, 注明 harness 与分支), 收工改状态 (`done` 或移交项)。2026-10-02 现场: omp 因看不见 agy 正在起草提案, 差点把 agy 的提交夹带合入 —— 根因是状态不可见, 不是恶意。

5. **门禁是"门", 单测是"网", 二者不可互替**: `code_check.py` 13 道全绿只证明没撞已知红线。对"错一次就真亏钱"的代码 —— 信号函数 (`build_breakout_opening_signal` / `signal-builder`)、熔断逻辑 (`breaker.rs`)、仓位与下单路径 —— 必须有**行为级单测**罩着 (边界值、状态迁移、失败注入)。现状: `breaker.rs` 20 项覆盖充分; `signal-builder` 已由 3 项增至 5 项且已有测试直接调 `build_breakout_opening_signal`, 覆盖是否够由 `T-TEST-01` 核验。

6. **每天收工前 push, 哪怕只是分支**: `D:\XNLH` 工作树里未推送的内容, 硬盘一挂即真丢失。分支本身就是异地备份 —— 这也是 `§6` 分支隔离的附带收益, 不构成"必须合入 main"的压力。

7. **不知道就说不知道, 未验证不得写成事实**: 汇报中区分"已验证"与"推断"。`T-DB-01` 两次部署均声称"退避已改 45 秒", 但第一次实际携带 1 小时 (改动未提交), 直到 `git show <commit> | grep` 才证伪 —— 事后补的证据链比事前的一句断言值钱。

8. **生产二进制变更必须在 `DECISIONS.md` 建档** (2026-10-03 用户定调, 以 `DEC-20261003-01` 为界):

- **规则**: 自 `DEC-20261003-01` 起, **凡替换生产二进制的变更 — 含部署与回滚** (即走 §7.3 四要素的, 以及把 `.bak-*` 重新 `mv` 回 `/opt/xnlh/bin/xnlh-real` 的回滚), 必须在 `quant/docs/DECISIONS.md` 立条目, 写明背景 / 决策 / 影响 / 验证 / 部署四要素。`TASK_BOARD.md` 工单与 commit message 不足以替代 —— 前者会被翻牌归档, 后者不回答"当时为什么这么定"。
- **不回溯**: 2026-10-03 之前的生产变更 (`T-FIX-16`~`T-FIX-23` / `T-OPS-25` / `T-DB-01` / `T-TEST-02`) **不补写 DEC** —— 其背景、diff、门禁与验证在 `TASK_BOARD.md` 与 commit message 中已自包含且可追溯, 回头补写属纯文书返工, 且易引发文档冲突。历史以 TASK_BOARD 归档为准。
- **缘起**: `481895b` (回退 T-FIX-19 外层兜底) 合入并部署时**只记在 commit message 里**, 全仓无 DEC / 工单 / 状态锚点, 且未写批准人 —— 由 dsh 验收时发现, omp 以 `T-DOC-10` 补登为 `DEC-20261003-01`。
- **配套**: 台账状态当天更新 (§7.4) 与"完成即翻牌"是本条的常见断裂点 —— `T-FIX-26` 的缺陷已被 revert 消除, 工单却仍挂 `open`, 导致下一个 agent 可能去做一件已被消除的事。**合入与部署同一天内, 工单状态、open 全景、状态锚点三处必须同步。**

---



9. **读服务状态只用 WSL 侧 `ssh xnlh-aliyun`, 且要双口径**:

- **规则**: 查 `xnlh-real` 等服务状态, 用 WSL 侧 `ssh xnlh-aliyun "systemctl is-active …"`, 并同时看 `systemctl status` 首段 (`Active: active (running) since …`) 与 `ActiveEnterTimestamp` / `MainPID`。**不要**用 Git-Bash 侧 ssh 读 systemd。
  - **判决纪律 (2026-10-03 用户追加)**: **命令失败或空输出不得解释为服务 inactive**。若 `is-active` 返回 `inactive` / `MainPID=0`, 必须先确认该读取**本身成功** (ssh 退出码 0、输出非空), 再用**第二个独立通道** (`systemctl status` 首段 / `trading.log` 是否有新启动行 / `ps -p <MainPID>`) 复验, 才可下"服务不在运行"的结论。同一会话里前后矛盾 (如回滚后 `show` 仍报 inactive) 就是判据可疑的信号。
- **缘起**: 2026-10-03 01:48 部署后, Git-Bash 侧 ssh 返回 `is-active = inactive` / `MainPID = 0`, 据此执行了回滚。同一时刻 WSL 侧读为 `active (running)`, 而 `trading.log` 证明新二进制已完整启动 (加锁/连 DB/加载池/接 WS/同步 360 根 K 线/gate 判定/持久化信号) —— **假信号导致一次无谓回滚**。
- **推论 (2026-10-03 用户定稿)**: 出现不达标时, **先换通道复读一次**; 仍不达标的, **空仓时停下来问用户, 不得自行回滚**; 只有在服务经可信通道确认不可用**且存在持仓暴露风险**时, 才可先回滚再报告。(反例: 空仓 + gate ON 状态下据一次未复验的 `inactive` 自行回滚, 属不必要的生产写入, 且当时回滚依据的根因至今未证实。)
- **根因现状 (2026-10-03 实查, 措辞经用户 2026-10-03 修正)**: 01:48 读到 `inactive`/`MainPID=0` 的原因**仍未查明**。下述假说**未复现即不可断言**, 不得当作结论引用:
  ① "Git-Bash 侧 ssh 读 systemd 拿过期快照" — **未复现**: 同一条命令现在复读 5/5 返回正确值 (与 WSL 侧一致);
  ② "稳态下就不可信" — **未复现**: 稳态 5/5 正确;
  ③ "restart 后未等待导致的过渡态" — **无法在不重启生产的前提下测试, 既不能证实也不能排除**: 复现读到的 MainPID 仍是 2088285 (08:27 那个实例), 说明期间没有重启过服务; 且当时读取的**确切时间未留存** (只记为"约 01:48:40"), 失败端原始输出也未留。若读取恰落在 01:48:20 前后"服务已停、新进程未起"的**不到一秒间隙**里, 看到的就是 `inactive`/`MainPID=0`, 事后重复读永远证明不了或排除它。**不应为验证它而重启生产服务。**
  - **已证实的事实**: `journalctl -u xnlh-real --since '2026-10-03 01:48:00' --until '2026-10-03 01:50:00'` 只有四条 systemd 记录 — 01:48:20 (部署 restart) 与 01:48:56 (回滚 restart) 各一组, **两次均为 `Deactivated successfully`** (systemd 主动停), **无 `Main process exited` / `Failed` / auto-restart**。故新二进制自 01:48:20 起持续运行 36 秒至被主动停止, 与 `trading.log` 的 Boot 时间戳 (01:48:27 启动 / 01:49:03 回滚后) 吻合 — **01:48 那次部署实际成功, 回滚确属无谓**。
  - 因此本条的**规则部分 (用 WSL 侧 + 双口径 + 判决纪律) 独立成立且必须遵守**; 但**归因部分应记为"读取结果异常, 成因未明"**, 不得写成"Git-Bash 通道问题"这类已被否证的结论。后续若再出现同类现象, 按判决纪律取双通道证据并当场留存原始输出。

10. **传文件优先 `scp -O -C` + gzip, 不要拆 ssh 块**:

- **规则**: 往服务器传二进制/大文件, 用 WSL 侧 `ssh xnlh-aliyun` + `scp -O -C <gzip 文件>`, **不要**拆成 N 个 ssh 连接传 base64。传后必须 `sha256sum` 两端比对, 且比对的**两级对象都要覆盖**:
  1. **传输包层**: 本地 `.gz` 与服务端落盘的 `.gz` 的 sha256 一致 (证明传输无损);
  2. **产物层**: `gunzip -c` 解出的 ELF 与**本地构建产物**的 sha256 一致 (证明解压 + 落盘后仍是要部署的那个二进制)。仅比 `.gz` 不能证明最终 `mv` 上去的是对的。
  - 产物层比对必须在 `sudo mv` 替换**之前**完成, 并同时确认 ELF 魔数 `7f 45 4c 46`。
- **缘起**: 2026-10-02 部署时把 7.6 MB 二进制拆成 156 个独立 ssh 连接传 base64, 耗时 **593 秒** —— 当时只因发现 Git-Bash 侧 `scp` 与 `ProxyCommand` 不兼容就一路将就, **从未测试 WSL 侧通道**。而 WSL `~/.ssh/config` 里一直配着 `xnlh-aliyun` (走 `xnlh-proxy-pick.sh`)。改用 `scp -O -C` 传 3.4 MB gzip 后 **26 秒**到端, 快约 35 倍; 单次部署全程从 ~10 分钟降到 80 秒。
- **推论**: 遇到工具不兼容时, 先花 30 秒测替代通道, 不要让"最初的失败方案"变成默认方案。

11. **引擎日志在 `trading.log`, 不在 journald**:

- **规则**: 查引擎 `println!` 输出 (`[Gate]` / `[Breaker]` / `[SL-Guard]` / `[T-DB-01]` 等), 用 `grep <关键词> /opt/xnlh/data/logs/trading.log`。**不要**用 `journalctl -u xnlh-real` —— 该 unit 是 `StandardOutput=append:...`, 日志不进 journald, `journalctl` 只有 systemd 自身数行。
- **缘起**: 2026-10-02 据 `journalctl` grep `[Gate]` 为空, 断言"gate ON 态无日志输出, 是既有行为"。实际 ON 态正是打日志的分支, `trading.log` 里有 108 条。**且 `SYSTEM_MANUAL.md` 早已写明"不走 journald, 看文件"** —— 不是新知识, 是验证时没查已有文档。
- **推论**: "查不到"要先排除**通道问题**, 再下"没有"的结论; 且下结论前先查库里是否已有记录。

Refer to `CLAUDE.md` and `quant/docs/SYSTEM_MANUAL.md` for full project documentation.
