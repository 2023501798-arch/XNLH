# 腾讯云服务器使用指南

## 服务器信息

| 项目 | 值 |
|------|-----|
| IP | 43.160.193.84 |
| 系统 | Ubuntu 24.04 LTS |
| CPU/内存 | 1 核 / 961 MB |
| 磁盘 | 40 GB（已用 13 GB） |
| 用户 | ubuntu |

---

## SSH 连接

### 方式一：SSH 别名（推荐）

本地 SSH 配置 `~/.ssh/config` 已配置好别名：

```
Host xnlh
    HostName 43.160.193.84
    User ubuntu
    Port 22
    IdentityFile ~/.ssh/xnlh-new
```

直接连接：

```bash
ssh xnlh
```

### 方式二：IP 连接

```bash
ssh ubuntu@43.160.193.84 -i ~/.ssh/xnlh-new
```

### Windows PowerShell

```powershell
ssh ubuntu@43.160.193.84
```

密钥文件 `xnlh-new` 需放在 `~/.ssh/` 目录下。

---

## 文件传输

### 本地 → 服务器

```bash
# 单文件
scp 本地文件 xnlh:/目标路径/

# 整个目录
scp -r 本地目录/ xnlh:/目标路径/

# 示例：上传 DCA 代码
scp -r D:\XNLH\dca\*.py xnlh:/opt/xnlh/dca/
```

### 服务器 → 本地

```bash
scp xnlh:/opt/xnlh/dca/logs/dca.log ./
```

---

## DCA 定投系统

### 面板地址

http://43.160.193.84:5001/

浏览器直接打开，可查看：
- 总投入 / 买入次数 / 盈亏
- 持仓详情（价格、均价、数量）
- 资金曲线图
- 买入记录表
- 系统日志
- 启动/停止按钮

### 代码目录

```
/opt/xnlh/dca/
├── .env                  # API 密钥（OKX + Telegram）
├── config.py             # 策略参数
├── dca_engine.py         # OKX 交易引擎
├── notifier.py           # Telegram 通知
├── equity_tracker.py     # 资金曲线记录
├── dashboard_server.py   # Flask 面板服务
├── run.py                # 入口脚本
├── heartbeat.py          # 心跳检测
├── dashboard/
│   ├── index.html        # 前端页面
│   └── bg.jpg            # 背景图
├── state/                # 运行状态
│   ├── dca_state.json    # 交易状态
│   ├── equity_log.json   # 资金曲线
│   └── paused            # 暂停标志文件
└── logs/                 # 日志
    ├── dca.log
    └── heartbeat.log
```

### Python 虚拟环境

```bash
/opt/xnlh/.venv/bin/python
```

---

## 常用命令

### DCA 服务管理

```bash
# 查看状态
sudo systemctl status dca

# 启动服务
sudo systemctl start dca

# 停止服务
sudo systemctl stop dca

# 重启服务
sudo systemctl restart dca

# 查看实时日志
sudo journalctl -u dca -f
```

### 通过面板控制（不需要 SSH）

```bash
# 暂停（保留服务，停止买入）
curl -X POST http://43.160.193.84:5001/api/stop

# 恢复
curl -X POST http://43.160.193.84:5001/api/start

# 健康检查
curl http://43.160.193.84:5001/api/health
```

### 手动运行

```bash
# 单次检查（不循环）
ssh xnlh "cd /opt/xnlh/dca && /opt/xnlh/.venv/bin/python run.py"

# 查看持仓
ssh xnlh "cd /opt/xnlh/dca && /opt/xnlh/.venv/bin/python run.py --status"

# 回测
ssh xnlh "cd /opt/xnlh/dca && /opt/xnlh/.venv/bin/python run.py --backtest"
```

### 查看日志

```bash
# DCA 日志（最近 50 行）
ssh xnlh "tail -50 /opt/xnlh/dca/logs/dca.log"

# 心跳日志
ssh xnlh "tail -20 /opt/xnlh/dca/logs/heartbeat.log"

# 实时跟踪日志
ssh xnlh "tail -f /opt/xnlh/dca/logs/dca.log"
```

### 心跳检测

Cron 每 5 分钟自动运行，检查面板是否存活。

```bash
# 查看 cron
ssh xnlh "crontab -l"

# 手动执行
ssh xnlh "cd /opt/xnlh/dca && /opt/xnlh/.venv/bin/python heartbeat.py"
```

---

## 启动系统

当准备好开始定投时：

1. **充值 USDT** 到 OKX 交易账户
2. **通过面板启动**：打开 http://43.160.193.84:5001/，点击"启动"按钮
3. 或通过命令：
   ```bash
   curl -X POST http://43.160.193.84:5001/api/start
   ```

---

## 修改参数

### 修改定投金额 / 汇率

```bash
ssh xnlh "nano /opt/xnlh/dca/config.py"
# 修改后重启服务
ssh xnlh "sudo systemctl restart dca"
```

### 修改 Telegram 通知

```bash
ssh xnlh "nano /opt/xnlh/dca/.env"
```

---

## 注意事项

- 面板无认证，任何知道 IP 的人都能访问
- `.env` 包含 OKX API 密钥，权限 600，不要外泄
- 状态文件用原子写入（tmp → rename），断电不会损坏
- 系统暂停通过 `state/paused` 标志文件控制，不是停止 systemd 服务
