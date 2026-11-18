# AGENTS.md

所有 Agent 与自动化工具的通用执行规程。系统架构见 `CLAUDE.md`，编码与沟通见 `GEMINI.md`。研究纪律见 `quant/research/README.md`。

> **必读指针**：动规则、做决策、接任务前，`quant/docs/DECISIONS.md` 与 `quant/docs/TASK_BOARD.md` 是必读，不是可查。

---

## 1. 运行环境与分级验证 (Verification Tiers)

- **环境基线**：所有命令与脚本在 **Windows (PowerShell)** 中原生运行：
  ```powershell
  cd D:\XNLH; <command>
  ```
- **解释器**：Windows 原生 Python (`python`，已在 PATH 中)。

### 分级验证要求 (禁止无差别跑全量门禁)
1. **纯文档 / 文本修改**：直接检查 Markdown 内容与排版，**严禁跑耗时的 `code_check.py` 全量门禁**；非规则文件分支可依 §3 常备授权完成检查后直接快进合入 `main`。
2. **局部代码修改**：仅运行对应模块的定向单测（例如 `pytest quant/tests/test_xxx.py`）。
3. **含代码改动的主干合入 / 提 PR 前**：必须跑通本地全量门禁：`python quant/scripts/code_check.py --full` (13/13 PASS)。

---

## 2. 仓库整洁与工作区纪律 (Repository Hygiene)

1. **临时排查唯一定点**：所有排查、探针、实验、一次性脚本**唯一定点存放在 `scratch/`**。严禁在根目录或业务目录（`quant/`、`quant-rs/`）随地创建（如 `_tmp_*.py`、`test_*.sh` 等）。
2. **临时脚本随用随清**：`scratch/` 内的脚本生命周期仅限当次排查，得出结论后立即删除，严禁堆积遗留。**例外**：产出过被引用数字的脚本（回测、检验、对账）不进 `scratch/`，写进 `quant/research/` 并提交，保证数字可复现。
3. **工作树零污染不变量**：任何任务收工或提交前，工作树必须保持纯净。`git status -s` 严禁出现未跟踪的死文件或垃圾产物。
4. **废弃死代码即时归档**：历史探索产物、单日过程报告必须移入 `archive/` 或依托 Git 历史回溯，严禁在活跃业务目录堆积死代码与失效文档。
5. **Worktree 生命周期管理**：并行工作使用的独立 worktree，在分支合入或任务完结后必须立即注销并物理删除（如 `git worktree remove`），严禁遗留僵尸工作树。
6. **活跃文档上限 20 篇**：全仓活跃 Markdown 严格限制在 `README.md` 台账所列 20 篇之内，严禁在业务目录随地创建新文档；探索与总结归入 `archive/`。**例外**：`quant/research/` 内的研究规格、登记与研究报告不占这 20 篇名额，但必须在 `quant/research/README.md` 里留索引，研究结束后归入 `archive/`。

---

## 3. 行为边界护栏 (Operational Guardrails)

### 授权的定义
只认用户对**具体动作**的一句明确话，如“合”“执行”“部署 <sha>”。泛泛的“可以”“由你定”、工具弹窗回填的选项、沉默、Agent 自己的建议，都不算授权。拿不准算不算，就当没有。

### Always (必须做到)
1. **遵守整洁纪律**：排查一律进 `scratch/`，收工保持工作树干净。
2. **工作树隔离**：并行工作必须使用独立 `git worktree`，严禁共用主工作树。
3. **显式分支基点**：分支一律基于最新远程主干创建：
   ```bash
   git fetch origin && git checkout -b <harness>/<task-id>-<desc> origin/main
   ```
   提 PR 前 `git log --oneline origin/main..<分支>` 自查，独有提交必须全是自己的。
4. **提交附带动机**：Commit 信息必须为 `<type>(<scope>): <做了什么> — <为什么>`。
5. **推送写全目标**：`git push origin HEAD:refs/heads/<分支>`，禁止裸 `git push`（裸 push 会把当前所在的本地分支推上去，包括本地 `main`）。
6. **每天收工前推送自己的分支**；开工与收工当天更新 `TASK_BOARD.md` 状态，状态不口头传递。
7. **开工先自认身份**：声明自己的代号（全小写英文），分支名和 `TASK_BOARD.md` 记录都用它。

### Ask First (必须经用户明确批准)
1. **主干合入（涉受限范围）**：凡改动**实盘/生产运维、核心风控、资金与钱包、系统架构或规则文件**的分支，合入 `main` 前**必须由用户显式批准**，严禁自审自合；请求一条消息说清分支名、`git diff --stat origin/main..<分支>` 与门禁结果，用户回“合”才合。仅改动**非实盘、非资金、非规则文件**的分支，适用本节“常备授权”的分支自合规则。
2. **生产服务器操作**：生产环境默认只读。只读取证（`systemctl status`、`journalctl`、`tail` 日志、读代码）不用问；读**生产数据库**须单独取得同意，且只用 `.backup` 副本、不直连主库。往服务器放脚本也算写入。任何生产写入（部署、修改配置/crontab、重启服务、回滚、凭据读写、`sudo`），必须在当次会话逐条说明内容并取得用户明确授权。
3. **部署与回滚**：生产部署与回滚必须当次会话逐条取得用户明确授权，未经授权不得在服务器上写入。替换生产二进制之前，向用户报备：来源 commit SHA、`git diff <commit>` 为空的证明、二进制 sha256、**前基线**（`peak_equity` / kill switch / `consecutive_losses` / capital / equity 节拍与最新时间戳 / gate 状态 / 当前运行 sha256）、回滚命令，收到用户“执行”后方可操作。
4. **核心风控修改**：修改风控路径（`config.rs`、`breaker.rs`、`engine.rs`、`gate.rs`、`hl-client`、下单与仓位路径），合入前必须单独取得用户确认。
5. **规则文件**：`AGENTS.md` / `CLAUDE.md` / `GEMINI.md` / `README.md` 的任何改动（含精简、合并），单独把 diff 给用户看，等“合”。diff 中删除或弱化“必须 / 须 / 禁止 / 不得 / 需用户确认”，或新增“免 / 可直接 / 无需 / 可攒批”的，一律按放宽权限处理，不攒批（见 `DEC-20261003-02`）。
6. **目录搬迁与重构**：目录级搬迁、模块拆分、import 路径重写（会被生产进程加载），先出计划（含 import 闭包重算）并取得确认。

### Never (绝对禁止)
1. 严禁未经授权推送到 `main` 分支：仅限已获用户明确批准的受限分支，或符合本节“常备授权”范围且完成对应分级验证的非实盘/非资金/非规则文件分支，允许显式快进推送到 `refs/heads/main`；严禁强推或覆盖主干历史。严禁在本地 `main` 上开发或提交，本地 `main` 只做 `git merge --ff-only origin/main`。
2. 严禁在项目根目录或业务目录下随地创建临时排查文件。
3. 严禁未经授权连接生产执行任何写操作或自行回滚。
4. 严禁私钥与凭据入库（私钥只在 `.env`，只读审计只用公钥地址）；严禁在云端直接 `git pull` 或手改生产代码，部署一律先本地后云端。
5. 严禁跳过 回测 → Shadow → 实盘 直接上线策略；严禁事后拟合加过滤器（须先过 14 天无前视滚动回测及向前验证）。
6. 严禁在生产启动 Python 实盘引擎（实盘只由 Rust `xnlh-real` 执行）；严禁复活已归档的废弃模块。

### 常备授权（2026-11-08 授予 Claude Code；2026-11-18 放开非实盘/非资金/非规则分支自合）
- **分支自合授权（2026-11-18 user 授予，适用全部 Agent）**：仅改动**非实盘、非资金、非规则文件**（如离线研究、回测、只读展示、测试、普通文档/台账）的独立分支，按需同步 `TASK_BOARD.md` / `DECISIONS.md` 后，完成 §1 分级验证（含代码改动须通过 `python quant/scripts/code_check.py --full`，纯文档核对 Markdown 与链接）且工作树干净，即可显式快进推送至 `refs/heads/main` 并同步本地 `main`，收尾汇报改了什么与怎么验的；**仍严禁在本地 `main` 直接开发或提交**。
- **生产与日常运维（2026-11-08 授予，仅限 Claude Code）**：除钱、钱包、系统架构与规则文件须逐条确认外，其余由 Claude Code 全权处理（改动须清晰、系统保持干净、做完当天汇报，生产变更照旧记 `DECISIONS.md`）；其他 Agent 对生产写入、部署与回滚仍逐条取得授权。
- **仍须逐条明确批准的红线范围**：
  - **实盘与风控**：`xnlh-real`、`quant/services/`、生产发布脚本（`release_*.sh`）、`config.rs`、`breaker.rs`、`engine.rs`、`gate.rs`、`hl-client`、下单与仓位路径，以及任何服务器写入、部署与回滚。
  - **钱与资金**：下单撤单、资金划转、风控参数、账户资金或风控基准改写。
  - **钱包**：私钥、代理钱包、`.env` 与凭据。
  - **架构**：新增或删除服务，改变组件的职责或数据流，目录级重构。
  - **规则文件**：`AGENTS.md`、`CLAUDE.md`、`GEMINI.md`、根 `README.md`（改动必须单独展示 diff 等“合”）。

---

## 4. 生产运维与服务核查规范

1. **查验服务状态 (Windows 终端)**：
   ```powershell
   ssh xnlh-aliyun "systemctl is-active xnlh-real && systemctl status xnlh-real | head -n 10"
   ```
   命令返回空或非 0 时不得直接断定 inactive，须用 `ps -ef | grep xnlh-real` 与日志交叉验证。
2. **日志路径**：引擎运行日志在 `/opt/xnlh/data/logs/trading.log` (非 journald)。
3. **文件传输**：必须走 gzip + scp 并比对两级 sha256：
   ```bash
   gzip -c <bin> > /tmp/<bin>.gz && scp -O -C /tmp/<bin>.gz xnlh-aliyun:/tmp/
   ```
4. **变更留底**：替换生产二进制（含部署与回滚）必须在 `quant/docs/DECISIONS.md` 建档，写明背景 / 决策 / 影响 / 验证 / 部署四要素，批准人与时刻必填。

---

## 5. 系统量化不变量

1. **时区唯一性**：全系统时间戳必须且仅能为 **UTC** (`YYYY-MM-DD HH:MM:SS`)。
2. **信号物理同源**：实盘与回测共用同一信号函数 `build_breakout_opening_signal`。
3. **零前视截断**：特征与信号计算严禁引用当前 bar 之后的数据。
4. **单进程锁**：实盘启动必须获取 `/opt/xnlh/data/real_engine.lock` 独占锁。
5. **关键状态即时落盘**：资金、持仓、峰值价格等关键状态变更后，立即持久化到 SQLite。
