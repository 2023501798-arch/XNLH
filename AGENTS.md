---
doc_id: CON-002
title: XNLH Agent 操作规程与系统契约
type: standard
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-10-05T00:10:00Z
supersedes: null
related:
  - CLAUDE.md
---

# Agent 操作规程与系统契约

本文档定义各 Agent 在 XNLH 工程中的权限边界、执行环境、Git 流程与系统级约束。所有 Agent 必须严格按本契约执行。

---

## 1. 角色与权限划分

| 角色标识 | 主要职责 | 生产环境写入/部署权限 | 代码提交权限 |
|---|---|---|---|
| `omp` | 生产部署、线上运维、状态巡检 | **唯一允许写入生产** (需用户批准) | 特性分支，严禁直推 `main` |
| `agy` | 代码实现、本地审计、因子投研 | **只读** (禁止执行生产写操作/重启) | 特性分支，严禁直推 `main` |
| `dsh` | 逻辑审查、交叉对账、方案验收 | **只读** | 特性分支，严禁直推 `main` |
| 其他 (`muse`/`codex`/`mimo`) | 离线辅助任务 | **只读** | 特性分支，严禁直推 `main` |

### 生产写入规则
1. **权限归口**：仅 `omp` 拥有生产服务器写入与服务管理权限。其他 Agent 严禁在生产执行 `sudo`、修改文件、修改 crontab 或重启服务。
2. **写前审批**：任何生产写入或服务替换（含部署与回滚），必须在执行前向用户报备四要素（来源 commit SHA、工作树干净证明、二进制 sha256、回滚命令），**取得用户明确确认后方可执行**。
3. **变更建档**：生产二进制变更必须在 `quant/docs/DECISIONS.md` 记录条目（背景、commit、sha256、批准人、时刻）。

---

## 2. 运行环境与执行基线

### 2.1 宿主与路径映射
- Windows 路径：`D:\XNLH`
- WSL 路径：`/mnt/d/XNLH` (文件双向实时同步)
- Python 解释器：`/home/man_shan_ji/xnlh-venv/bin/python` (在 PATH 中)

### 2.2 命令执行规范
所有测试、构建、运维脚本必须在 **WSL (Ubuntu-24.04)** 中运行，严禁在 Windows CMD/PowerShell 直接运行 Linux 脚本：
```bash
wsl -d Ubuntu-24.04 bash -lc "cd /mnt/d/XNLH && <command>"
```

### 2.3 临时脚本收拢
- **唯一临时目录**：所有排查、实验、临时验证脚本，必须存放在 `scratch/` 目录下。
- **禁止随意创建**：严禁在项目根目录或业务模块（`quant/`、`quant-rs/` 等）下直接创建临时脚本（如 `_tmp_*.py`）。
- **随用随清**：`scratch/` 产物验证完毕后立即删除，保持工作树干净。

---

## 3. Git 协作与分支规程

### 3.1 工作树隔离
并行工作的 Agent 必须在独立的 `git worktree` 下执行任务，严禁共用主工作树。
- 新建 worktree 后需补齐软链：
  - `ln -sfn /mnt/d/XNLH/data/alpha_os.db <wt>/data/alpha_os.db`
  - `ln -sfn /mnt/d/XNLH/data/trading_log.db <wt>/data/trading_log.db`
  - `ln -sfn /mnt/d/XNLH/quant/universe/universe.db <wt>/quant/universe/universe.db`
  - 构建本地二进制：`cargo build --release --bin xnlh-real --bin xnlh-ops --bin backtest-cli`

### 3.2 分支生命周期
1. **禁止直推 main**：所有改动必须在独立特性分支开展，严禁直接向 `main` 分支提交或推送。
2. **分支创建**：必须显式基于远程主干创建：
   ```bash
   git fetch origin
   git checkout -b <agent>/<task-id>-<desc> origin/main
   ```
3. **提交信息格式**：
   ```text
   <type>(<scope>): <做了什么> — <为什么/代价>
   ```
4. **合并审批**：
   - 任何分支合入 `main` **必须由用户显式批准**，严禁 Agent 自审自合入。
   - 合入前执行自查：`git log --oneline origin/main..<branch>`，确认无夹带他人提交。
   - 本地门禁验证：合入前必须在 WSL 跑通 `python quant/scripts/code_check.py` (13/13 PASS)。

---

## 4. 生产运维与服务操作规程

### 4.1 服务状态核查
查验生产服务状态必须使用 WSL 侧 SSH：
```bash
ssh xnlh-aliyun "systemctl is-active xnlh-real && systemctl status xnlh-real | head -n 10"
```
- 命令返回空或退出码非 0 时，不得断定服务 inactive，需通过 `ps -ef | grep xnlh-real` 与日志交叉验证。
- 引擎运行日志统一在 `/opt/xnlh/data/logs/trading.log`（非 journald）。

### 4.2 文件传输与校验
向生产传输二进制必须使用 gzip 压缩 + scp：
```bash
gzip -c <binary> > /tmp/<binary>.gz
scp -O -C /tmp/<binary>.gz xnlh-aliyun:/tmp/
```
替换生产二进制前必须比对两端 sha256，且比对解压后的 ELF 文件。

---

## 5. 系统级不变量与工程契约

1. **时区不变量**：系统内所有时间戳必须且仅能为 **UTC**，格式为 `YYYY-MM-DD HH:MM:SS`。
2. **信号物理同源**：实盘引擎与回测体系必须共用同一信号函数 `build_breakout_opening_signal`，禁止分叉实现。
3. **零前视截断**：特征与信号计算严禁引用当前 bar 之后的数据。
4. **单进程锁**：实盘进程必须首先获取 `/opt/xnlh/data/real_engine.lock` 独占锁。
5. **代码工程规范**：
   - 卫语句：主路径提前返回，禁止深层嵌套；
   - 强类型边界：外部变量必须在接入层解析为内部强类型，禁止裸变量穿透；
   - 错误上下文：所有错误/异常必须携带标的、价格、上下文关键参数；
   - 变更聚焦：单一修改单一职责，禁止夹带无关格式化改动。
