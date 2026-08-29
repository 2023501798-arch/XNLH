# 服务器迁移 Runbook（✅ 2026-08-29 已执行完成并验收）

> **执行结果 (08-29)**: 迁移完成, 我方 SSH 实测验收全绿 — 新机双服务 active / 四核心文件 MD5=本地 /
> 数据鲜活 / 净值 514.52 与迁前一致 (零资金事件) / 腾讯旧机已断火 (服务 inactive + cron 清零)。
> 迁移后增量: deploy.py HOST 已改新机 (0111e3a); 面板 5002 公网开放且凭据已轮换 (.env Xnlh-k7Qm2vR9)。
> 本 runbook 转为历史存档, 日常运维见 SYSTEM_MANUAL.md。

> 目标：整系统从 43.160.193.84 迁到新服务器，停机窗口 ≤ 1 小时，迁移后全门禁验证通过。
> 原则：**未入金状态迁移 = 零资金风险**；若已入金，窗口必须选 06:00-13:00 UTC 双市空仓段。

## 〇、迁移前前置检查（新服务器到位后立即做，最迟 28 号）

1. **出网连通性（可能一票否决）**：新服务器必须能直连币安 fapi（现机可以）。
   `curl -s -m 10 https://fapi.binance.com/fapi/v1/ping` 返回 `{}` 才算过。
   国内地域机房大概率不通——不通就换地域，别硬迁。
   同时测 Telegram：`curl -s -m 10 https://api.telegram.org` 有响应即可。
2. **币安 API key IP 白名单**：迁移当天在币安后台把新 IP 加进白名单（可先并存旧 IP）。
   不加的后果：所有签名请求 -2015 拒绝，引擎 fail-closed 停摆。只能手动做。
3. 给操作机 SSH 信息（IP/端口/账号），公钥放新机。
4. 旧服务器全量备份拉回本地：`/opt/xnlh/data/*.db`（trading_log / alpha_os / universe / stock_perp ~172MB）。

## 一、新服务器备机（首次 ~20-30 分钟，可 28 号提前做完）

```bash
# 1) ubuntu 用户 + 免密 sudo + SSH 公钥（若云厂商默认提供可跳过）
# 2) 目录
sudo mkdir -p /opt/xnlh/data/logs && sudo chown -R ubuntu:ubuntu /opt/xnlh
# 3) Python + venv（代码 3.11/3.12 双兼容，装完以导入冒烟为准）
sudo apt update && sudo apt install -y python3.11 python3.11-venv   # 或用发行版自带
python3.11 -m venv /opt/xnlh/.venv
/opt/xnlh/.venv/bin/pip install -r requirements.txt   # 钉版清单 (ccxt==4.5.51 ...)
# 4) .env：从旧机直接 scp（含币安/测试网/Telegram/面板凭证）
# 5) systemd 三单元（仓库自带）
sudo cp quant/xnlh-*.service /etc/systemd/system/ && sudo systemctl daemon-reload
# 6) 时钟 + 时区 (2026-08-23 教训: 旧机曾为 Asia/Shanghai, cron "12:00" 实际 04:00 UTC 触发,
#    引擎重载撞进韩股持仓时段。新机第一步设 UTC!)
sudo timedatectl set-timezone UTC
sudo systemctl enable --now systemd-timesyncd
# 7) 安全组：开 SSH 端口；5002 面板端口建议只对操作机 IP 白名单放行
```

## 二、部署（~10 分钟）

本地改 `deploy.py` 的 `HOST` 为新服务器 → `python deploy.py --full`：
整树上传 + 三库上传 + MD5 校验 + master_fetch/data_refresh + 新鲜度门禁 + cron 三条腿（周二选股 / 周二引擎重载 / **心跳每 5 分钟**）+ 服务重启。

## 三、迁移验证（~10 分钟，全部过才算迁完）

1. `healthcheck.py` 全绿
2. `fresh_start_audit.py` G1-G6 全 PASS
3. 心跳：等一个 5 分钟 tick，heartbeat.log 出现 `[OK]`，手机收到当日报平安电报
4. 面板 :5002：TRADING POOL 五标的 / 信号 / 倒计时 / ROTATION 面板正常
5. 手动跑一次 `fetch_realtime_klines` 口径检查：alpha_os 最新 bar ≤ 90 分钟（心跳自动判）

## 四、旧服务器退役（立即做，防双机并行）

**两台机器同时跑引擎/选股 = 同时交易/写库，绝对禁止。**
迁移验证通过后立刻在旧机：`sudo systemctl disable --now xnlh-real xnlh-dashboard` +
`crontab -r -u ubuntu`（或注释全部行）。**保留旧机数据 1-2 周**作回滚兜底，稳定后再注销。
币安白名单届时移除旧 IP。

## 五、迁移后首个哨点

- **09-01 周二**：选股管线在新机首跑（12:00 UTC），当天看一眼 universe.log。
- **09-08 周二**：首次全自动轮换在新机发生。

## 陷阱速查（按杀伤力）

| 陷阱 | 后果 | 对策 |
|---|---|---|
| 币安 IP 白名单没更新 | 全线停摆 | 迁移当天第一步，可新旧 IP 并存 |
| 新机出网连不上币安 | 方案否决 | 前置检查 curl fapi ping |
| 双机并行 | 重复交易/写库打架 | 旧机立即 disable+crontab -r |
| 已入金带仓迁移 | 迁移窗口持仓风险 | 最好先迁后入金 |
| 时钟漂移 | K 线对齐/会话判定错 | timesyncd 启用 |
| **新机时区不是 UTC** | **cron 全部偏移 (SGT 默认+8), 引擎重载撞持仓时段** | **备机第一步 timedatectl set-timezone UTC** |
| Python 版本差异 | 依赖不兼容 | 钉版 requirements + 导入冒烟门禁拦 |
