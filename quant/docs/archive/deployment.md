# 部署指南

> 最后更新: 2026-08-04 (V14)

## 服务器信息

| 项目 | 值 |
|------|-----|
| IP | 43.160.193.84 |
| 系统 | Ubuntu |
| SSH | `ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84` |
| Python | 3.11 |
| 项目路径 | /opt/xnlh/ |
| 交易引擎路径 | /opt/xnlh/trading/ (非 /opt/xnlh/quant/trading/) |
| 面板路径 | /opt/xnlh/dashboard/ (服务加载路径) |
| 面板Git路径 | /opt/xnlh/quant/dashboard/ (需同步) |
| 数据路径 | /opt/xnlh/data/ |

## 服务状态

| 服务 | 状态 | 频率/端口 | 功能 |
|------|------|-----------|------|
| xnlh-real | ✅ 运行中 | 每10秒 | 实盘交易引擎 |
| xnlh-data | ✅ 运行中 | 每5分钟 | 数据采集 (OHLCV/OI/Funding) |
| xnlh-dashboard | ✅ 运行中 | 端口5002 | Web面板 |
| dca | ⏸️ 暂停 | — | DCA定投 |

## SSH 连接

```bash
ssh -i ~/.ssh/xnlh-new ubuntu@43.160.193.84
```

## 部署流程

1. 本地修改代码并测试
2. SCP 上传到服务器
3. 重启 systemd 服务
4. 检查日志确认运行正常

## 文件路径映射

```
本地 d:\XNLH\quant\trading\engine.py
  → 服务器 /opt/xnlh/trading/engine.py (不是 /opt/xnlh/quant/trading/)

本地 d:\XNLH\quant\dashboard\app.py
  → 服务器 /opt/xnlh/dashboard/app.py (服务加载路径)
  → 服务器 /opt/xnlh/quant/dashboard/app.py (Git 仓库路径, 需同步)
```

## 服务管理

```bash
# 查看状态
sudo systemctl status xnlh-real xnlh-data xnlh-dashboard

# 重启
sudo systemctl restart xnlh-real

# 查看日志
tail -f /opt/xnlh/data/logs/trading.log
tail -f /opt/xnlh/data/logs/dashboard.log
tail -f /opt/xnlh/data/logs/datacollect.log
```

## 面板部署 (重要)

```
修改代码后必须:
  1. 同时更新 /opt/xnlh/dashboard/app.py 和 /opt/xnlh/quant/dashboard/app.py
  2. rm -rf /opt/xnlh/dashboard/__pycache__
  3. sudo systemctl restart xnlh-dashboard
```

## 日志路径

| 日志 | 路径 |
|------|------|
| 交易引擎 | /opt/xnlh/data/logs/trading.log |
| 面板 | /opt/xnlh/data/logs/dashboard.log |
| 数据采集 | /opt/xnlh/data/logs/datacollect.log |

## 备份

- 每天凌晨3点自动备份
- 保留7天

## 告警

- Telegram Bot (信号/开仓/平仓/错误/每日报告)

## 注意事项

- API Key 存储在 `.env` 文件中，不要提交到代码库
- 修改前先在本地验证，再部署到服务器
- 服务器路径用 `/opt/xnlh/trading/` 而非 `/opt/xnlh/quant/trading/`
