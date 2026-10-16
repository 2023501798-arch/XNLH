# T-OPS-32 非回测调用方数据路径核查与处置建议报告

> **工单编号**: T-OPS-32-non-backtest-paths  
> **核查时点**: 2026-10-16 06:28:00 UTC  
> **基线主干**: `origin/main @ 4244367fb85c82c677f1843a6b5d531987b060a1`  
> **分支名称**: `agy/T-OPS-20261016-non-backtest-paths`  
> **核心护栏**: 不搬目录、不拔软链、不改业务代码、不跑全量门禁、不连生产

---

## 一、核查背景与目标

前序工单 `T-OPS-32` 的回测数据源边界修复（Parquet/SQLite 隔离、显式数据源传参、禁止回退隐式历史库）已由 codex 验收并通过用户批准合入 `main@0a35148`。  
本轮核查旨在对全仓所有**非回测调用方**（Universe 选股域、Trading 交易域、Dashboard 面板域、Rust 实盘/运维引擎、Go 运维控制台、Ops 运维脚本）的数据路径现状、单一权威（`config.paths`）依从性以及跨环境一致性进行彻底摸底，重点评估“是否需要搬迁目录”与“是否需要拔除软链”，给出终审处置建议。

---

## 二、六大非回测领域数据路径现状盘点

经过对仓内全部代码（Python / Rust / Go / Shell）的静态引用检索与跨模块依赖闭包分析，各组件数据路径解析现状如下：

### 1. Universe 选股与特征计算域 (`quant/universe/`)
- **主数据库 (`universe.db`)**:
  - **解析代码**: `quant/universe/config.py:16`  
    `_DB_PATH = Path(__file__).resolve().parent / "universe.db"`
  - **路径契约**: 显式锚定在 `quant/universe/universe.db`，**不读取 `XNLH_DATA_DIR`**。
  - **调用者**: `run_daily.py`、`data_refresh.py`、`asset_score_v2.py`、`context_features.py`、`registry.py`。
  - **生产部署对齐**: `deploy.py` 的白名单明确将本地 `quant/universe/universe.db` 同步上传至云端 `/opt/xnlh/quant/universe/universe.db`，与代码路径严格对称。
- **关联行情数据库 (`stock_perp.db` / `hyperliquid_1h.db`)**:
  - **解析代码**: `quant/universe/config.py:32-47`  
    `_HL_1H_DB_PATH` 优先通过 `config.paths.get_db_path('hyperliquid_1h.db')` 解析；回退路径 `quant/data/hyperliquid_1h.db` 具备 `> 1024` 字节有效性校验。
  - **路径契约**: 优先遵从 `XNLH_DATA_DIR`。

### 2. Trading 交易与持久化域 (`quant/trading/`)
- **交易日志与状态库 (`trading_log.db`)**:
  - **解析代码**: `quant/trading/db.py:6-20`  
    首选 `from config.paths import get_db_path as _paths_resolver`，解析为 `DATA_DIR / 'trading_log.db'`。
  - **路径契约**: 严格受 `XNLH_DATA_DIR` 控制；在环境变量未设置时回退至 `PROJECT_ROOT / 'data' / 'trading_log.db'`。
- **选股与交易桥接 (`quant/trading/pool_bridge.py`)**:
  - **解析代码**: `_universe_db_path()` 直接引用 `quant.universe.config._DB_PATH`，确保选股库位置与 Universe 模块物理同一。
  - **交易库连接**: 写入 `trading_log.db` 统一调用 `quant.trading.db.get_connection`，杜绝孤立路径。
- **实时喂价监控 (`quant/trading/hl/feed_watch.py`)**:
  - **解析代码**: 默认参数 `db_path = config.paths.get_db_path('hyperliquid_1h.db')`，遵从统一路径解析器。

### 3. Dashboard 监控面板域 (`quant/dashboard/app.py`)
- **解析逻辑**:
  - `_DATA_DIR = Path(os.environ.get('XNLH_DATA_DIR', str(PROJECT_ROOT / 'data')))`
  - `DB_TRADING = _DATA_DIR / 'trading_log.db'`
  - `DB_ALPHA = _DATA_DIR / 'alpha_os.db'`
  - `STOCK_PERP_DB = _DATA_DIR / 'stock_perp.db'`
  - `UNIVERSE_DB = PROJECT_ROOT / 'quant' / 'universe' / 'universe.db'`
- **生产环境配置**: 生产 systemd 配置文件（`xnlh-dashboard.service`）显式注入 `Environment="XNLH_DATA_DIR=/opt/xnlh/data"`，面板读取的交易库与行情库完全对接云端主数据目录，选股库与代码树中的 `quant/universe/universe.db` 保持一致。

### 4. Rust 引擎与运维二进制 (`quant-rs/`)
- **实盘引擎 (`quant-rs/xnlh-real/src/config.rs:189-204`)**:
  - **解析顺序**:
    1. 环境变量 `XNLH_DATA_DIR`；
    2. 生产默认路径 `/opt/xnlh/data`（若存在）；
    3. 本地开发目录探测：通过 `has_valid_db` 依序探测 `data/` 与 `quant/data/`；
    4. 兜底回退 `data/`。
- **运维工具 (`quant-rs/xnlh-ops/src/main.rs:21-41`)**:
  - **数据目录**: `detect_data_dir()` 优先 `XNLH_DATA_DIR`，其次 `/opt/xnlh/data`，再次 `data/`。
  - **选股数据库**: 显式检查 `/opt/xnlh/quant/universe/universe.db` 与 `quant/universe/universe.db`，与 Python Universe 路径完全对齐。

### 5. Go 运维控制台 (`quant-go/pkg/config/paths.go`)
- **解析顺序**:
  - `resolveDataDir()` 优先检查环境变量 `XNLH_DATA_DIR`，其次 `/opt/xnlh/data`，再次本地 `data/`。
  - `TradingDBPath`、`AlphaOSDBPath` 均拼接在 `dataDir` 下。
  - `UniverseDBPath` 优先检查 `quant/universe/universe.db`，未命中时回退 `dataDir/universe.db`。

### 6. Ops 巡检与门禁脚本 (`quant/scripts/`)
- `check_breadth.py`: `_find_db()` 统一收口至 `config.paths.DB_ALPHA_OS`（T-69 修复），优先 `XNLH_DATA_DIR`，消除了历史影子库覆盖缺陷。
- `healthcheck.py`: 云端专属巡检脚本，固定检查 `/opt/xnlh/data/` 下各库及 `/opt/xnlh/quant/universe/universe.db`。
- `code_check.py`: 全量门禁统一调用 `config.paths.get_db_path`，并通过 `> 1024` 字节校验过滤有效库。

---

## 三、环境遵从性验证结果

在 WSL 独立环境下验证路径解析器对默认环境与自定义 `XNLH_DATA_DIR` 的表现：

```json
{
  "default_resolution": {
    "env_data_dir": null,
    "config_paths_data_dir": ".../data",
    "config_paths_alpha": ".../data/alpha_os.db",
    "universe_config_db_path": ".../quant/universe/universe.db",
    "universe_config_stock_perp_path": ".../data/hyperliquid_1h.db",
    "trading_db_path": ".../data/trading_log.db",
    "pool_bridge_universe_path": ".../quant/universe/universe.db",
    "check_breadth_db_path": ".../data/alpha_os.db"
  },
  "custom_resolution": {
    "env_data_dir": "/tmp/test_custom_data_dir",
    "config_paths_data_dir": "/tmp/test_custom_data_dir",
    "config_paths_alpha": "/tmp/test_custom_data_dir/alpha_os.db",
    "universe_config_db_path": ".../quant/universe/universe.db",
    "universe_config_stock_perp_path": "/tmp/test_custom_data_dir/hyperliquid_1h.db",
    "trading_db_path": "/tmp/test_custom_data_dir/trading_log.db",
    "pool_bridge_universe_path": ".../quant/universe/universe.db",
    "check_breadth_db_path": "/tmp/test_custom_data_dir/alpha_os.db"
  }
}
```

**验证结论**:
- `XNLH_DATA_DIR` 对除 `universe.db` 以外的所有数据路径（`alpha_os.db`、`trading_log.db`、`hyperliquid_1h.db` 等）具备全局控制力；
- `universe.db` 始终保持在 `quant/universe/` 代码目录树内，两套环境保持恒定。

---

## 四、“不搬目录、不拔软链”的技术根因与风险分析

### 1. 为什么坚决不搬 `quant/universe/universe.db` 目录？
1. **多语言与多组件契约已固化**:
   - Python 端：`quant.universe.config._DB_PATH`、`trading.pool_bridge`、`dashboard.app.UNIVERSE_DB`；
   - Rust 端：`xnlh-ops` 运维二进制直接硬编码探测 `quant/universe/universe.db`；
   - Go 端：`pkg/config/paths.go` 优先探测 `quant/universe/universe.db`；
   - 生产运维：`deploy.py` 发布清单、`healthcheck.py` 巡检脚本均以 `/opt/xnlh/quant/universe/universe.db` 为唯一基准。
2. **搬迁的副作用极大**:
   - 搬迁会导致发布清单失效、生产云端正在运行的巡检与运维命令找不到目标、正在运行的 Dashboard 面板丢失选股池数据。
   - `universe.db` 本身仅 4.6MB，属于代码模块附属的选股元数据缓存，放置在 `quant/universe/` 下符合职责内聚，无需强行搬迁至全局数据目录。

### 2. 为什么坚决不拔除 `data/hyperliquid_1h.db -> alpha_os.db` 软链？
1. **物理单写与零冗余同步**:
   - 行情数据量大（100MB+），`ohlcv_1h` 表是全系统核心行情底座。
   - 实盘数据拉取和 Python 采集器向 `alpha_os.db` 持续追加；
   - 回测模块与门禁审计工具（`code_check.py`）历史沿用 `hyperliquid_1h.db` 这一规范命名。
2. **拔除软链的破坏性**:
   - 若拔除软链且拆成两个独立物理库，必然引入庞大的跨库数据同步脚本，极易导致两库数据窗口不一致、门禁因数据过期拦截，或产生双倍磁盘占用；
   - 软链在 Linux/WSL 环境下提供了“零复制、强一致、双接口名兼容”的最简工程解，完全满足当前系统需求。

---

## 五、核查总结与处置建议

1. **核查结论**:
   - 仓内所有非回测调用方（Universe、Trading、Dashboard、Rust、Go、Scripts）的数据路径解析清晰、职责明确，生产与开发环境对称性良好；
   - 回测域的数据源边界已通过 `T-OPS-32` 前序补丁彻底隔离，非回测域未发现由于路径引起的隐式数据污染或跨域串库风险；
   - “不搬目录、不拔软链”是保障系统生产稳定与架构精简的最优方案。

2. **处置建议**:
   - **保持现状，不修改任何业务代码**；
   - `T-OPS-32` 剩余的非回测路径核查项正式以“现状合理、证据充分、保持现状”为结论结项，建议看板状态推进为完成收尾。
