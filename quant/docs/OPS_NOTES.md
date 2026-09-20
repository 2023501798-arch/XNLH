---
doc_id: OPS-001
title: 云端运维笔记（连接 · 传输 · 日志 · 巡检 · 部署）
type: runbook
status: active
owner: quant-team
created_utc: 2026-09-19T07:00:00Z
updated_utc: 2026-09-20T15:10:00Z
supersedes: null
related:
  - CLAUDE.md
  - quant/docs/SYSTEM_MANUAL.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/CUTOVER_SOP_HL.md
---

# 云端运维笔记 (OPS_NOTES)

> **用途**: 连接服务器、传文件、看日志、跑巡检、做部署的操作要点与已知陷阱。
> **不含运行时数字**（余额 / 盈亏 / 持仓 / 笔数）—— 那些只属于数据库与账本，不写进文档。

---

## 1. SSH 与代理

- 主机 `admin@8.219.7.110`，端口 **2222**，密钥 `~/.ssh/xnlh-new`
- 必须**显式传 ProxyCommand** —— `~/.ssh/config` 的 Host 块不会被自动匹配
- 本地 SOCKS5 代理端口会在 **7897 / 10808** 之间来回变；连不上先换端口试：

```bash
timeout 8 nc -X 5 -x 127.0.0.1:<PORT> -w 6 8.219.7.110 2222 < /dev/null   # 有 SSH banner = 通
```

- **git 推拉必须走 WSL**（Windows 本机 git 无代理会失败）：

```bash
wsl -d Ubuntu-24.04 bash -l -c 'export GIT_SSH_COMMAND='"'"'ssh -o ProxyCommand="nc -X 5 -x 127.0.0.1:10808 %h %p"'"'"'; cd /mnt/d/XNLH && git push origin main'
```

首次可能需 `git config --global --add safe.directory /mnt/d/XNLH`。

---

## 2. WSL 桥接陷阱（`wsl bash -l -c '...'`）

| 现象 | 绕法 |
|:---|:---|
| shell 变量被吃掉（`$A` / `$L` / `$f` 变空） | 值写死，或拆成多条独立命令 |
| 多层嵌套引号不可靠 | JSON body 用 `printf > file` + `curl -d @file` |
| 命令里出现括号 `(` 报语法错误 | echo 内容去掉括号 |
| `$(...)` 在多层引号内不执行 | 独立命令分步取结果 |

---

## 3. 传文件到云端

**必须去 CR**：

```bash
tr -d "\r" < 本地文件 | ssh ... "cat > 远端路径"
```

否则云端文件是 CRLF（Linux 上不整洁），**且 MD5 与本地永远对不上**。

比对云端/本地时**两边都要去 CR**，否则每行都"不同"，会误判成巨大差异。
推送被中断（如 429）后必须复核，不能假设成功。

---

## 4. 引擎日志特性

- `xnlh-real` 的 stdout 与 stderr 都 append 到**同一个** `trading.log`
  - stdout 块缓冲、stderr 无缓冲 → `eprintln` 会插到 `println` **后面**
  - **日志顺序不可信**，排查时序必须考虑这个错位
- `journalctl -u xnlh-real` 为空（不走 journal），要看文件
- 已配 logrotate（周轮转 / 保留 4 份 / compress）
  - **必须 `copytruncate`**：systemd 用 append 持有句柄，rename 式轮转让服务继续写旧文件
  - **不能写 `su admin admin`**：日志文件属主是 root（服务以 root 运行），否则 Permission denied

---

## 5. 云端布局

```
/opt/xnlh/
  bin/      Rust 二进制 (xnlh-real, xnlh-ops)
  data/     数据库与行情数据（market_data / trades / alpha_os / logs / backup）
  quant/    Python 代码 —— 面板与采集器仍依赖，勿删
  .venv/    Python 环境 —— 面板与采集器依赖，勿删
  backup/ archive/ .env
```

**服务（systemd）**：`xnlh-real` / `xnlh-market-collector` / `xnlh-dashboard`

unit 文件与轮转配置均已入库 `quant/`：`xnlh-real.service` / `xnlh-dashboard.service` /
`xnlh-market-collector.service` / `xnlh-logrotate`。

---

## 6. 巡检命令

需 HL 凭证：`cd /opt/xnlh && set -a && . ./.env && set +a`

| 命令 | 用途 |
|:---|:---|
| `./bin/xnlh-ops doctor` | 交叉体检（交易所实况 vs 引擎状态），有问题才告警；`--strict` 非零退出供监控 |
| ↳ 第 5 项「风控与数据新鲜度」 | 含**持仓快照新鲜度**（阈值 3 分钟）与 `equity` 新鲜度（10 分钟）。快照每 30 秒写一次，是**更敏感的停摆指标** —— 引擎挂了 3 分钟内必告警 |
| `./bin/xnlh-ops fills --since-days 7` | 成交对账，以交易所 `userFills` 为准标 `[已记账]` / `[漏记]` |
| `./bin/xnlh-ops report --push` | 交易日报（成交/胜率/盈亏/权益/风控/持仓） |
| `./bin/xnlh-ops cancel-all` | 列出全部 DEX 挂单（`--execute` 才真撤） |

三者已挂 crontab：每小时 30 分 / 每天 13:00 / 每天 21:00 UTC。

---

## 7. 部署

- **Rust**：`python quant/scripts/deploy_rust_binary.py`
  （持仓门禁前置 + SHA256 强一致校验 + 自动重启；自带代理端口探测）
- **Python**：手工 `ssh` 管道推送（去 CR）+ 重启对应服务
- 部署后必须验证：服务 active、日志无 panic/429、`xnlh-ops doctor` 0 问题

---

## 8. 一条纪律

**凡改 API 调用数量，必须先算 QPS。**

2026-09-19 事故：`get_positions` 的 DEX 数由 2 改 10，主循环 1 秒一轮 →
660 次/分钟 → CloudFront 429。后果不止日志报错：xyz 查询失败 = 引擎看不见持仓，
且 429 退避重试形成"失败 → 重试 → 更多请求"雪崩。

编译器能挡类型错误，挡不住设计意图层面的错误。
