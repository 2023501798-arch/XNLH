---
doc_id: MOD-006
title: 实时作战监控面板 (terminal_v6)
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-11T06:30:00Z
supersedes: null
related:
  - quant/README.md
---

# XNLH Web Dashboard (terminal_v6)

> 当前版本: **V6.4** (`templates/terminal_v6.html`)  
> 运行端口: **5002** (Systemd: `xnlh-dashboard.service`)

---

## 一、架构与核心改进

### 1. 浏览器直连 WebSocket 真·实时价格跳动 (`V6.4`)
* **直连通道**：前端按 venue 切换行情流 —— **现役 Hyperliquid**：`wss://api.hyperliquid.xyz/ws`
  （订阅 `allMids` 主 DEX + `xyz` DEX，账户态 `webData2`）；币安 `aggTrade` 分支为遗留保留。
* **零延迟更新**：逐笔成交价格直写前端 `LIVE_WS_PRICES` 缓存，并在 `fetchPositionMonitor` 数据入口优先覆盖服务端价格，实现持仓盈亏、行情表格的**亚秒级实时跳动**；
* **断线自动兜底**：8 秒无心跳自动断开并平滑回退到后端 REST 轮询价，永不掉线。

### 2. 响应时延全面提速
* **`pollFast` (2s)**：持仓、权益、未平仓实时盈亏（从 5s 提速至 2s）；
* **后台价格抓取线程 (1.5s)**：`app.py` 中 `_fetch_prices_loop` 线程以 1.5s 频率批量查询 ccxt tickers，最坏延迟由 8s 压至 3.5s 以内；
* **`pollMedium` (10s)**：交易历史表、最新信号记录、市场雷达；
* **`pollSlow` (60s)**：系统硬件资源、服务运行状态。

### 3. 随标的池动态自适应 (Adaptive Pool)
* **零硬编码**：标的完全跟随 `trading_log.db: pool_symbols` 表（60s 缓存），换池后前端与后端自动装载新标的，无需手工修改任何前端代码。

### 4. 收益口径与账本 100% 对齐 (`V6.4.3`)
* **Toast 弹窗净额口径**：平仓卡片收益与账本完全对齐为**扣除手续费后的净收益**（含费净额），消灭卡片与战报的显示口径失真。

---

## 二、三区制 UI 布局

| 区域 | 包含组件 | 功能 |
|:---|:---|:---|
| **作战区** | Top Bar / Phase Bar / Stats Bar / Equity Chart / Position Cards / Risk Badges | 实时战况、持仓盈亏、风控熔断进度条、连亏计数 |
| **交易区** | Trades History / Signal Matrix / MARKETS Table (价格+涨跌+量能+Sparkline) | 逐笔账单、出场原因徽章、实时跳价行情 |
| **系统区** | System Overview / Service Status Lights / Log Viewer / Universe Pool Info | 硬件负载、服务守护灯（真实状态驱动）、日志流 |

---

## 三、后端核心 API 列表

| 端点 | 方法 | 说明 |
|:---|:---|:---|
| `/api/overview` | GET | 标的池、系统状态、当前时间 |
| `/api/position_monitor` | GET | 实时在场持仓、未平仓盈亏、开仓时间与 TP/SL |
| `/api/equity?limit=N` | GET | 历史权益曲线数据点 |
| `/api/trade_stats` | GET | 胜率、总盈亏、利润因子 (Profit Factor)、总交易数 |
| `/api/risk_status` | GET | 日内回撤、连亏计数、风控熔断状态 |
| `/api/trades` | GET | 逐笔实盘成交记录（含出场类型与真实持仓时间） |
| `/api/signals` | GET | 去重后的有效策略信号 |
| `/api/factors` | GET | 实时 1H 因子值镜像 |
| `/api/market_radar` | GET | 活跃标的市场雷达与 1H 趋势数据 |
| `/api/system_status` | GET | CPU / 内存 / 磁盘 / Systemd 服务真实活性 |

---

## 四、运维与部署

* **唯一运行时路径**：`/opt/xnlh/quant/dashboard/`
* **模板文件**：`/opt/xnlh/quant/dashboard/templates/terminal_v6.html`
* **部署规范**：
  ```bash
  # 本地修改后执行部署
  python quant/scripts/deploy.py
  # 重启服务
  sudo systemctl restart xnlh-dashboard
  ```

---

## 🛡️ 五、核心设计规范与只读铁律

1. **纯只读原则**：面板端严禁向任何数据库（`trading_log.db` / `alpha_os.db` / `universe.db`）执行写入或修改操作。
2. **标的自适应**：严禁硬编码任何标的代码，所有前端组件完全从 `pool_symbols` 动态继承与渲染。
3. **真实驱动**：服务状态灯由真实的 Systemd 活性探针与数据新鲜度驱动，杜绝假灯与占位符。
4. **含费净额口径**：收益统计与开平仓 Toast 提示一律以扣除手续费后的真实净额为准，杜绝口径失真。


