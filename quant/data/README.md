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

| 数据库文件 | 体积 | 上游来源 | 写入方 / 采集器 | 职责与已知风险 |
|:---|:---:|:---|:---|:---|
| **`alpha_os.db`** | ~436 MB | Binance fapi ＋ Hyperliquid（双源并存） | `data/master_fetch.py`<br>`data/data_cleaner.py`<br>`hl/feed_watch.py`<br>`scripts/backfill_hl_history.py` | **生产引擎主库**。<br>⚠️ 2026-09-12 割接后由 HL 增补，存在两种上游并存（详见下方表级血缘）。 |
| **`hyperliquid_1h.db`** | ~208 MB | Hyperliquid L1 API (`candleSnapshot`) | `hl/feed_watch.py`<br>(`FeedWatcher.sync_candles_to_db`) | **HL 原生 24/7 行情库** (265+ 标的)。<br>投研回测与实盘信号同源，基准回测官方数据源。 |
| **`stock_perp.db`** | ~189 MB | Binance fapi (`TRADIFI_PERPETUAL`, 1H) | `universe/data_refresh.py`<br>(`refresh_stock_perp`) | 144 只股票型永续长周期历史行情。<br>⚠️ 原更新器已废弃，曾冻结于 2026-08-20，仅供离线参考。 |
| **`universe_hl.db`** | ~1 MB | Hyperliquid | `universe/hyperliquid_selector.py` 等 | **现役选股宇宙库**。<br>包含 `asset_scores`、`context_features`、`rolling_eval`、`symbols`。 |
| **`trading_log.db`** | ~5 MB | 生产运行时自产 | `run_real.py`<br>`hl/broker.py`<br>`trading/engine.py` | **实盘唯一运行账本**。<br>包含逐笔订单、平仓单 (`trades`)、净值快照 (`equity`)、持仓、当前池与风控镜像。 |
| **`signal_audit.db`** | <1 MB | 生产运行时自产 | `hl/signal_auditor.py` | **信号同源审计台账**。<br>记录实盘运行时逐 cycle 计算的双模式开平仓信号与指标快照。 |
| **`market_summary.db`** | <1 MB | 生产运行时自产 | `scripts/sync_market_data.py` | 市场分钟级切片摘要。 |
| **`crypto_perp.db`** | 0 MB | Binance fapi (PERPETUAL 加密) | `data/fetch_crypto_perp.py` | 🔴 **空库**。脚本注释标明本机受地域屏蔽 (HTTP 451)，需在新加坡服务器执行。 |
| **`universe.db`** | 0 MB | — | `universe/registry.py` 等（历史遗留） | 🔴 **空库 (0 MB)**。已被 `universe_hl.db` 取代，不再作为生产依据。 |

### `alpha_os.db` 核心表级血缘明细

| 表名 | 行数规模 | 上游来源 | 写入方 | 状态与审计备注 |
|:---|:---:|:---|:---|:---|
| `ohlcv_15m` | ~1.3M 行 | Binance fapi (`klines 15m`, TRADIFI_PERPETUAL) | `data/master_fetch.py` | 正常维护 |
| `ohlcv_1h` | ~1.1M 行 | Binance fapi → **2026-09-12 割接后改为 HL candleSnapshot** | `feed_watch.py`<br>`backfill_hl_history.py` | **割接混合表**：09-12 之前为 Binance 源，之后为 HL 源 |
| `ohlcv_1d` | ~46k 行 | Binance fapi (`klines 1d`) | `data/master_fetch.py` | 日线基准 |
| 🔴 `ohlcv_us_1d` | ~30k 行 | 来源不明！ | 全仓检索无写入方 | ❓ 疑早期三方 vendor 导入或已删除脚本，**禁止新策略依赖** |
| 🔴 `ohlcv_us_1h` | 0 行 | 来源不明！ | 全仓检索无写入方 | ⚠️ 空表 |
| `shadow_*` | 0 行 | 生产 shadow 模块 | — | 占位表（空） |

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

