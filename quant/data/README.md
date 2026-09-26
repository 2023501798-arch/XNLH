---
doc_id: MOD-007
title: 数据管理与时序存储子系统
type: module
status: active
owner: quant-team
created_utc: 2026-08-20T00:00:00Z
updated_utc: 2026-09-21T18:10:00Z
supersedes: null
related:
  - quant/README.md
---

# quant/data/ — 数据管理与时序存储子系统

> **核心铁律**: 任何新模块严禁手写 `INSERT INTO ohlcv_*` 或裸 SQL 乱序直查，必须统一经由 `market_store.py` 读写。
> **时序单调性**: 字符串排序必须 100% 等同于时间物理排序 (`YYYY-MM-DD HH:MM:SS` UTC 空格格式)。
> **物理存储与软链接拓扑**:
> - 真实 SQLite 数据库单一事实源位于平台根目录 `data/`（如 `data/alpha_os.db`、`data/trading_log.db`）；
> - `quant/data/` 目录下的同名 `.db` 文件均为指向根目录 `../../data/` 的相对软链接（向后兼容传统路径引用），严禁脱钩自建同名实体库。

---

## 🏛️ 一、架构与数据流向

```
  [Binance FAPI]       [Hyperliquid L1]       [Yahoo Finance]        [实盘运行时]
 (TradFi / Crypto)      (Info/candleSnap)    (chart API adjclose)   (Engine/Broker)
    ⚠ 已退役 (2026-09)          │                      │                    │
         │                     ▼                      ▼                    ▼
         │              feed_watch.py         sleeve_fetch.py       engine.py / broker
         │           backfill_hl_history
         │                     │                      │                    │
         ├──────────────┬──────┘                      │                    │
         ▼              ▼                             ▼                    ▼
    alpha_os.db  hyperliquid_1h.db             沙盒 raw10y/          trading_log.db
   (HL 原生)       (HL 原生 1H)             (10Y 复权现货)         (实盘核心账本)
```

---

## 📦 二、数据库血缘全景注册表 (2026-09-21 云端实测)

> 核验方法: 云端 `find`/`du` + 逐库建表与行数清单 + 全仓 SQL 读写方交叉 (`INSERT`/`SELECT` grep)。
> **判定口径: 每个库只有一个写入方, 其余全部是读者 —— 出现"第二写入方"或"有人读没人写"即为异常。**

### 生产云端 5 个活跃库

| 库 | 体积 | 内容 (表 · 行数) | **写入方 (单一)** | 读者 | 更新频率 |
|:---|--:|:---|:---|:---|:---|
| **`data/trading_log.db`** | 3.4 MB | 实盘账本 9 表: equity(1.7万) · trades(7) · signals(1120) · position_snapshots(4147) · shadow_state(15) · signal_context · event_log(5491) · event_log_archive · pool_symbols(5) | **`xnlh-real`** (Rust 引擎) + 周二桥接写池 | 引擎自身 · 面板 · `xnlh-ops`(doctor/fills/report/heartbeat/preflight/signals) · 本地对账工具 | 秒~小时 |
| **`quant/universe/universe.db`** | 3.8 MB | 选股库 7 表: symbols(119) · asset_scores(2205) · rolling_eval(7836) · context_features(2163) · state_log(330) · kv · daily_reports(8) | **`run_daily`** (Python, 每周二 12:15 UTC) | 面板 · 选股管线自身 · 本地门禁与研究 | 周级 |
| **`data/alpha_os.db`** | 85 MB | 引擎主行情 2 表: `ohlcv_1h`(27.9 万行 · 108 标的) · feed_sync_meta | **`xnlh-real`** 整点 FeedSync（+ `xnlh-ops breadth --refresh` 每日 12:15） | 引擎(算信号) · 本地回测(同步副本) | 小时级 |
| **`data/hyperliquid_1h.db`** | 223 MB | 选股全宇宙 2 表: `ohlcv_1h`(116 万行 · 370 标的) · symbol_universe(416) | **`xnlh-ops refresh`** (周二管线内) | 选股数据层 · Rust 选股孪生(evaluate/score) · 研究 | 周级 |
| **`data/backup/`** | 28 MB | 每日 3:00 全库 `.backup` 轮转 (trading_log + universe, 保留 13 天) | cron | 灾难恢复 | 日级 |

### 冻结归档 (只读; 严禁回迁生产)

| 文件 | 体积 | 内容 | 说明 |
|:---|--:|:---|:---|
| ~~`archive/binance_tradifi.db`~~ | — | 币安历史全量 (15m/1h/1d 各表) | ⚠ **2026-09-21 实测：本机不存在**（`archive/` 总占用仅 7.7 MB，253 MB 库不可能在其中）。2026-09-14 分库迁出的该文件已不在磁盘、也未入 git → **视为已丢失**，勿再作为离线研究数据源引用 |
| ~~`data/backup/trading_log_binance_final_20260912.db`~~ | — | 割接日币安账本终版快照 | ⚠ **实际位置已变**：`data/backup/` 本机为**空目录**；该快照实存于 **`archive/data_backup/trading_log_binance_final_20260912.db.gz`（2.7 MB，gzip）**，同目录另有 `universe.db.bak_20260912`（3.1 MB） |

### 原始采集目录 (非 DB; `.jsonl.gz` 按 标的/小时 分片)

> **2026-09-21 实测：下表描述的体积/路径是「云端」布局，本机一个都不成立。**
> `data/market_data/`、`data/trades/`、`quant/data/market_summary.db` 在本地开发机**均不存在**；
> 现役 L2 分片只有一份，在 **`quant/research/hanging_garden/data/l2_market/`（110 MB / 8 标的 / 09-13→09-18）**，
> 且其 `l2_clean/` Parquet 产物层已空（详见 `quant/research/hanging_garden/L2_DATA_DICT.md` 现状块）。

| 目录 | 体积（云端，本机实测=0） | 内容 | 写入方 | 消费者 | TTL |
|:---|--:|:---|:---|:---|:---|
| 云端 `/opt/xnlh/data/market_data/` | 398 MB (3640 片) | L2 盘口深度 (5s 快照 · 5 档) | `xnlh-market-collector` (systemd) | `sync_market_data.py` rsync → **本地 `quant/data/market_data/`** → 聚合 `quant/data/market_summary.db`（**两者本机均未生成**） | 14 天 |
| 同上 | 218 MB (2020 片) | 逐笔成交流 (公开 WS) | 同上 (同一进程) | 研究脚本 (`probe_trades.py`) | 14 天 |

> **写入方共四个**: `xnlh-real` · `xnlh-ops` · `run_daily` · `xnlh-market-collector`；其余全部只读。总占用 ~1.4G / 40G。
> 本地开发机的 `quant/data/*.db` 为软链桥接或本地工具库 (`market_summary.db` 等), 数据真源在根级 `data/`。

### 历史退役 (勿复活)

- `stock_perp.db` (币安股票永续, 冻结于 2026-08-20) — 随币安退役删除
- `signal_audit.db` / `universe_hl.db` — Python 时代产物, 已不存在
- `strategy_config` 表 — 2026-09-21 删除 (写方仅退役引擎; 面板参数卡改接 `presets` 权威预设)
- ⚠️ **同名跨库陷阱**: `daily_reports` 在 `universe.db`(活表, 周二轮换写) 与 trading 侧同名 —— 判定表生死**必须同时看库名**

---

## 🧪 三、沙盒研究数据血缘 (`quant/research/lindongbao/data/`)

| 目录 / 文件 | 体积 | 上游来源 | 抓取器 / 生成脚本 | 状态与纪律 |
|:---|:---:|:---|:---|:---|
| **`raw10y/`** | 7.3 MB | ⭐ Yahoo Finance (`chart API` + `period1/period2` 10年窗口 + `adjclose` 复权) | `quant/research/lindongbao/sleeve_universe_fetch.py --recent 10` | **现役研究数据**：包含 24 只核心美股/ETF 10 年真实复权日线。 |
| **`hl_universe_spot_10y.csv`** | 7.4 MB | 同上（全量合并版） | `quant/research/lindongbao/sleeve_universe_fetch.py` | 现役研究数据汇总。 |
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

