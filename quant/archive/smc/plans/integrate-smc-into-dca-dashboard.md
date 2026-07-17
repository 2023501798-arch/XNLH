# 计划：将 SMC 量化交易系统集成到 DCA Dashboard

## 概述

将 DCA Dashboard (`D:\lianghua\dca\dashboard\index.html`) 改造为量化交易主面板，集成 SMC 交易系统功能。

## 现状

| 系统 | 后端 | 前端 | 端口 |
|------|------|------|------|
| DCA | Flask (`dashboard_server.py`) | 单文件 HTML + Chart.js | 5001 |
| SMC | FastAPI (`dashboard/api.py`) | Vue 3 + Element Plus | 5002 |

## 方案

**方案 A（推荐）：合并到 DCA Flask**
- 在 `dashboard_server.py` 新增 `/api/smc/*` 端点
- 前端保持单文件 HTML 风格，新增 SMC 页面
- 单端口 5001，无 CORS，部署简单

## 实施步骤

### Phase 1：后端合并

在 `D:\lianghua\dca\dashboard_server.py` 新增：

```
/api/smc/status    - 系统状态（API连接、策略配置）
/api/smc/balance   - 账户余额（OKX实时）
/api/smc/positions - 当前持仓（OKX实时）
/api/smc/signals   - 信号历史（DuckDB）
/api/smc/trades    - 交易记录（DuckDB）
/api/smc/equity    - 权益曲线（DuckDB）
/api/smc/risk      - 风控状态
```

导入 `D:\XNLH\quant` 的 Database 和 OKXTrader。

### Phase 2：前端导航扩展

侧边栏从 3 项扩展为 7 项：

```
DCA 定投
  ├── 总览（已有）
  ├── 买入记录（已有）
  └── 权益曲线（已有）

SMC 量化
  ├── 总览（新增）
  ├── 信号历史（新增）
  ├── 交易记录（新增）
  └── 风控状态（新增）

系统
  └── 日志（已有）
```

### Phase 3：SMC 总览页

- 4 个 metric 卡片：账户权益、可用余额、未实现盈亏、API状态
- 权益曲线（Chart.js，金色主题）
- 最新 5 个信号列表

### Phase 4：信号/交易页

- 信号表格：时间、标的、方向、置信度、入场价、止损、止盈
- 交易表格：时间、标的、方向、张数、成交价、盈亏、持仓时间

### Phase 5：风控页

- Metric 卡片：权益、峰值、回撤、日亏损、连败
- 状态指示：是否允许交易、冷却状态
- 策略参数：标的、杠杆、止损%、止盈%

### Phase 6：轮询优化

- DCA 数据：5 秒刷新
- SMC 数据：30 秒刷新
- 按需请求：只刷新当前可见页面的数据

## 关键文件

| 文件 | 操作 |
|------|------|
| `D:\lianghua\dca\dashboard_server.py` | 新增 SMC API 端点 |
| `D:\lianghua\dca\dashboard\index.html` | 新增 SMC 页面和导航 |
| `D:\XNLH\quant\data\database.py` | 确保查询方法可用 |
| `D:\XNLH\quant\config.py` | 导入策略配置 |

## 注意事项

1. OKXTrader 实例独立：DCA 交易 SPY，SMC 交易 BTC
2. config.py 命名冲突：用完整路径导入
3. 数据库路径：`D:\XNLH\quant\data\quant.db`
4. 信号置信度：strength (1-5) 转换为百分比

## 预计工作量

- Phase 1：30 分钟
- Phase 2-5：2 小时
- Phase 6：30 分钟
- 总计：约 3 小时
