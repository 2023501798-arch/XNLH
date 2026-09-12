---
doc_id: MOD-007
title: 数据管理与时序存储子系统
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-11T06:43:00Z
supersedes: null
related:
  - quant/README.md
---

# quant/data/ — 数据管理与时序存储子系统

> **最后核验**: 2026-09-11 (code_check 7/7 PASS)  
> **核心铁律**: 任何新模块严禁手写 `INSERT INTO ohlcv_*` 或裸 SQL 乱序直查，必须统一经由 `market_store.py` 读写。

---

## 🏛️ 一、架构与规范

```
  交易所数据源 (Binance FAPI / Hyperliquid Info API)
                          │
                          ▼
            ┌───────────────────────────┐
            │   market_store.py         │  (全仓唯一 K 线读写收口)
            │   - 强制 UTC 空格标准格式 │  (YYYY-MM-DD HH:MM:SS)
            │   - 自动唯一索引幂等去重   │  (uix_ohlcv_1h_sym_ts)
            │   - 时序单调性健康校验     │
            └─────────────┬─────────────┘
                          │
         ┌────────────────┼────────────────┐
         ▼                ▼                ▼
   alpha_os.db      stock_perp.db    trading_log.db
   (生产全宇宙 1H)  (选股历史库)    (实盘核心账本)
```

### 1. 规范化时戳与单调性
- **标准时戳格式**: `YYYY-MM-DD HH:MM:SS`（严格 UTC，空格分隔，严禁混入 ISO `T`、`Z` 或本地时间戳）。
- **时序健康断言**: 字符串排序必须 100% 等同于时间物理排序，经 `assert_monotonic()` 校验无误后方可供策略消费。

### 2. 生产数据保鲜铁律 (Fail-Closed)
- 严禁在陈旧/冻结数据上开仓（吸取 2026-07 历史教训）。
- `run_real.py` 每次循环前执行数据新鲜度检查：标的最新 K 线距离当前时间不得超过 26 小时；若数据过期，触发报警并**强制拦截新开仓，仅允许持仓止盈止损**。

---

## 📦 二、数据库清单与职责

| 数据库文件 | 存储内容 | 读写权限与规范 |
|:---|:---|:---|
| **`alpha_os.db`** | 全市场 206+ 标的的标准 1H K 线 (`ohlcv_1h`) 与大盘宽度数据源。 | 生产只读，每日由选股/数据流水线增量写入。 |
| **`stock_perp.db`** | 144 只美股/韩股股票型永续合约的长周期历史行情 (`ohlcv`)。 | 选股引擎 (`quant/universe/`) 离线评估专用库。 |
| **`trading_log.db`** | **实盘唯一运行账本**：包含 `trades` (逐笔平仓账单)、`orders` (委托记录)、`positions` (持仓)、`equity` (净值快照)、`pool_symbols` (当前生效池) 及 `shadow_state` (风控镜像)。 | 实盘引擎唯一写权限，Web 面板与体检工具只读。 |
| **`universe.db`** | `asset_scores` (标的各期评分)、`rolling_eval` (走步评估结果) 与轮换状态机记录。 | 选股定时任务写入，交易引擎桥接读取。 |
| **`hyperliquid_1h.db`** | Hyperliquid 链上 L1 原生永续合约 1H 历史 K 线库（102+ 标的）。 | HL 离线投研与走步回测专用库。 |

---

## 💻 三、标准数据运维工具

```bash
# 1. 检查数据库完整性与时间戳健康状态
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/data/data_cleaner.py status"

# 2. 验证全库数据时序单调性与格式统一
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/code_check.py"

# 3. 运行全宇宙数据刷新与增量保鲜
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/universe/data_refresh.py"
```
