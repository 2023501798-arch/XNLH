---
doc_id: REP-001
title: 服务器迁移手册 (2026-08-29 已执行完成归档)
type: runbook
status: deprecated
owner: quant-team
created_utc: 2026-08-23T00:00:00Z
updated_utc: 2026-08-29T00:00:00Z
supersedes: null
related:
  - quant/docs/SYSTEM_MANUAL.md
---

# 服务器迁移手册（✅ 2026-08-29 已执行完成）

> **执行结果**: 迁移成功, 验收全绿 (新机服务 active / MD5 一致 / 零资金事件 / 腾讯旧机断火)。
> 本手册转为历史存档 — 日常运维见 quant/docs/SYSTEM_MANUAL.md。

---

# XNLH 服务器迁移手册（2026-08-29 周六执行）

> **本文档自包含**：不依赖任何对话记忆，照抄命令即可完成迁移。
> 写作时间 2026-08-23（v2，含当日服务器特有物审计结论）。代码源 = 本机 `D:\XNLH`（git 仓库）。
> 凭证安全：本文档不含任何密钥/密码，只写它们在哪。

---

## 0. 现状快照（旧服务器 43.160.193.84，迁移的事实基准）

| 项 | 值 |
|---|---|
| SSH | 端口 2222；`root@` 直连可用；`ubuntu@` 用密钥 `~/.ssh/xnlh-new` + 免密 sudo |
| 代码目录 | `/opt/xnlh/quant`（属主 ubuntu；**已与本机仓库逐文件 MD5 对齐**，08-23 审计） |
| 数据目录 | `/opt/xnlh/data`（数据库 + logs） |
| Python | `/opt/xnlh/.venv`（3.11.15；依赖与本机 requirements.txt 钉版 10/10 一致） |
| 凭证文件 | `/opt/xnlh/.env`（币安实盘/测试网 key、TELEGRAM_BOT_TOKEN/CHAT_ID、DASHBOARD_USER/PASS） |
| systemd 服务 | `xnlh-real`（引擎）、`xnlh-dashboard`（面板:5002）；单元文件在仓库 `quant/xnlh-*.service` |
| **系统时区** | **UTC（08-23 已从 Asia/Shanghai 修正！cron 语义已回到设计的 12:00/12:30 UTC）** |
| crontab (ubuntu) | 3 条：周二 12:00 UTC 选股管线 / 周二 12:30 UTC 引擎重载守卫 / 每 5 分钟心跳（原文见 §5） |
| /etc/cron.d | 无 xnlh 条目（08-23 已清掉旧时代僵尸 xnlh-backup，其脚本早已不存在） |
| 数据库 (共 ~580MB) | `/opt/xnlh/data/trading_log.db`（小）`/opt/xnlh/data/alpha_os.db`（**402MB**）；`/opt/xnlh/quant/universe/universe.db`（小）；`/opt/xnlh/quant/data/stock_perp.db`（**172MB**） |
| 不迁移项 | `alpha_os_db_pre_tsfix_server.db`（402MB 旧快照，死重）；`/root/` 下 tradfi 旧时代脚本（sign_tradfi.py / quant_data.duckdb 等，与现行系统无关）；logs 可选搬（trading.log 是审计留痕，建议搬） |

**当前系统状态**：空转待入金、池=AAOI/KORU/NBIS/SAMSUNG/SKHYNIX 各20%、周六结构性无信号（signal_builder 周末闸门 weekday>=5）。周六迁移 = 零风险窗口。

---

## 1. 迁移日流程总览

```
[你手动] 币安后台把新IP加入API key白名单（可与旧IP并存）
   ↓
[§2] 新服务器备机（30分钟，可提前到28号做）
   ↓
[§3] 本地备份旧服务器数据 → 修改 deploy.py HOST → deploy --full（20分钟）
   ↓
[§4] 六道验证全过
   ↓
[§5] 旧服务器立即停服+清cron（防双机并行）
   ↓
[回滚预案 §6 仅在验证失败时用]
```

---

## 2. 新服务器备机（SSH 到新机执行，可28号提前做完）

```bash
# 前置检查（30秒，一票否决项）：必须直连币安
curl -s -m 10 https://fapi.binance.com/fapi/v1/ping        # 期望输出 {}
curl -s -m 10 https://api.telegram.org                      # 期望有 HTTP 响应即可

# ★★★ 时区第一步就设 UTC ★★★（新加坡机默认 SGT+8，不设的话所有 cron 偏 8 小时，
#     周二引擎重载会撞进韩股持仓时段——旧机真实踩过的坑）
sudo timedatectl set-timezone UTC
sudo systemctl enable --now systemd-timesyncd

# 目录
sudo mkdir -p /opt/xnlh/data/logs && sudo chown -R ubuntu:ubuntu /opt/xnlh

# Python 3.11 + venv（若发行版无 3.11 用自带版本，以 §3 的导入冒烟为准）
sudo apt update && sudo apt install -y python3.11 python3.11-venv
python3.11 -m venv /opt/xnlh/.venv

# 依赖（钉版清单，从本机仓库传上去）
# 本机: scp -P <新端口> D:/XNLH/quant/requirements.txt ubuntu@<新IP>:/tmp/
/opt/xnlh/.venv/bin/pip install -r /tmp/requirements.txt

# .env 从旧服务器直接搬（不要经任何中间明文）
# 旧机执行: scp -P 2222 /opt/xnlh/.env ubuntu@<新IP>:/opt/xnlh/.env
sudo chown ubuntu:ubuntu /opt/xnlh/.env && sudo chmod 600 /opt/xnlh/.env

# systemd 三单元（仓库自带 quant/xnlh-*.service，scp 上去后）
sudo cp /tmp/xnlh-*.service /etc/systemd/system/ && sudo systemctl daemon-reload

# 防火墙/安全组：开 SSH 端口；5002 只对你自己的 IP 白名单放行（面板有 Basic 认证但别裸奔）
```

---

## 3. 备份 + 部署（本机 Windows / Git Bash 执行）

```bash
cd D:/XNLH

# 1) 旧服务器数据全量拉回本地（~580MB，备份兜底）
mkdir -p backup/server-20260829
scp -P 2222 -C root@43.160.193.84:/opt/xnlh/data/trading_log.db  backup/server-20260829/
scp -P 2222 -C root@43.160.193.84:/opt/xnlh/data/alpha_os.db    backup/server-20260829/
scp -P 2222 -C root@43.160.193.84:/opt/xnlh/quant/universe/universe.db backup/server-20260829/
scp -P 2222 -C root@43.160.193.84:/opt/xnlh/quant/data/stock_perp.db   backup/server-20260829/
# 可选: scp -P 2222 -C root@43.160.193.84:/opt/xnlh/data/logs/trading.log backup/server-20260829/  # 审计留痕

# 2) 改部署目标：编辑 quant/scripts/deploy.py 第 28 行 HOST
#    HOST = 'ubuntu@<新IP>'   （PORT 第30行改成新端口如果不是22）

# 3) 一键部署（整树+三库+MD5+数据刷新+新鲜度门禁+cron三条腿+服务重启）
python quant/scripts/deploy.py --full
#    任何一步 FAIL 都会 fail-closed 中止，修完重跑即可（幂等）
```

**如果 deploy.py 跑不了**（例如本地环境坏）：手工最小路径 = 本机打 tar 传上去解包到 /opt/xnlh/quant + 按上表搬 4 个库 + 手装 cron（§5 三行原样）+ `sudo systemctl enable --now xnlh-real xnlh-dashboard`。

---

## 4. 验证（全部通过才算迁完，任何一条不过去 §6）

```bash
# 在新服务器上（注意时区应显示 UTC）：
date                                                                     # 期望 ... UTC
cd /opt/xnlh
XNLH_DATA_DIR=/opt/xnlh/data .venv/bin/python quant/scripts/healthcheck.py        # 期望全 PASS
XNLH_DATA_DIR=/opt/xnlh/data .venv/bin/python quant/scripts/fresh_start_audit.py  # 期望 G1-G6 全 PASS
tail -3 /opt/xnlh/data/logs/heartbeat.log   # 等一个5分钟整点后，期望 [OK] 且无 Traceback
```

**人工确认三件**：
1. 手机收到 Telegram "✅ xnlh 每日报平安"（没收到=告警通道死，查 .env 的 TELEGRAM_*）
2. 浏览器开 `http://<新IP>:5002`（DASHBOARD_USER/PASS 在 /opt/xnlh/.env），TRADING POOL 五标的/信号/倒计时正常
3. 币安 App 看一眼 API key 状态正常（白名单生效）

---

## 5. 旧服务器退役（验证通过后立即执行，防止双机并行交易）

```bash
# 旧服务器（43.160.193.84）：
sudo systemctl disable --now xnlh-real xnlh-dashboard
crontab -r -u ubuntu          # 或 crontab -e -u ubuntu 注释全部行
ls /etc/cron.d/ | grep xnlh   # 应无输出（僵尸已清，此处是复查）
# 数据保留 1-2 周作回滚兜底，稳定后再注销实例
# 币安白名单届时移除旧 IP（先别急着删，回滚期留着）
```

cron 三条腿原文（新机若需手装）：
```
0 12 * * 2 cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/.venv/bin/python -m quant.universe.run_daily >> /opt/xnlh/data/logs/universe.log 2>&1
30 12 * * 2 cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/.venv/bin/python quant/scripts/_server_rotation_guard.py >> /opt/xnlh/data/logs/engine_restart.log 2>&1
*/5 * * * * cd /opt/xnlh && XNLH_DATA_DIR=/opt/xnlh/data /opt/xnlh/.venv/bin/python quant/scripts/heartbeat_real.py >> /opt/xnlh/data/logs/heartbeat.log 2>&1
```
（前提：系统时区 = UTC。不是 UTC 就先 `timedatectl set-timezone UTC`。）

---

## 6. 回滚预案（新机验证失败时）

1. 新机停服：`sudo systemctl disable --now xnlh-real xnlh-dashboard` + 清 cron
2. 旧机复活：`sudo systemctl enable --now xnlh-real xnlh-dashboard` + 重装 §5 三行 cron（crontab -u ubuntu）
3. 币安白名单两 IP 并存期间旧 IP 仍有效，直接回旧机零损失
4. 排查新机问题（看 `/opt/xnlh/data/logs/heartbeat.log`、`trading.log`、`journalctl -u xnlh-real`），改日再迁

---

## 7. 只能由人做的事（AI/脚本无法替代）

| 事项 | 时间点 |
|---|---|
| 币安后台 API key 白名单加新 IP | 迁移当天第一步（可并存旧IP） |
| 入金决策 | **强烈建议迁移完成并验证后再入金** |
| 手机确认报平安电报到达 | 迁移验证第 1 项 |

## 8. 迁移后哨点

- **09-01 周二 12:00 UTC**：选股管线新机首跑，看 `/opt/xnlh/data/logs/universe.log` 尾部无报错
- **09-08 周二**：首次全自动轮换（AAOI 预期被健康门槛踢出，池变化属正常自愈）
- 每天一条报平安电报 = 系统活着；哪天没到 = 先查告警通道再看引擎

## 9. 服务器特有物审计结论（2026-08-23 已做，迁移可放心以本机仓库+四库为源）

- 代码树逐文件 MD5 对比：服务器与本机仓库**完全一致**，唯二例外 = deploy.py（本机更新未提交，无害）与 data/_server_migrate.py（**已回收进本机仓库**）
- venv 依赖：钉版 requirements.txt 10/10 与服务器一致，venv 可完整重建
- 系统级：时区已改 UTC；僵尸 cron.d/xnlh-backup 已删；ubuntu crontab 三条腿即全部计划任务
- /root 下的 tradfi 旧时代文件（sign_tradfi.py、quant_data.duckdb 等）与现行系统无关，不迁移、迁前可打包留存

仓库内配套文档：`quant/docs/SYSTEM_MANUAL.md`（系统全貌与运维手册）。
