---
doc_id: CON-002
title: XNLH Agent 操作规程与行为契约
type: standard
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-05T00:30:00Z
supersedes: null
related:
  - CLAUDE.md
  - GEMINI.md
---

# Agent 操作规程与行为契约

本文档为所有 Agent、代码助手及自动化 Harness 的通用执行准则。编码风格遵循 `GEMINI.md`，系统架构遵循 `CLAUDE.md`。

---

## 1. 运行环境与执行基线

### 1.1 宿主与路径映射
- Windows 路径：`D:\XNLH`
- WSL 路径：`/mnt/d/XNLH` (文件双向实时同步)
- Python 解释器：`/home/man_shan_ji/xnlh-venv/bin/python` (已在 PATH 中)

### 1.2 命令执行规程
所有测试、构建、对账与运维脚本**必须在 WSL (Ubuntu-24.04) 中运行**，严禁在 Windows CMD/PowerShell 直接运行 Linux 脚本：
```bash
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && <command>"
```

### 1.3 核心标准命令
```bash
# 本地代码规范与测试全量门禁 (合入前必跑)
python quant/scripts/code_check.py

# 实盘与回测同源对账
python quant/scripts/compare_trades.py --limit 15

# 系统与服务健康检查
python quant/scripts/healthcheck.py --quick
```

---

## 2. 行为边界护栏 (Operational Guardrails)

### Always (必须遵守)
1. **统一临时目录**：所有排查、实验、一次性测试脚本**一律存放在 `scratch/`**，用完即清。严禁在根目录或业务模块散落临时文件。
2. **工作树隔离**：并行工作的 Agent 必须在独立的 `git worktree` 下执行任务，严禁共用同一个未隔离的工作树。
3. **显式分支基点**：新建特性分支一律基于最新远程主干创建：
   ```bash
   git fetch origin
   git checkout -b <topic>/<task-id>-<desc> origin/main
   ```
4. **提交附带动机**：Commit message 格式必须为 `<type>(<scope>): <做了什么> — <为什么/代价>`。

### Ask First (必须经用户明确批准)
1. **主干合入**：任何分支合入 `main` **必须由用户显式批准**，严禁任何 Agent 自审自合入。
2. **生产服务器写入**：生产环境默认只读。任何生产写入（部署新二进制、替换配置、修改 crontab、重启服务、执行回滚），必须在当次会话中取得用户明确授权。
3. **部署四要素核验**：执行生产服务变更前，必须向用户报备四要素（来源 commit SHA、无未提交修改证明、二进制 sha256、回滚命令），收到用户明确“执行”指令后方可操作。
4. **核心风控修改**：涉及仓位、止损、断路器熔断逻辑（`breaker.rs`、`config.rs` 等）的代码变更，提 PR 前必须单独向用户说明。

### Never (严禁行为)
1. **严禁直推 main**：任何提交必须走独立分支，严禁直接 push 到 `main`。
2. **严禁随地创建脚本**：严禁在项目根目录或业务目录（`quant/`、`quant-rs/` 等）下直接创建临时文件（如 `_tmp_*.py`）。
3. **严禁 Windows 裸跑脚本**：严禁绕过 WSL 直接在宿主 PowerShell/CMD 运行项目 Python 与 Shell 脚本。
4. **严禁未经审批触碰生产**：严禁在未获批准的情况下连接生产执行写操作、服务重启或未经验证的自动回滚。

---

## 3. 生产运维与服务核查规范

1. **服务状态查验**：通过 WSL 侧 SSH 查验生产服务状态：
   ```bash
   ssh xnlh-aliyun "systemctl is-active xnlh-real && systemctl status xnlh-real | head -n 10"
   ```
   若命令返回空或退出码非 0，不得直接断定服务 inactive，须通过 `ps -ef | grep xnlh-real` 与日志交叉验证。
2. **日志事实源**：引擎运行日志在 `/opt/xnlh/data/logs/trading.log`，非 journald。
3. **文件传输与校验**：向生产传输二进制优先使用 gzip 压缩 + scp：
   ```bash
   gzip -c <binary> > /tmp/<binary>.gz
   scp -O -C /tmp/<binary>.gz xnlh-aliyun:/tmp/
   ```
   替换前必须比对两端 sha256，且比对解压后的 ELF 文件。
4. **变更建档**：凡替换生产二进制（含部署与回滚），必须在 `quant/docs/DECISIONS.md` 立项建档。

---

## 4. 系统量化不变量

1. **时区唯一性**：系统内所有时间戳必须且仅能为 **UTC**，格式为 `YYYY-MM-DD HH:MM:SS`。
2. **信号物理同源**：实盘引擎与回测体系必须共用同一信号函数 `build_breakout_opening_signal`，禁止分叉实现。
3. **零前视截断**：特征与信号计算严禁引用当前 bar 之后的数据。
4. **单进程锁**：实盘进程必须首先获取 `/opt/xnlh/data/real_engine.lock` 独占锁。
