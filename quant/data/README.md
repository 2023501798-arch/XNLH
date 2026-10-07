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

## 📦 二、数据库清单与拓扑注册表 (2026-10-07 实测)

> 核验基准: 2026-10-07 05:48 UTC 一致快照与本地实测 (`os.path.realpath`, schema, 行数, min/max ts)。
> **判定口径**: 每个库只有一个业务写入方，其余均为读者。

### 1. 活跃数据库拓扑与清单

| 逻辑引用 | 真实物理路径 | 是否软链 (指向) | 体积 | 核心表 (行数) | 时间戳格式 | 符号命名风格 | 写入方 |
|:---|:---|:---|--:|:---|:---|:---|:---|
| **`data/alpha_os.db`** | `data/alpha_os.db` | 否 (实体) | 96 MB | `ohlcv_1h` (31.9万) · `feed_sync_meta` (10) | `YYYY-MM-DD HH:MM:SS` (UTC) | **裸名** (`AAPL`, `ARM`, `SKHYNIX`) | `xnlh-real` 整点 FeedSync / `xnlh-ops breadth` |
| **`data/hyperliquid_1h.db`** | `data/alpha_os.db` | **是** (`-> alpha_os.db`) | 96 MB | 同 `alpha_os.db` (本地开发机软链同源) | 同 `alpha_os.db` | **裸名** | 本地同源只读 (云端曾为 223MB 独立库) |
| **`data/trading_log.db`** | `data/trading_log.db` | 否 (实体) | 11 MB | `equity` (2.4万) · `position_snapshots` (5.1万) · `signals` (3220) · `trades` (20) · `pool_symbols` (5) · `shadow_state` (15) · `signal_context` (101) | 混合: 撮合带 ISO 8601 offset, 快照空格隔开 | **裸名** (`ARM`, `KIOXIA`, `NBIS`, `SNDK`) | `xnlh-real` (实盘撮合与风控) + 周二写池 |
| **`quant/universe/universe.db`** | `quant/universe/universe.db` | 否 (实体) | 4.2 MB | `rolling_eval` (8763) · `asset_scores` (2520) · `context_features` (2475) · `symbols` (119) · `state_log` (342) · `daily_reports` (11) | 日频 `YYYY-MM-DD` / 状态表 ISO 8601 | **`XYZ-` 前缀** (`XYZ-AAPL`, `XYZ-ARM`, `XYZ-NVDA`) | `run_daily` (周二 12:15 UTC 轮换) |
| **`quant/data/market_summary.db`** | `quant/data/market_summary.db` | 否 (实体) | 484 MB | `minute_summary` (40.4万) · `_minute_parts` (40.8万) · `_meta_ingested_files` (6752) | `ts_min` (Unix epoch 整秒) | **裸名** (`AAPL`, `AMD`, `DRAM`) | L2 盘口分片离线聚合脚本 |
| **`data/bus-ts.db`** | `data/bus-ts.db` | 否 (实体) | 120 KB | `threads` · `agents` · `state_snapshots` | ISO 8601 UTC | N/A (消息总线状态) | 外部 Harness 协调总线 |
| `quant/data/alpha_os.db` | `data/alpha_os.db` | **是** (`-> ../../data/alpha_os.db`) | 96 MB | 向后兼容软链 | - | - | - |
| `quant/data/hyperliquid_1h.db`| `data/alpha_os.db` | **是** (`-> ../../data/hyperliquid_1h.db`) | 96 MB | 向后兼容软链 | - | - | - |

### 2. 核心特征与两处命名/同名陷阱

1. **标的符号命名大分叉**:
   - `alpha_os.db` 与 `trading_log.db` 存**裸名** (如 `AAPL`, `ARM`, `SKHYNIX`);
   - `universe.db` 存 **`XYZ-` 前缀名** (如 `XYZ-AAPL`, `XYZ-ARM`, `XYZ-SMSN`);
   - 跨所别名陷阱: 三星/海力士在库名为 `XYZ-SMSN` / `XYZ-SKHX`，选股到交易必须经由 `SymbolResolver` 转换，严禁字符串手拼。
2. **同名不同物表**:
   - `daily_reports`: `universe.db` 内存放选股周报 (活表)；旧 Python `trading/` 也曾存在同名结构，查验必须带库名。
   - `sqlite_sequence`: 系统自增键表，存在于 `trading_log.db` 与 `universe.db`。
3. **同名不同物包 (`quant_rs`)**:
   - `site-packages/quant_rs`: 是 2026-09-13 构建的旧 CPython 扩展包 (`.so` 2.67MB)，仅导出 4 个旧符号；
   - 根目录 `quant-rs/`: 是现代 Rust 核心工作区 (7 个 crate，包含 `signal-builder`、`hl-client` 等)；
   - 两者完全独立，Python 侧 `import quant_rs` **不会**调用到工作区 `quant-rs` 的 Rust 实现。
4. **工单重号规避**:
   - `T-OPS-29`: 专属 10-05 规则体系精简；
   - `T-OPS-30`: 专属信号同源分叉误报撤回与自证。
5. **本地镜像快照隔离 (`README.mirror`)**:
   - 本地 `data/` 目录所有 `.db` 均为离线只读快照，根目录已立 `data/README.mirror` (已落实 `T-OPS-22`)；
   - 严禁据本地镜像推断线上实时状态，实盘审计必须 SSH 连接生产机器 (`ssh xnlh-aliyun`) 取证。

### 3. 一致快照锚点 (2026-10-07 05:48 UTC)

| 数据库 | 物理快照路径 | SHA256 校验码 | 验证状态 |
|:---|:---|:---|:---|
| 引擎行情库 | `data/alpha_os.db` | `d6d9dc8f9c490c0685e660b2130495199a52c6642d5ad2cb3671659df2176a0c` | `integrity_check` OK |
| 实盘账本库 | `data/trading_log.db` | `21b2e5c20f62296310b3bf72ed95429abc0f1ac83589a48009609a114596d2f1` | `integrity_check` OK |
| 选股资产库 | `quant/universe/universe.db` | `e441d3b371748dc778dfc3c0ee34feff5b7eeafa2902856ff3a30083292a2bbf` | `integrity_check` OK |

### 4. 历史退役 (勿复活)

- `stock_perp.db` (币安股票永续, 冻结于 2026-08-20) — 随币安退役删除
- `signal_audit.db` / `universe_hl.db` — Python 时代产物, 已不存在
- `strategy_config` 表 — 2026-09-21 删除 (写方仅退役引擎; 面板参数卡改接 `presets` 权威预设)

---

## 🧪 三、沙盒研究数据血缘 (`quant/research/lindongbao/data/`)

| 目录 / 文件 | 体积 | 上游来源 | 抓取器 / 生成脚本 | 状态与纪律 |
| **`raw10y/`** | 7.3 MB | ⭐ Yahoo Finance (`chart API` + `period1/period2` 10年窗口 + `adjclose` 复权) | Yahoo Finance API 离线归档 | **现役研究数据**：包含 24 只核心美股/ETF 10 年真实复权日线。 |
| **`hl_universe_spot_10y.csv`** | 7.4 MB | 同上（全量合并版） | 历史生成汇总 | 现役研究数据汇总。 |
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

