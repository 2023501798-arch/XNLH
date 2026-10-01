---
doc_id: CON-002
title: XNLH Agent 运行环境与执行基线铁律
type: constitution
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-01T16:18:14Z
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

Refer to `CLAUDE.md` and `quant/docs/SYSTEM_MANUAL.md` for full project documentation.
