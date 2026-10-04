---
doc_id: CON-002
title: XNLH Agent 操作规程与行为契约
type: standard
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-05T00:45:00Z
supersedes: null
related:
  - CLAUDE.md
  - GEMINI.md
---

# AGENTS.md

所有 Agent 与自动化工具的通用执行规程。系统架构见 `CLAUDE.md`，编码与沟通见 `GEMINI.md`。

---

## 1. 运行环境与分级验证 (Verification Tiers)

- **环境基线**：所有命令与脚本必须在 **WSL (Ubuntu-24.04)** 中运行：
  ```bash
  wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && <command>"
  ```
- **解释器**：`/home/man_shan_ji/xnlh-venv/bin/python` (已在 PATH 中)。

### 分级验证要求 (禁止无差别跑全量门禁)
1. **纯文档 / 文本修改**：直接检查 Markdown 内容与排版，**严禁跑耗时的 `code_check.py` 全量门禁**。
2. **局部代码修改**：仅运行对应模块的定向单测（例如 `pytest quant/tests/test_xxx.py`）。
3. **主干合入 / 提 PR 前**：必须跑通本地全量门禁：`python quant/scripts/code_check.py` (13/13 PASS)。

---

## 2. 行为边界护栏 (Operational Guardrails)

### Always (必须做到)
1. **统一临时目录**：所有排查、实验、一次性脚本**唯一定点存放在 `scratch/`**，用完即删。
2. **工作树隔离**：并行工作必须使用独立 `git worktree`，严禁共用主工作树。
3. **显式分支基点**：分支一律基于最新远程主干创建：
   ```bash
   git fetch origin && git checkout -b <topic>/<task-id>-<desc> origin/main
   ```
4. **提交附带动机**：Commit 信息必须为 `<type>(<scope>): <做了什么> — <为什么>`。

### Ask First (必须经用户明确批准)
1. **主干合入**：任何分支合入 `main` **必须由用户显式批准**，严禁 Agent 自审自合入。
2. **生产服务器操作**：生产环境默认只读。任何生产写入（部署、修改配置/crontab、重启服务、回滚），必须在当次会话取得用户明确授权。
3. **部署四要素核验**：执行生产服务变更前，必须向用户报备四要素（来源 commit SHA、工作树干净证明、二进制 sha256、回滚命令），收到用户明确“执行”指令后方可操作。
4. **核心风控修改**：修改 `config.rs`、`breaker.rs` 等风控路径，合入前必须单独向用户说明。

### Never (绝对禁止)
1. 严禁直接推送到 `main` 分支。
2. 严禁在项目根目录或业务目录（`quant/`、`quant-rs/` 等）下随地创建临时文件（如 `_tmp_*.py`）。
3. 严禁绕过 WSL 直接在 Windows PowerShell/CMD 运行项目 Python/Shell 脚本。
4. 严禁未经授权连接生产执行任何写操作或自行回滚。

---

## 3. 生产运维与服务核查规范

1. **查验服务状态 (WSL 侧)**：
   ```bash
   ssh xnlh-aliyun "systemctl is-active xnlh-real && systemctl status xnlh-real | head -n 10"
   ```
   命令返回空或非 0 时不得直接断定 inactive，须用 `ps -ef | grep xnlh-real` 与日志交叉验证。
2. **日志路径**：引擎运行日志在 `/opt/xnlh/data/logs/trading.log` (非 journald)。
3. **文件传输**：必须走 gzip + scp 并比对两级 sha256：
   ```bash
   gzip -c <bin> > /tmp/<bin>.gz && scp -O -C /tmp/<bin>.gz xnlh-aliyun:/tmp/
   ```
4. **变更留底**：替换生产二进制必须在 `quant/docs/DECISIONS.md` 建档。

---

## 4. 系统量化不变量

1. **时区唯一性**：全系统时间戳必须且仅能为 **UTC** (`YYYY-MM-DD HH:MM:SS`)。
2. **信号物理同源**：实盘与回测共用同一信号函数 `build_breakout_opening_signal`。
3. **零前视截断**：特征与信号计算严禁引用当前 bar 之后的数据。
4. **单进程锁**：实盘启动必须获取 `/opt/xnlh/data/real_engine.lock` 独占锁。
