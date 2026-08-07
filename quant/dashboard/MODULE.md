# dashboard/ — Web 面板模块

## 职责
Web 面板: 展示交易状态、持仓、权益曲线、RegimeGate 状态。

## 入口文件
- `app.py` — Flask API 后端
- `templates/terminal_v5.html` — 当前模板 (V5)

## 依赖
- `data/trading_log.db` — 交易日志 (只读)
- 服务器: `/opt/xnlh/dashboard/app.py` (服务加载路径)

## API 列表
| 端点 | 说明 |
|------|------|
| `/api/overview` | 系统总览 |
| `/api/trade_stats` | 交易统计 |
| `/api/equity` | 权益曲线 |
| `/api/position_monitor` | 持仓+TP/SL |
| `/api/regime_gate` | RegimeGate 状态 |
| `/api/trades` | 交易记录 |

## 部署注意
修改代码后必须:
1. 同步到 `/opt/xnlh/dashboard/app.py` 和 `/opt/xnlh/quant/dashboard/app.py`
2. `rm -rf /opt/xnlh/dashboard/__pycache__`
3. `sudo systemctl restart xnlh-dashboard`

## 禁止事项
- 不写入交易数据库 (只读)
- 不在面板中硬编码策略参数 (从 API 获取)
