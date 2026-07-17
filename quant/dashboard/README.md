# XNLH Dashboard

## 项目结构

```
/opt/xnlh/quant/dashboard/
├── app.py                 Flask 后端
├── templates/
│   └── hub.html           主页面（当前有问题，JS不渲染数据）
└── static/                静态资源（空）
```

## 后端 API（全部正常）

所有 API 返回 JSON，浏览器可直接访问 `http://43.160.193.84:5002/api/xxx`：

| 端点 | 返回 | 说明 |
|------|------|------|
| `/api/overview` | 服务状态、数据库大小、BTC价格 | 系统总览 |
| `/api/system_status` | CPU、内存、磁盘百分比 | 硬件状态 |
| `/api/orderbook` | 11个标的的最新盘口快照 | 实时盘口 |
| `/api/trades` | 交易记录（trading.db） | 交易历史 |
| `/api/reconciliation` | 持仓核对日志 | 系统事件 |
| `/api/research` | Alpha因子库（knowledge.db） | 研究数据 |
| `/api/data_center` | 数据库统计 | 数据仓库 |
| `/api/system_config` | 策略/风控/API配置 | 系统配置 |

## 前端问题

后端 API 全部正常返回数据，但 `hub.html` 的 JS 渲染不出来。

已尝试：
- 逐个 fetch（不用 Promise.all）
- 去掉 Google Fonts
- 加 console.log → 浏览器无输出
- 加可见 debug div → 用户看不到

**可能原因：** 浏览器缓存 / JS语法错误 / fetch API不可用 / 网络超时

## 设计参考

有一个 React TSX 设计稿在本地：`D:\XNLH\xnlh (1).tsx`，暗色终端风格，需要转成纯 HTML。

## 面板需求

**大厅（已完成框架）：**
- 系统状态（CPU/内存/磁盘/服务）
- 实时盘口信号表（11标的 imbalance/价格/信号状态）
- PnL 报表（交易记录汇总）
- 事件日志（核对记录）
- 策略参数显示

**盘口实盘面板（待做）：**
- 实时信号流
- 持仓卡片
- 交易记录表
- 风控状态
- Regime 指示器

**DCA面板（待做）：**
- 独立系统，与盘口策略无关

## 服务器信息

- IP: 43.160.193.84
- SSH: `ssh -p 2222 -i ~/.ssh/xnlh-new ubuntu@43.160.193.84`
- Flask: `http://43.160.193.84:5002`
- 服务: `systemctl restart xnlh-dashboard.service`
