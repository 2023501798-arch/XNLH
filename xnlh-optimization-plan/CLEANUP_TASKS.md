# XNLH 代码目录清理 — 执行交接文档

> 交接时间: 2026-08-07
> 约束: 不修改 `trading/` 下任何代码，不修改 `archive/` 目录，不影响实盘运行

---

## 清理目标

四个"垃圾场"目录：`research/`、`reports/`、`validation/`、`data/`

---

## 任务 1：清理 research/ 根目录（最大混乱源）

当前 research/ 根目录有 33 个 .py + 9 个 .csv 散落文件。

### 1.1 删除 9 个重复文件（archive/ 已有副本）

以下 9 个文件在 `research/archive/` 中已存在同名副本，根目录的是冗余拷贝，**直接删除**：

```
research/alpha_engine.py          → 已在 archive/ 中
research/alpha_factory_v4.py      → 已在 archive/ 中
research/experiment_manager.py     → 已在 archive/ 中
research/factory_adapter.py        → 已在 archive/ 中
research/pump_monitor.py           → 已在 archive/ 中
research/pump_monitor_v2.py        → 已在 archive/ 中
research/validate_oi_factor.py     → 已在 archive/ 中
research/validate_oi_factor_v2.py  → 已在 archive/ 中
research/validate_oi_final.py      → 已在 archive/ 中
```

### 1.2 归档 20 个一次性脚本到 `research/archive/`

以下脚本均为历史研究/测试用途，不再被任何活跃代码引用。移入 `research/archive/`：

**test_ 系列（8个，一次性测试脚本）：**
```
research/test_11_coins.py          → research/archive/
research/test_categories.py        → research/archive/
research/test_reverse.py           → research/archive/
research/test_short_detail.py      → research/archive/
research/test_short_tp.py          → research/archive/
research/test_tp_sl.py             → research/archive/
research/test_websocket.py         → research/archive/
research/test_ws_server.py         → research/archive/
```

**validate_/sweep/audit 系列（6个，一次性验证脚本）：**
```
research/validate_panic_reversal.py          → research/archive/
research/validate_panic_reversal_final.py    → research/archive/
research/sweep_panic_reversal.py             → research/archive/
research/audit_gates_5_8.py                  → research/archive/
research/analyze_ws_trades.py                → research/archive/
research/validate_factors.py                 → research/archive/
```

**behavioral 系列（3个，历史行为分析脚本）：**
```
research/behavioral_comprehensive.py  → research/archive/
research/behavioral_deep.py            → research/archive/
research/behavioral_patterns.py        → research/archive/
```

**杂项一次性脚本（3个）：**
```
research/check_depth.py           → research/archive/
research/check_orderbook.py       → research/archive/
research/compare_imb.py           → research/archive/
```

### 1.3 归档 9 个 CSV 数据文件到 `research/archive/data/`

```
mkdir research/archive/data/
```

移动以下 9 个 CSV：
```
research/candidates_auto.csv        → research/archive/data/
research/candidates_btc_4h.csv       → research/archive/data/
research/candidates_full.csv         → research/archive/data/
research/candidates_spcx_15m.csv     → research/archive/data/
research/candidates_spcx_clean.csv   → research/archive/data/
research/genetic_btc_4h.csv          → research/archive/data/
research/genetic_spcx_15m.csv        → research/archive/data/
research/protocol_results.csv        → research/archive/data/
research/spcx_15m_families.csv       → research/archive/data/
```

### 1.4 处理 3 个待定文件

以下文件需检查是否被其他模块 import，如无引用则归档：

```powershell
# 检查引用
Select-String -Path "d:\XNLH\quant\**\*.py" -Pattern "signal_history|multi_coin_ob_monitor|inspect_db|time_based_strategy" -SimpleMatch
```

- `research/signal_history.py` — 无引用则移入 archive/
- `research/multi_coin_ob_monitor.py` — 无引用则移入 archive/
- `research/inspect_db.py` — 无引用则移入 archive/
- `research/time_based_strategy.py` — 无引用则移入 archive/

### 1.5 删除 3 个空目录

```
rmdir research/experiments/    # 0 files
rmdir research/ideas/          # 0 files
rmdir research/notebooks/      # 0 files
```

### 1.6 清理后 research/ 根目录应只剩

```
research/
├── MODULE.md                    # 模块清单
├── PROTOCOL.md                  # 研究协议
├── PIPELINE.md                  # 流程
├── RESEARCH_LOG.md              # 研究日志
├── RESEARCH_ROADMAP.md          # 研究路线图
├── ALPHA_REGISTRY.md            # Alpha注册表
├── EXPERIMENTS.md               # 实验记录
├── EXPERIMENT_SOP.md            # 实验SOP
├── FRONTIER_METHODS.md          # 前沿方法
├── MECHANISM_LIBRARY.md         # 机制库
├── alpha_engine.py              # ← 应删除(已在archive)
├── agent/                       # 子目录保留
├── alpha_factory/               # 子目录保留
├── archive/                     # 归档目录
├── behaviors/                   # 子目录保留
├── discovery/                   # 子目录保留
├── EXP_001_ALPHA_EDGE_AUDIT/    # 子目录保留
├── features/                    # 子目录保留
├── feature_store/               # 子目录保留
├── notes/                       # 子目录保留
├── orderbook/                   # 子目录保留
├── prototype/                   # 子目录保留
├── tests/                       # 子目录保留
└── tools/                       # 子目录保留
```

根目录 .py 文件应从 33 个降到 **0 个**（全部归档或删除）。

---

## 任务 2：清理 reports/ 目录

当前 reports/ 根目录散落 11 个文件，reports/validation/ 有 21 个历史 JSON。

### 2.1 归档 reports/ 根目录散落文件

```
mkdir reports/archive/
mkdir reports/archive/202607/
```

移动以下文件：
```
reports/alpha_factory_2026-07-03.md    → reports/archive/202607/
reports/alpha_genome.csv               → reports/archive/202607/
reports/btc_trend_4h_2020_2026.json    → reports/archive/202607/
reports/candidates_2026-07-03.csv      → reports/archive/202607/
reports/proper_backtest.csv            → reports/archive/202607/
reports/shadow_20260701_181042.json    → reports/archive/202607/
reports/shadow_20260701_181042.txt     → reports/archive/202607/
reports/shadow_20260701_181603.json    → reports/archive/202607/
reports/shadow_20260701_181603.txt     → reports/archive/202607/
reports/shadow_20260701_181947.json    → reports/archive/202607/
reports/shadow_20260701_181947.txt     → reports/archive/202607/
```

### 2.2 归档 reports/validation/ 历史 JSON

```
mkdir reports/archive/validation/
```

将 `reports/validation/` 下全部 21 个 JSON 文件移入 `reports/archive/validation/`。

清理后 reports/ 根目录应为空（或只保留 .gitkeep）。

---

## 任务 3：清理 validation/ 目录

当前 validation/ 有 18 个文件，其中包含一次性修复脚本和重复工具。

### 3.1 归档一次性修复脚本

```
mkdir validation/archive/
```

移动以下文件：
```
validation/fix_zec_oi.py           → validation/archive/   # ZEC OI修复，已完成
validation/fix_zec_remaining.py    → validation/archive/   # ZEC剩余修复，已完成
validation/check_zec_oi_history.py → validation/archive/   # ZEC历史检查，一次性
validation/check_btc_hype_bug_period.py → validation/archive/  # BTC/HYPE bug期间检查
validation/check_entry_time.py     → validation/archive/   # 一次性入场时间检查
```

### 3.2 归档重复/过时脚本

```
validation/check_server_oi_full.py → validation/archive/   # check_server_oi.py 的扩展版，保留原版
validation/test_pipeline.py        → validation/archive/   # 测试脚本
```

### 3.3 清理后 validation/ 应保留

```
validation/
├── __init__.py
├── MODULE.md
├── pipeline.py                    # 验证管线主入口
├── run_factor_validation.py       # 5-Gate 验证
├── check_oi_values.py             # OI 数据检查（活跃）
├── check_server_oi.py             # 服务器 OI 检查（活跃）
├── check_trades.sh                # 交易检查
├── live_status.py                 # 实盘状态
├── live_status.sh                 # 实盘状态（shell版）
├── verify_btc_signal.py           # BTC 信号验证
├── verify_zec_fix.py              # ZEC 修复验证
├── run_factor_validation.py       # 因子验证
└── strategy/                      # 子目录保留
    └── trading/                   # 子目录保留
```

从 18 个文件降到 **~11 个**。

---

## 任务 4：分离 data/ 中的脚本和数据库

当前 data/ 混放 2 个 .db 文件和 20 个 .py 脚本。

### 4.1 创建 fetchers 子目录，移入所有 .py 脚本

```
mkdir data/fetchers/
```

移动 data/ 下**所有 .py 文件**（20个）到 `data/fetchers/`：

```
data/fetch_altcoin_history_sqlite.py  → data/fetchers/
data/fetch_binance_aggtrades.py       → data/fetchers/
data/fetch_binance_klines.py          → data/fetchers/
data/fetch_binance_liquidation.py     → data/fetchers/
data/fetch_binance_ls_ratio.py        → data/fetchers/
data/fetch_binance_metrics.py         → data/fetchers/
data/fetch_funding_long.py            → data/fetchers/
data/fetch_missing.py                 → data/fetchers/
data/fetch_okx_klines.py              → data/fetchers/
data/fetch_orderbook_v4.py            → data/fetchers/
data/fetch_small_tf.py                → data/fetchers/
data/fetch_spcx.py                    → data/fetchers/
data/quality_check.py                 → data/fetchers/
data/query.py                         → data/fetchers/
data/registry.py                      → data/fetchers/
data/sync_orderbook.py                → data/fetchers/
data/update_klines.py                 → data/fetchers/
data/ws_collector_v3.py               → data/fetchers/
data/ws_orderbook_collector.py        → data/fetchers/
data/ws_trades_collector.py           → data/fetchers/
```

### 4.2 清理后 data/ 应只剩

```
data/
├── fetchers/          # 20 个采集脚本
├── agent_system.db    # Agent Hub 数据库 (52KB)
├── alpha_os.db        # OI + OHLCV 数据 (60MB)
├── trading_log.db     # 交易日志 (45MB)
├── archive_20260807/  # 已有归档
└── README.md          # 已有
```

### 4.3 更新 import 路径

**重要**：移动 .py 文件后，需要检查并更新所有引用这些脚本的 import 路径。主要检查：

```powershell
# 搜索引用 data/ 下脚本的路径
Select-String -Path "d:\XNLH\quant\**\*.py" -Pattern "from data\.|import data\.|data/" | Select-Object Path, LineNumber, Line
```

重点检查以下文件：
- `run_datacollect.py` — 数据采集启动入口
- `control.py` — 可能引用 data/ 脚本
- `alpha_os/run.py` — 可能引用 fetcher

如果发现 import 引用，更新为 `data.fetchers.xxx` 或调整 `sys.path`。

---

## 任务 5：清理 logs/ 空文件

```
logs/fomo_shadow.log     → 0KB，删除
logs/orderbook.log       → 0KB，删除
logs/test.log            → 0KB，删除
```

保留有内容的日志文件。

---

## 任务 6：清理 quant/ 根目录散落脚本

当前 quant/ 根目录有 8 个 .py 文件，其中 `recent_trades.py` 可能是一次性脚本。

### 6.1 检查 recent_trades.py

```powershell
Select-String -Path "d:\XNLH\quant\**\*.py" -Pattern "recent_trades" -SimpleMatch
```

无引用则移入 `scripts/`。

---

## 验收标准

- [ ] `research/` 根目录 .py 文件数为 0（全部归档或删除）
- [ ] `research/` 根目录 .csv 文件数为 0
- [ ] `research/` 无空目录（experiments/、ideas/、notebooks/ 已删）
- [ ] `reports/` 根目录文件数为 0（全部归档）
- [ ] `validation/` 文件数 ≤ 12（含 MODULE.md 和 __init__.py）
- [ ] `data/` 根目录只有 .db 文件和 README.md，所有 .py 在 `data/fetchers/`
- [ ] `data/fetchers/` 下 20 个 .py 脚本，import 路径已更新
- [ ] `logs/` 无 0KB 空文件
- [ ] 移动文件后 `python control.py --list` 仍全部 [OK]
- [ ] 移动文件后 `python scripts/verify_doc_sync.py` 退出码 0

## 执行顺序

```
1. research/ 清理（最大工作量，先做）
   1.1 删除9个重复 → 1.2 归档20个脚本 → 1.3 归档9个CSV → 1.4 检查4个待定 → 1.5 删空目录

2. reports/ 清理（简单，创建archive目录后批量移动）

3. validation/ 清理（归档7个文件）

4. data/ 分离（移动20个脚本 + 更新import路径）← 最需要小心

5. logs/ 清理（删3个空文件）

6. quant/ 根目录检查（检查recent_trades.py）
```

## 风险提示

- **任务 4（data/ 分离）风险最高**：移动 .py 文件后可能破坏 import 链。务必先搜索引用，移动后立即运行 `python control.py --list` 和 `python scripts/verify_doc_sync.py` 验证。
- **任务 1.4（待定文件）需先检查引用**：不要盲目归档，先运行 `Select-String` 搜索。
- 所有归档操作只移动不删除，原始文件可以从 archive/ 恢复。
