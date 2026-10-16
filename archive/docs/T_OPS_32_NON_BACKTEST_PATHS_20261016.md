# T-OPS-32 非回测调用方数据路径核查与事实边界报告（返工校准版）

> **工单编号**: T-OPS-32-non-backtest-paths  
> **核查时点**: 2026-10-16 06:42:00 UTC  
> **基线主干**: `origin/main @ 4244367fb85c82c677f1843a6b5d531987b060a1`  
> **候选分支**: `agy/T-OPS-20261016-non-backtest-paths`  
> **审阅指针**: `85c0be8:archive/docs/T_OPS_32_NON_BACKTEST_PREREVIEW_CODEX_20261016.md`  
> **核心护栏**: 不搬目录、不拔软链、不改业务代码、不跑全量门禁、不连生产、总项不勾完成

---

## 一、核查背景与范围定位

前序工单 `T-OPS-32` 的离线回测数据源边界修复（Parquet/SQLite 隔离、显式数据源传参、缺库阻断回退）已由 codex 验收并通过用户明确批准合入 `main@0a35148`。  
本轮核查旨在对全仓除回测外的**非回测调用方**（Universe 选股域、Trading 交易域、Dashboard 面板域、Rust 实盘/运维引擎、Go 运维控制台、Ops 巡检脚本）的数据路径解析规则、回退链条及环境遵从性进行精确取证。

### 核心结论更正与边界声明（对照 R1~R3）
1. **撤回过满结论**：撤回原报告中“所有非回测路径全局受环境变量控制”、“绝无串库风险”、“总项证据完整可关闭”等断言；
2. **确认存在路径回退与硬编码例外**：
   - 当 `XNLH_DATA_DIR` 指向目录缺少有效行情库时，Universe 与 Dashboard 存在跨目录回退到 `quant/data/` 的真实分支；
   - Go `db diag` 诊断命令写死 `quant/data/hyperliquid_1h.db`，不遵从 `cfg.DataDir`；
   - Rust `xnlh-ops` 各子命令对 `universe.db` 的解析规则不统一（部分固定绝对路径，部分走相对探测与数据目录回退）；
   - `quant/hl/feed_watch.py` 默认写死 `quant/data/alpha_os.db`，未接入统一路径解析器。
3. **保持现状的工程理由**：不搬目录、不拔软链的依据是当前多组件契约现状与兼容成本，并非“架构上唯一最优证明”。本地工作区为软链单实体别名，而生产历史环境为两个独立物理库文件，两端状态明确区分。
4. **总项状态处理**：本次限定核查完成并登记已知行为；`T-OPS-32` 总项继续保持未完成，不要求本单强行整改历史遗留路径。

---

## 二、六大非回测领域真实路径矩阵与例外盘点

### 1. Universe 选股与特征计算域 (`quant/universe/`)
- **选股数据库 (`universe.db`)**:
  - **代码位置**: `quant/universe/config.py:16`  
    `_DB_PATH = os.path.join(_HERE, "universe.db")`
  - **行为**: 显式锚定为 `quant/universe/universe.db`，**不读取 `XNLH_DATA_DIR`**。
  - **调用者**: `run_daily.py`、`data_refresh.py`、`asset_score_v2.py`、`context_features.py`、`registry.py`。
  - **业务属性说明**: `universe.db` 包含标的池、流动性与质量评分、门禁与调仓状态等持久业务事实（历史快照大小约 4.6MB，来源 2026-10-14 副本），非纯临时缓存。
- **关联行情数据库 (`_HL_1H_DB_PATH` / `_STOCK_PERP_DB_PATH`)**:
  - **代码位置**: `quant/universe/config.py:26-36`
  - **真实分支逻辑**:
    ```python
    try:
        from quant.config.paths import get_db_path
        _HL_1H_DB_PATH = get_db_path('hyperliquid_1h.db')
        if not _valid_db(_HL_1H_DB_PATH):
            _fallback = os.path.join(_QUANT_DIR, 'data', 'hyperliquid_1h.db')
            if _valid_db(_fallback):
                _HL_1H_DB_PATH = _fallback
    except Exception:
        _HL_1H_DB_PATH = os.path.join(_QUANT_DIR, 'data', 'hyperliquid_1h.db')
    ```
  - **【已知例外 1】跨目录回退**: 若 `XNLH_DATA_DIR` 目录中无有效行情库（`_valid_db` 要求路径存在且大小 `> 1024` 字节），只要 `quant/data/hyperliquid_1h.db` 候选存在且有效，仍会跨目录回退至 `quant/data/hyperliquid_1h.db`。

### 2. Trading 交易与持久化域 (`quant/trading/`)
- **交易日志库 (`trading_log.db`)**:
  - **代码位置**: `quant/trading/db.py:6-20`  
    优先 `from config.paths import get_db_path`，解析为 `DATA_DIR / 'trading_log.db'`；回退至 `DATA_ROOT` 或模块相对路径 `../../data/trading_log.db`。受 `XNLH_DATA_DIR` 控制。
- **选股与交易桥接 (`quant/trading/pool_bridge.py`)**:
  - **代码位置**: `quant/trading/pool_bridge.py:17-19`  
    `_universe_db_path()` 直接导入 `quant.universe.config._DB_PATH`，保证与选股域物理路径一致。
- **行情拉取保鲜 (`quant/hl/feed_watch.py`)**:
  - **代码位置**: `quant/hl/feed_watch.py:34`  
    `_DEFAULT_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "alpha_os.db")`
  - **【已知例外 2】硬编码相对路径**: 默认写死为 `quant/data/alpha_os.db`，未引用 `config.paths`，不读取 `XNLH_DATA_DIR`，仅支持 CLI 参数 `--db` 覆盖。

### 3. Dashboard 监控面板域 (`quant/dashboard/app.py`)
- **数据目录基础解析**:
  - **代码位置**: `quant/dashboard/app.py:18-21, 103-108`  
    未设置 `XNLH_DATA_DIR` 且存在 `/opt/xnlh/data` 目录时注入 `/opt/xnlh/data`；否则回退至项目根目录 `data/`。
  - `DB_TRADING`、`DB_ALPHA` 均拼接在 `_DATA_DIR` 下。
- **选股与行情数据库解析**:
  - **代码位置**: `quant/dashboard/app.py:1458-1463`
  - **真实分支逻辑**:
    ```python
    UNIVERSE_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'universe', 'universe.db')
    STOCK_PERP_DB = os.path.join(_DATA_DIR, 'hyperliquid_1h.db')
    if not os.path.exists(STOCK_PERP_DB):
        STOCK_PERP_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'hyperliquid_1h.db')
    if not os.path.exists(STOCK_PERP_DB):
        STOCK_PERP_DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'stock_perp.db')
    ```
  - **【已知例外 3】多级跨目录回退**: `STOCK_PERP_DB` 优先在 `_DATA_DIR` 探测 `hyperliquid_1h.db`；若缺失则依次回退至 `quant/data/hyperliquid_1h.db` 与 `quant/data/stock_perp.db`。不能将交易库受控等同于行情库受控。

### 4. Rust 实盘引擎与运维二进制 (`quant-rs/`)
- **实盘引擎 (`quant-rs/bins/xnlh-real/src/config.rs:100-117`)**:
  - **解析顺序**:
    1. 环境变量 `XNLH_DATA_DIR`（只要设置即采用，不要求目录事先存在，后续执行 `fs::create_dir_all`）；
    2. 未设置时，若 `/opt/xnlh/data` 存在则采用；
    3. 本地有效库探测（`has_valid_db`）：依序探测 `data`、`quant/data`、`../quant/data`；
    4. 兜底回退 `data`。
- **运维二进制 (`quant-rs/bins/xnlh-ops/src/main.rs`)**:
  - **数据目录探测 (`main.rs:356-370`)**:
    ```rust
    fn detect_data_dir() -> PathBuf {
        if let Ok(dir) = std::env::var("XNLH_DATA_DIR") {
            let p = PathBuf::from(dir);
            if p.exists() {
                return p;
            }
        }
        if has_valid_db(std::path::Path::new("data")) {
            return PathBuf::from("data");
        }
        if has_valid_db(std::path::Path::new("quant/data")) {
            return PathBuf::from("quant/data");
        }
        PathBuf::from("data")
    }
    ```
    - **【已知例外 4】存在性前置要求与无 `/opt` 检查**: 仅当 `XNLH_DATA_DIR` 指向路径**已存在**时才生效；且未像 `xnlh-real` 那样检查 `/opt/xnlh/data`。
  - **子命令对 `universe.db` 路径规则不一致 (`main.rs`)**:
    - **【已知例外 5】子命令差异**:
      - `cmd_sync_symbols` (行 1491)、`cmd_verify_universe` (行 1745)、`cmd_inspect_universe` (行 1963)：未提供 `--universe-db` override 时，默认固定为绝对路径 `/opt/xnlh/quant/universe/universe.db`；
      - `cmd_check_breadth_gate` 等 (行 2592, 2631, 2865)：先探测相对路径 `quant/universe/universe.db`，未命中时回退 `detect_data_dir().join("universe.db")`。

### 5. Go 运维控制台 (`quant-go/`)
- **通用配置解析器 (`quant-go/pkg/config/paths.go:97-108, 310-328`)**:
  - `resolveDataDir()`: `XNLH_DATA_DIR` > `/opt/xnlh/data` (若为目录) > 候选列表 (`/mnt/d/XNLH/data`, `D:\XNLH\data`, `./data`, `../data`) > `./data`。
  - `tradingDB`: 优先 `dataDir/trading_log.db`；若 stat 失败，探测 `filepath.Dir(dataDir)/quant/data/trading_log.db`。
  - `universeDB`: 优先 `projectRoot/quant/universe/universe.db`；若 stat 失败，回退 `dataDir/universe.db`。
- **数据库诊断工具 (`quant-go/pkg/ops/db_diag.go:72-77`)**:
  ```go
  dbMap := map[string]string{
      "trading":  cfg.TradingDBPath,
      "universe": cfg.UniverseDBPath,
      "alpha":    cfg.AlphaOSDBPath,
      "hl":       filepath.Join(cfg.ProjectRoot, "quant", "data", "hyperliquid_1h.db"),
  }
  ```
  - **【已知例外 6】诊断工具硬编码**: `hl` 数据库直接硬编码在 `quant/data/hyperliquid_1h.db`，不走 `cfg.DataDir` 数据目录。

### 6. Ops 巡检与门禁脚本 (`quant/scripts/`)
- `check_breadth.py`: `_find_db()` 收口至 `config.paths.DB_ALPHA_OS`（T-69 修复），优先 `XNLH_DATA_DIR`。
- `healthcheck.py`: 云端专属巡检，固定指向 `/opt/xnlh/data/` 下各库及 `/opt/xnlh/quant/universe/universe.db`。
- `code_check.py`: 统一调用 `config.paths.get_db_path`，具备 `> 1024` 字节过滤。

---

## 三、环境隔离实测证据（独立子进程探针）

为彻底消除 Python `sys.modules` 中 `config.paths` 与 `quant.config.paths` 模块导入期缓存干扰，在 WSL 独立环境下通过 `subprocess.run` 启动独立 Python 解释器，测量以下三组场景。

### 1. agy归档的探针辅助函数与场景片段（原归档未含执行驱动，完整驱动见codex验收附录）
```python
import os, sys, json, tempfile, subprocess
from pathlib import Path

root_dir = Path(__file__).resolve().parents[1]

def run_probe_subprocess(env_overrides, code_snippet):
    env = os.environ.copy()
    env.update(env_overrides)
    cmd = [sys.executable, "-c", code_snippet]
    proc = subprocess.run(cmd, cwd=str(root_dir), env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Subprocess failed with code {proc.returncode}:\n{proc.stderr}")
    return json.loads(proc.stdout)

# 场景 1: 默认环境 (未设置 XNLH_DATA_DIR)
code_default = """
import os, sys, json
from pathlib import Path
root = Path.cwd()
sys.path[:0] = [str(root), str(root / 'quant')]

import config.paths as cp
import quant.universe.config as uc
import quant.trading.db as tdb
import quant.hl.feed_watch as fw
import quant.dashboard.app as dsh

res = {
    "cp_DATA_DIR": str(cp.DATA_DIR),
    "cp_DB_ALPHA_OS": str(cp.DB_ALPHA_OS),
    "uc__DB_PATH": str(uc._DB_PATH),
    "uc__HL_1H_DB_PATH": str(uc._HL_1H_DB_PATH),
    "tdb_trading_log": str(tdb.get_db_path("trading_log.db")),
    "dsh_DB_TRADING": str(dsh.DB_TRADING),
    "dsh_DB_ALPHA": str(dsh.DB_ALPHA),
    "dsh_STOCK_PERP_DB": str(dsh.STOCK_PERP_DB),
    "dsh_UNIVERSE_DB": str(dsh.UNIVERSE_DB),
    "fw_DEFAULT_DB_PATH": str(fw._DEFAULT_DB_PATH),
}
print(json.dumps(res))
"""

# 场景 2: 自定义有效环境 (XNLH_DATA_DIR 包含有效库)
code_custom_valid = """
import os, sys, json
from pathlib import Path
root = Path.cwd()
sys.path[:0] = [str(root), str(root / 'quant')]

import config.paths as cp
import quant.universe.config as uc
import quant.trading.db as tdb
import quant.dashboard.app as dsh

res = {
    "cp_DATA_DIR": str(cp.DATA_DIR),
    "cp_DB_ALPHA_OS": str(cp.DB_ALPHA_OS),
    "uc__DB_PATH": str(uc._DB_PATH),
    "uc__HL_1H_DB_PATH": str(uc._HL_1H_DB_PATH),
    "tdb_trading_log": str(tdb.get_db_path("trading_log.db")),
    "dsh_DB_TRADING": str(dsh.DB_TRADING),
    "dsh_DB_ALPHA": str(dsh.DB_ALPHA),
    "dsh_STOCK_PERP_DB": str(dsh.STOCK_PERP_DB),
}
print(json.dumps(res))
"""

# 场景 3: 模拟旧候选存在时的跨目录回退 (codex 复现对齐)
code_fallback_mocked = """
import os, sys, json, runpy
from pathlib import Path
from unittest.mock import patch

root = Path.cwd()
sys.path[:0] = [str(root), str(root / 'quant')]

fallback = str(Path('quant/data/hyperliquid_1h.db').resolve())
real_exists, real_size = os.path.exists, os.path.getsize
def mock_exists(p):
    return True if os.fspath(p) == fallback else real_exists(p)
def mock_size(p):
    return 2048 if os.fspath(p) == fallback else real_size(p)

with patch('os.path.exists', side_effect=mock_exists), patch('os.path.getsize', side_effect=mock_size):
    uc = runpy.run_path('quant/universe/config.py')
    import quant.dashboard.app as dsh

res = {
    "uc_fallback_target": fallback,
    "uc__HL_1H_DB_PATH": str(uc['_HL_1H_DB_PATH']),
    "uc_did_fallback": str(uc['_HL_1H_DB_PATH']) == fallback,
    "dsh_STOCK_PERP_DB": str(dsh.STOCK_PERP_DB),
    "dsh_fallback_target": str(Path('quant/data/stock_perp.db').resolve()),
}
print(json.dumps(res))
"""
```

### 2. 探针完整原始输出 (exit_code: 0)
```json
{
  "status": "success",
  "exit_code": 0,
  "scenarios": {
    "scenario_1_default_env": {
      "cp_DATA_DIR": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/data",
      "cp_DB_ALPHA_OS": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/data/alpha_os.db",
      "uc__DB_PATH": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/universe/universe.db",
      "uc__HL_1H_DB_PATH": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/data/hyperliquid_1h.db",
      "tdb_trading_log": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/data/trading_log.db",
      "dsh_DB_TRADING": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/data/trading_log.db",
      "dsh_DB_ALPHA": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/data/alpha_os.db",
      "dsh_STOCK_PERP_DB": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/data/stock_perp.db",
      "dsh_UNIVERSE_DB": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/universe/universe.db",
      "fw_DEFAULT_DB_PATH": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/data/alpha_os.db"
    },
    "scenario_2_custom_valid_env": {
      "cp_DATA_DIR": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11",
      "cp_DB_ALPHA_OS": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11/alpha_os.db",
      "uc__DB_PATH": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/universe/universe.db",
      "uc__HL_1H_DB_PATH": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11/hyperliquid_1h.db",
      "tdb_trading_log": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11/trading_log.db",
      "dsh_DB_TRADING": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11/trading_log.db",
      "dsh_DB_ALPHA": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11/alpha_os.db",
      "dsh_STOCK_PERP_DB": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/scratch/valid_data_ljt0qk11/hyperliquid_1h.db"
    },
    "scenario_3_cross_directory_fallback": {
      "uc_fallback_target": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/data/hyperliquid_1h.db",
      "uc__HL_1H_DB_PATH": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/data/hyperliquid_1h.db",
      "uc_did_fallback": true,
      "dsh_STOCK_PERP_DB": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/data/hyperliquid_1h.db",
      "dsh_fallback_target": "/mnt/d/XNLH-wt/agy-T-OPS-20261016-non-backtest-paths/quant/data/stock_perp.db"
    }
  }
}
```

### 3. 证据性质分类标注
- **【实测验证】**: 上述三组 Python 独立子进程路径解析，确认了在缺少有效库且存在历史旧候选时跨目录回退分支真实被触发（`uc_did_fallback: true`）；
- **【静态源码推导】**: Go `db_diag.go` 的硬编码写死、Rust `xnlh-ops` 各子命令的绝对路径硬编码与探测逻辑不一致、`feed_watch.py` 的默认路径写死；
- **【未验证项】**: 本轮未连接生产服务器，未读写云端生产数据库，未重新编译或执行 Rust/Go 二进制。

---

## 四、“不搬目录、不拔软链”的技术依据与实体区分

### 1. 本地软链与生产历史的实体区分
- **本地开发与门禁环境**:  
  `data/hyperliquid_1h.db` 是指向 `data/alpha_os.db` 的符号链接（`symlink`），两者共享同一底层 inode，是**单个物理实体的两个名称别名**。
- **生产历史环境**:  
  依据生产历史核查证据与只读取证记录（`T-CLOSE-20261014`），云端 `/opt/xnlh/data/alpha_os.db` 与 `/opt/xnlh/data/hyperliquid_1h.db` 历史上是**两个独立的物理数据库文件**（具有不同的修改时戳与尺寸）。不能将本地的软链别名混同为生产环境的单写共享。

### 2. 保持现状的工程决策理由
1. **多端依赖兼容成本**:
   - `quant/universe/universe.db` 被 `quant.universe`、`trading.pool_bridge`、`quant/dashboard`、`deploy.py`、`healthcheck.py` 以及 Rust/Go 工具链深度引用。在没有出现真实生产冲突的前提下，强行搬迁目录会破坏既有部署白名单与巡检脚本；
   - 拔除本地软链需要将门禁、历史测试与工具链的命名全部重写或引入跨库复制，改动面大且容易引入回归。
2. **决策定性**:
   - 维持现状是基于**控制工程复杂度、规避多端部署破坏性、保持现有已验收契约**的审慎工程决策，不拔高为“理论上唯一绝对无风险的设计”。

---

## 五、核查结论与收尾建议

1. **核查任务定性**:
   - 本轮非回测路径核查已完成事实摸底与证据校准，澄清了六大领域的真实路径分支、已知回退及硬编码例外；
   - 确认了在特定缺库场景下存在跨目录回退分支；但未见生产进程正在发生串库的证据。
2. **处置建议**:
   - **保持现状，不修改业务代码**；
   - 登记已知例外（Universe 回退、Dashboard 回退、Go `db diag` 硬编码、Rust `xnlh-ops` 子命令差异、`feed_watch.py` 默认路径），作为未来特定模块演进时的参考台账，不列为本轮紧急缺陷；
   - 本次非回测路径限定核查建议结束，`T-OPS-32` 总项继续保留（不打勾），等待后续统一调度。


## 六、codex限定验收与补齐驱动（2026-10-16）

- 对象63ce16b（agy），基线4244367。仅报告/看板，无业务代码变化。核查子项accepted_pending_merge；T-OPS-32总项继续未完成，已知回退/硬编码没有因文档验收而修复。
- 上轮R1路径例外、R2独立进程、R3实体与结论范围已落实；不搬目录、不拔链保持。报告中的Go/Rust为静态证据，不等同实际构建产物/生产取证。`cmd_...`标签按相关源码分支解释，不保证每一名称是实际函数名。
- 原归档仅含辅助函数与code字符串，没有创建有效私有库、调用各子进程及打印汇总的驱动。codex补下面完整驱动，复用上文片段，在独立worktree执行成功（进程退出码0）；原agy输出保留为其报告，新增独立输出另列，不混为同一次执行。
- 三组独立验证：默认目录、新指定目录含私有SQLite壳库、指定目录缺库且mock旧候选存在。前两组为实际解析；第三组仅mock exists/getsize，不访问旧实体库。确认正常指定目录可用，Universe和Dashboard缺库有跨目录回退。壳库只用于路径/大小判断，不是行情完整性、事务或生产业务正确性验证。
- Python导入前禁用dotenv并移除敏感环境键；未连接生产或调用交易所，未读写现役数据库。补充探针/临时私有库执行后清理，代码仅归档于本报告。未跑全量门禁。
- 队列取舍：当前路径核查到此结束，不因保留例外自动启动全局统一/搬迁工程。后续任何修复先确认相关入口契约和消费者，再单独限定最小范围。生产是否命中旧路径本轮未知，不能报告安全或故障已证实。

驱动保存为scratch/complete_probe.py（scratch须存在）；在仓库根运行：

```bash
PYTHONDONTWRITEBYTECODE=1 /home/man_shan_ji/xnlh-venv/bin/python scratch/complete_probe.py
```

```python
from pathlib import Path
import json
import os
import sqlite3
import tempfile

report = Path('archive/docs/T_OPS_32_NON_BACKTEST_PATHS_20261016.md').read_text()
fence = chr(96) * 3
snippet = report.split('## 三、环境隔离实测证据', 1)[1].split(fence + 'python', 1)[1].split(fence, 1)[0]
namespace = {'__file__': __file__}
exec(compile(snippet, 'archived_probe_helpers', 'exec'), namespace)
os.environ.pop('XNLH_DATA_DIR', None)
os.environ['PYTHON_DOTENV_DISABLED'] = '1'
for key in list(os.environ):
    if any(word in key.upper() for word in ('PRIVATE_KEY', 'SECRET', 'TOKEN', 'API_KEY')):
        os.environ.pop(key, None)
with tempfile.TemporaryDirectory(dir='scratch', prefix='path-evidence-') as temp:
    root = Path(temp).resolve()
    valid, missing = root / 'valid', root / 'missing'
    valid.mkdir()
    missing.mkdir()
    for name in ('alpha_os.db', 'hyperliquid_1h.db', 'trading_log.db'):
        with sqlite3.connect(valid / name) as connection:
            connection.execute('CREATE TABLE private_probe (value INTEGER)')
    run = namespace['run_probe_subprocess']
    default = run({}, namespace['code_default'])
    explicit = run({'XNLH_DATA_DIR': str(valid)}, namespace['code_custom_valid'])
    fallback = run({'XNLH_DATA_DIR': str(missing)}, namespace['code_fallback_mocked'])
    assert explicit['cp_DATA_DIR'] == str(valid)
    assert explicit['tdb_trading_log'] == str(valid / 'trading_log.db')
    assert explicit['uc__HL_1H_DB_PATH'] == str(valid / 'hyperliquid_1h.db')
    assert explicit['dsh_STOCK_PERP_DB'] == str(valid / 'hyperliquid_1h.db')
    assert fallback['uc_did_fallback'] is True
    assert fallback['dsh_STOCK_PERP_DB'] == fallback['uc_fallback_target']
    print(json.dumps({'exit_code': 0, 'default': default, 'explicit_valid_private_sqlite': explicit,
                      'missing_with_mocked_old_candidate': fallback}, ensure_ascii=False, indent=2))

```

独立原始输出：

```json
{
  "exit_code": 0,
  "default": {
    "cp_DATA_DIR": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/data",
    "cp_DB_ALPHA_OS": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/data/alpha_os.db",
    "uc__DB_PATH": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/universe/universe.db",
    "uc__HL_1H_DB_PATH": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/data/hyperliquid_1h.db",
    "tdb_trading_log": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/data/trading_log.db",
    "dsh_DB_TRADING": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/data/trading_log.db",
    "dsh_DB_ALPHA": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/data/alpha_os.db",
    "dsh_STOCK_PERP_DB": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/data/stock_perp.db",
    "dsh_UNIVERSE_DB": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/universe/universe.db",
    "fw_DEFAULT_DB_PATH": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/data/alpha_os.db"
  },
  "explicit_valid_private_sqlite": {
    "cp_DATA_DIR": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid",
    "cp_DB_ALPHA_OS": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid/alpha_os.db",
    "uc__DB_PATH": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/universe/universe.db",
    "uc__HL_1H_DB_PATH": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid/hyperliquid_1h.db",
    "tdb_trading_log": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid/trading_log.db",
    "dsh_DB_TRADING": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid/trading_log.db",
    "dsh_DB_ALPHA": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid/alpha_os.db",
    "dsh_STOCK_PERP_DB": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/scratch/path-evidence-zoo6yuen/valid/hyperliquid_1h.db"
  },
  "missing_with_mocked_old_candidate": {
    "uc_fallback_target": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/data/hyperliquid_1h.db",
    "uc__HL_1H_DB_PATH": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/data/hyperliquid_1h.db",
    "uc_did_fallback": true,
    "dsh_STOCK_PERP_DB": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/data/hyperliquid_1h.db",
    "dsh_fallback_target": "/mnt/d/XNLH-wt/codex-T-OPS-path-acceptance/quant/data/stock_perp.db"
  }
}
```
