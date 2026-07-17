# SMC 量化系统部署指南

## 一、文件清单

### 核心文件
```
D:\XNLH\quant\
├── run.py                    # 主程序
├── config.py                 # 配置
├── logger.py                 # 日志
├── notifier.py               # 通知
├── position_monitor.py       # 持仓监控
├── requirements.txt          # Python 依赖
├── .env                      # 环境变量（从 D:\XNLH\.env 复制）
├── engine/
│   ├── __init__.py
│   ├── smc_engine.py
│   ├── signal_manager.py
│   └── risk_manager.py
├── trader/
│   ├── __init__.py
│   ├── base_trader.py
│   ├── okx_trader.py
│   ├── binance_trader.py
│   └── trade_executor.py
├── data/
│   ├── __init__.py
│   └── database.py
├── dashboard/
│   ├── api.py
│   ├── index.html
│   └── *.png (背景图)
└── tests/
    └── test_stress.py
```

### 服务文件
```
smc.service              # 主服务
smc-dashboard.service    # 面板服务
```

### 数据文件
```
/opt/xnlh/.env           # 环境变量
/opt/xnlh/data_hub/market_data.duckdb  # K线数据（从本地同步）
```

## 二、云上目录结构

```
/opt/xnlh/
├── .env                  # 环境变量
├── .venv/                # Python 虚拟环境
├── dca/                  # DCA 系统（不动）
├── smc/                  # SMC 系统（新部署）
│   ├── run.py
│   ├── config.py
│   ├── ...
│   └── logs/
└── data_hub/
    └── market_data.duckdb
```

## 三、部署步骤

### 1. 同步文件到云上

```bash
# 同步 SMC 系统
scp -r D:/XNLH/quant/* ubuntu@43.160.193.84:/opt/xnlh/smc/

# 同步 .env
scp D:/XNLH/.env ubuntu@43.160.193.84:/opt/xnlh/

# 同步 K线数据
scp D:/lianghua/data_hub/market_data.duckdb ubuntu@43.160.193.84:/opt/xnlh/data_hub/
```

### 2. 云上安装依赖

```bash
ssh ubuntu@43.160.193.84

cd /opt/xnlh/smc
/opt/xnlh/.venv/bin/pip install -r requirements.txt
```

### 3. 配置服务

```bash
# 复制服务文件
sudo cp /opt/xnlh/smc/smc.service /etc/systemd/system/
sudo cp /opt/xnlh/smc/smc-dashboard.service /etc/systemd/system/

# 重新加载
sudo systemctl daemon-reload

# 启用服务
sudo systemctl enable smc smc-dashboard
```

### 4. 启动服务

```bash
# 启动 SMC 主服务
sudo systemctl start smc

# 启动 Dashboard
sudo systemctl start smc-dashboard

# 检查状态
sudo systemctl status smc smc-dashboard
```

### 5. 检查日志

```bash
# SMC 日志
tail -f /opt/xnlh/smc/logs/smc.log

# Dashboard 日志
tail -f /opt/xnlh/smc/logs/dashboard.log
```

## 四、配置修改

### 1. 环境变量 (.env)

```bash
# OKX API
OKX_API_KEY=bb191e05-0f39-44c7-aff1-5221e20f1430
OKX_API_SECRET=6BF2EA8A35AE60D0A0248D94F4AE655C
OKX_PASSPHRASE=Dongerssxx.1

# Telegram
TELEGRAM_BOT_TOKEN=8546093011:AAG1GJb_yrvGRpajs3rGfY5oh_-0L8vhYLM
TELEGRAM_CHAT_ID=7667731887

# 代理（新加坡服务器不需要）
# HTTP_PROXY=http://127.0.0.1:7892
```

### 2. config.py

```python
# 交易所选择
EXCHANGE = 'okx'  # 或 'binance'

# OKX 配置（从 .env 加载）
# 币安配置（待填写）
```

## 五、验证清单

- [ ] 文件同步完成
- [ ] 依赖安装成功
- [ ] 服务启动正常
- [ ] Dashboard 可访问
- [ ] API 连接正常
- [ ] 通知发送正常
- [ ] 信号生成正常
- [ ] dry-run 测试通过

## 六、监控

### 查看状态

```bash
# 服务状态
sudo systemctl status smc smc-dashboard

# 日志
tail -f /opt/xnlh/smc/logs/smc.log

# Dashboard
curl http://localhost:5002/api/status
```

### 重启服务

```bash
sudo systemctl restart smc smc-dashboard
```

### 停止服务

```bash
sudo systemctl stop smc smc-dashboard
```

## 七、回滚方案

如果出现问题：

```bash
# 停止 SMC 服务
sudo systemctl stop smc smc-dashboard

# DCA 系统不受影响
sudo systemctl status dca
```

## 八、注意事项

1. **新加坡服务器不需要代理** — 直连 OKX
2. **DCA 系统不要动** — 已经稳定运行
3. **先跑 dry-run** — 确认无误后再切实盘
4. **监控日志** — 前几天密切关注
5. **准备手动平仓** — 随时能自己操作
