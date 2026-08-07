# Phase 2: 配置集中管理 — 优化报告

**日期**: 2026-07-24
**范围**: 创建统一配置文件，更新核心模块使用新配置
**约束**: 不改动trading/模块核心逻辑

---

## 一、创建的文件

### config/settings.py

统一配置文件，包含：

| 配置项 | 说明 |
|--------|------|
| PROJECT_ROOT | 项目根目录 |
| DATA_ROOT | 数据目录 |
| DB_* | 所有数据库路径 |
| SYMBOLS | 交易标的列表 |
| SYMBOL_MAP | 符号映射 (本地→交易所) |
| PRICE_MAP | 价格符号映射 (回测数据) |
| EXCHANGE_PRECISION | 交易所精度要求 |
| FACTOR_NAME | 当前因子名称 |
| FACTOR_PARAMS | 因子参数 |
| RISK_PARAMS | 风控参数 |
| ALLOCATION_WEIGHTS | 仓位分配权重 |
| INITIAL_CAPITAL | 初始资金 |
| BACKTEST_PARAMS | 回测参数 |
| SERVER_* | 服务器配置 |
| DASHBOARD_* | Dashboard配置 |
| TELEGRAM_* | Telegram配置 |

### config/__init__.py

包初始化文件，导出所有配置。

---

## 二、更新的文件

### trading/db.py

**修改前**:
```python
base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
```

**修改后**:
```python
try:
    from config.settings import DATA_ROOT
    return str(DATA_ROOT / db_name)
except ImportError:
    base = os.environ.get('XNLH_DATA_DIR', os.path.join(os.path.dirname(__file__), '..', 'data'))
    return os.path.join(base, db_name)
```

**效果**: 优先使用config配置，fallback到环境变量。

### data/query.py

**修改前**:
```python
_xnlh_data = Path(r'D:\XNLH\data\market_data.duckdb')
_local_db = Path(__file__).parent / 'market_data.duckdb'
...
```

**修改后**:
```python
try:
    from config.settings import DB_MARKET_DATA
    DB_PATH = DB_MARKET_DATA
except ImportError:
    _xnlh_data = Path(r'D:\XNLH\data\market_data.duckdb')
    ...
```

**效果**: 优先使用config配置，fallback到原有逻辑。

---

## 三、配置验证

```
============================================================
XNLH Configuration
============================================================
Project Root: D:\XNLH\quant
Data Root:    D:\XNLH\data
Symbols:      ['BTC', 'HYPE', 'ZEC']
Factor:       oiv_chg_6h
Capital:      547.41 USDT
Server:       43.160.193.84
Dashboard:    :5002

Databases:
  [OK] alpha_os: D:\XNLH\data\alpha_os.db
  [OK] clean_data: D:\XNLH\data\clean_data.db
  [OK] trading_log: D:\XNLH\data\trading_log.db
  [OK] features: D:\XNLH\data\features.db
  [OK] knowledge: D:\XNLH\data\knowledge.db
  [OK] alpha_registry: D:\XNLH\data\alpha_registry.db
============================================================
```

所有数据库路径正确，文件存在。

---

## 四、使用方式

```python
# 导入所有配置
from config.settings import *

# 或导入特定配置
from config.settings import DB_ALPHA_OS, SYMBOLS, RISK_PARAMS

# 使用辅助函数
from config.settings import get_db_path, get_server_path
db_path = get_db_path('trading_log.db')
server_path = get_server_path('D:/XNLH/quant/trading/engine.py')
```

---

## 五、待优化项

以下文件仍使用硬编码路径，后续可逐步更新：

| 文件 | 当前路径 | 建议 |
|------|----------|------|
| alpha/registry.py | D:/XNLH/data/alpha_registry.db | 使用DB_ALPHA_REGISTRY |
| alpha_os/live_data.py | D:/XNLH/data/alpha_os.db | 使用DB_ALPHA_OS |
| alpha_os/live_alpha.py | D:/XNLH/data/alpha_os.db | 使用DB_ALPHA_OS |
| backtest/backtest_oiv_6h.py | D:/XNLH/data/alpha_os.db | 使用DB_ALPHA_OS |
| features/store.py | D:/XNLH/data/features.db | 使用DB_FEATURES |
| knowledge/base.py | D:/XNLH/data/knowledge.db | 使用DB_KNOWLEDGE |

**注意**: 这些文件不在trading/模块中，可以安全更新。但本次Phase 2只更新了核心入口文件(trading/db.py, data/query.py)，其他文件留待后续逐步迁移。

---

## 六、环境变量支持

config/settings.py支持通过环境变量覆盖默认值：

| 环境变量 | 说明 | 默认值 |
|----------|------|--------|
| XNLH_ROOT | 项目根目录 | D:/XNLH/quant |
| XNLH_DATA_DIR | 数据目录 | D:/XNLH/data |
| TELEGRAM_BOT_TOKEN | Telegram Bot Token | (空) |
| TELEGRAM_CHAT_ID | Telegram Chat ID | (空) |

服务器部署时可设置环境变量覆盖默认路径。

---

## 七、总结

- ✅ 创建config/settings.py统一配置
- ✅ 更新trading/db.py使用新配置
- ✅ 更新data/query.py使用新配置
- ✅ 验证所有数据库路径正确
- ✅ 支持环境变量覆盖
- ✅ 不改动trading/模块核心逻辑

**下一步**: Phase 3 — engine.py拆分 (1484行→4个文件)
