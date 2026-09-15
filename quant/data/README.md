---
doc_id: MOD-007
title: 数据管理与时序存储子系统
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-14T10:30:00Z
supersedes: null
related:
  - quant/README.md
---

# quant/data/ — 数据管理与时序存储子系统

> **核心铁律**: 任何新模块严禁手写 `INSERT INTO ohlcv_*` 或裸 SQL 乱序直查，必须统一经由 `market_store.py` 读写。
> **时序单调性**: 字符串排序必须 100% 等同于时间物理排序 (`YYYY-MM-DD HH:MM:SS` UTC 空格格式)。

---

## 🏛️ 一、架构与数据流向

```
  [Binance FAPI]       [Hyperliquid L1]       [Yahoo Finance]        [实盘运行时]
 (TradFi / Crypto)      (Info/candleSnap)    (chart API adjclose)   (Engine/Broker)
         │                     │                      │                    │
         ▼                     ▼                      ▼                    ▼
  master_fetch.py        feed_watch.py      sleeve_fetch.py        engine.py / broker
  data_refresh.py     backfill_hl_history         │                        │
         │                     │                      │                    │
         ├──────────────┬──────┘                      │                    │
         ▼              ▼                             ▼                    ▼
    alpha_os.db  hyperliquid_1h.db             沙盒 raw10y/          trading_log.db
   (混合主库)       (HL 原生 1H)             (10Y 复权现货)         (实盘核心账本)
```

---

## 📦 二、数据库血缘全景注册表 (逐库查证)

查证方法：全仓检索写入方，核对模块头注与 URL 常量，代码级固化于 `quant/research/lindongbao/data_inventory.py`。

| 数据库文件 | 体积 | 上游来源 | 写入方 / 采集器 | 职责与定位 |
|:---|:---:|:---|:---|:---|
| **`alpha_os.db`** | ~72 MB | **100% Hyperliquid L1 原生** | `hl/feed_watch.py`<br>`run_real.py` (`_fetch_one_hl`) | **实盘交易引擎唯一主行情库**。<br>已彻底剥离币安死表，仅包含 `ohlcv_1h` (104 个在市 HIP-2 美股，~24.4万行)。由 `FeedWatcher` 纯净喂送。 |
| **`hyperliquid_1h.db`** | ~208 MB | Hyperliquid L1 API (`candleSnapshot`) | `hl/feed_watch.py`<br>(`FeedWatcher.sync_candles_to_db`) | **HL 原生 24/7 全市场行情库** (265+ 标的，~109万行)。<br>投研回测与选股宇宙评分权威数据源，官方基准回测官方主源。 |
| **`binance_tradifi.db`** | ~252 MB | **100% Binance fapi 原生** | 历史归集 (原 `alpha_os` 死表与停更标的) | **币安历史与跨源参考库**。<br>包含 `ohlcv_15m` (135万行)、`ohlcv_us_1h` (45.3万行)、`ohlcv_us_1d` (10.8万行)、`ohlcv_1d` (1.4万行)、`ohlcv_1h` (25.7万行)。供长周期分布分析与研究参考，严禁混入生产实盘。 |
| **`stock_perp.db`** | ~189 MB | Binance fapi (`TRADIFI_PERPETUAL`, 1H) | 历史保留 (冻结于 2026-08-20) | 144 只币安股票永续长周期历史行情，供旧版回测基准做对照参考。 |
| **`universe_hl.db`** | ~1 MB | Hyperliquid | `universe/hyperliquid_selector.py` 等 | **现役选股宇宙库**。<br>包含 `asset_scores`、`context_features`、`rolling_eval`、`symbols`。 |
| **`trading_log.db`** | ~5 MB | 生产运行时自产 | `run_real.py`<br>`hl/broker.py`<br>`trading/engine.py` | **实盘唯一运行账本**。<br>包含逐笔订单、平仓单 (`trades`)、净值快照 (`equity`)、持仓、当前池与风控镜像。 |
| **`signal_audit.db`** | <1 MB | 生产运行时自产 | `hl/signal_auditor.py` | **信号同源审计台账**。<br>记录实盘运行时逐 cycle 计算的双模式开平仓信号与指标快照。 |
| **`market_summary.db`** | <1 MB | 生产运行时自产 | `scripts/sync_market_data.py` | 市场分钟级切片摘要。 |

### `alpha_os.db` 表级现状（已剥离净化）

| 表名 | 行数规模 | 上游来源 | 写入方 | 状态与审计备注 |
|:---|:---:|:---|:---|:---|
| `ohlcv_1h` | ~24.4万 行 (104 标的) | **Hyperliquid L1 原生** | `hl/feed_watch.py` | **100% 纯净**：全量在市 HIP-2 美股，零币安断头残留，每 cycle 增量写入 |

> 注：原死表 `ohlcv_15m`、`ohlcv_us_1h`、`ohlcv_us_1d`、`ohlcv_1d` 及 123 个已停更币安标的已全部迁移至独立的 **`binance_tradifi.db`** 作为历史参考库；原 0 字节空库 `universe.db` 与 `crypto_perp.db` 已物理删除。

---

## 🧪 三、沙盒研究数据血缘 (`quant/research/lindongbao/data/`)

| 目录 / 文件 | 体积 | 上游来源 | 抓取器 / 生成脚本 | 状态与纪律 |
|:---|:---:|:---|:---|:---|
| **`raw10y/`** | 7.3 MB | ⭐ Yahoo Finance (`chart API` + `period1/period2` 10年窗口 + `adjclose` 复权) | `sleeve_universe_fetch.py --recent 10` | **现役研究数据**：包含 24 只核心美股/ETF 10 年真实复权日线。 |
| **`hl_universe_spot_10y.csv`** | 7.4 MB | 同上（全量合并版） | `sleeve_universe_fetch.py` | 现役研究数据汇总。 |
| **`_deprecated/`** | 2.2 MB | ⚠️ Yahoo `range=max`（未复权 + 静默降采样） | 早期旧脚本 | 🔴 **已作废**：未复权导致拆股/分红失真，且静默降采样，**结论一律作废不得引用**。 |

---

## 💻 四、标准数据运维工具

```bash
# 1. 运行数据资产与血缘全清单打印 (自动输出 PROVENANCE 血缘)
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/research/lindongbao/data_inventory.py"

# 2. 检查数据库完整性与时间戳健康状态
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/data/data_cleaner.py status"

# 3. 验证全库数据时序单调性与格式统一
wsl -d Ubuntu-24.04 --cd /mnt/d/XNLH bash -l -c "python quant/scripts/code_check.py"
```

