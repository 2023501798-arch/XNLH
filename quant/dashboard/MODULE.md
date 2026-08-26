# dashboard/ — Web 面板模块

## 职责
Web 面板: 提供实盘交易状态、在场持仓监控、权益曲线、风控熔断进度、动态池市场行情与真·实时跳价展示。

## 入口文件
- `app.py` — Flask API 后端 (端口: 5002)
- `templates/terminal_v6.html` — 前端生产模板 (V6.4)

## 运行时与依赖
- 数据库:
  - `data/trading_log.db` — 交易日志、持仓、权益、活跃池 `pool_symbols` (只读)
  - `data/alpha_os.db` — 1H K 线行情 (只读)
  - `data/universe.db` — 选股池状态与元数据 (只读)
- 外部流:
  - 浏览器直连: `wss://fstream.binance.com/ws/<symbol>@aggTrade` (逐笔跳价)
- 服务器运行时路径: `/opt/xnlh/quant/dashboard/`

## 核心设计规范
1. **纯只读原则**：严禁向任何数据库执行写入破坏性操作；
2. **标的自适应**：严禁硬编码标的，所有组件从 `pool_symbols` 动态继承；
3. **真实驱动**：服务状态灯由 Systemd 真实活性与数据新鲜度驱动，杜绝假灯与占位符；
4. **含费净额**：收益统计与弹窗 Toast 一律以扣除手续费后的真实净额为准。

