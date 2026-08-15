# XNLH Dashboard

> 当前版本: V5 (terminal_v5.html)

## 模板版本

| 版本 | 文件 | 状态 |
|------|------|------|
| V5 (当前) | `templates/terminal_v5.html` | 活跃 |
| V4 (回退) | `templates/terminal_v4.html` | 保留 |
| V2/V3 | `templates/archive20260804/` | 已归档 |

## 后端 API

| 端点 | 返回 | 说明 |
|------|------|------|
| `/api/overview` | 服务状态、数据库大小 | 系统总览 |
| `/api/trade_stats` | 交易统计 | 胜率/PnL |
| `/api/equity?limit=N` | 权益曲线 | 资金曲线图 |
| `/api/position_monitor` | 持仓+TP/SL | 持仓监控 |
| `/api/risk_status` | 风控熔断状态 | 回撤/连亏/日亏 |
| `/api/trades` | 交易记录 | 交易历史 |
| `/api/signals` | 信号记录 | 去重+归一化 |
| `/api/factors` | 实时信号面板 | 镜像 alpha_engine |
| `/api/market_radar` | 标的市场雷达 | SNDK/SPCX |
| `/api/price_history` | 近 48 根 1H close | 价格趋势图 |
| `/api/system_status` | 硬件+服务状态 | CPU/内存/磁盘 |

## 三级轮询

- pollFast (5s): 持仓/权益
- pollMedium (10s): 交易/信号
- pollSlow (60s): 服务状态/系统信息

## 部署

```
修改代码后必须:
  1. 同时更新 /opt/xnlh/dashboard/app.py 和 /opt/xnlh/quant/dashboard/app.py
  2. rm -rf /opt/xnlh/dashboard/__pycache__
  3. sudo systemctl restart xnlh-dashboard
```
