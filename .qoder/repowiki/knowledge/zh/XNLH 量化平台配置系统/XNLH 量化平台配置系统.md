---
kind: configuration_system
name: XNLH 量化平台配置系统
category: configuration_system
scope:
    - '**'
source_files:
    - quant/config/settings.py
    - quant/trading/strategy_config.py
    - dca/config.py
    - quant/dashboard/app.py
    - dca/run.py
---

## 配置系统概述

XNLH 量化交易平台采用**分层配置架构**，结合环境变量、`.env` 文件和 Python 模块常量三种方式，为 AlphaOS 实盘交易引擎和 DCA 定投系统提供统一的配置管理。

## 核心架构与文件

### 1. 集中式配置中心 (`quant/config/settings.py`)
- **路径与环境变量**: `PROJECT_ROOT` (XNLH_ROOT), `DATA_ROOT` (XNLH_DATA_DIR) 通过环境变量覆盖默认路径
- **数据库路径**: 统一管理 alpha_os.db, clean_data.db, trading_log.db, features.db, knowledge.db 等所有 SQLite/DuckDB 路径
- **交易参数**: SYMBOLS, SYMBOL_MAP, EXCHANGE_PRECISION 定义交易标的及交易所精度要求
- **策略参数**: FACTOR_NAME, FACTOR_PARAMS, RISK_PARAMS, ALLOCATION_WEIGHTS, INITIAL_CAPITAL
- **服务配置**: SERVER_HOST, DASHBOARD_PORT, TELEGRAM_BOT_TOKEN/CHAT_ID

### 2. 策略版本化管理 (`quant/trading/strategy_config.py`)
- **StrategyVersion 数据类**: 封装 version, factor, factor_params, risk_params, allocation_params, universe
- **CURRENT_VERSION**: 当前活跃策略配置 (v1.1, oiv_chg_6h 因子)
- **StrategyConfigManager**: 基于 SQLite 的策略配置版本管理，支持配置变更追踪和回滚
- **懒加载代理**: `_LazyConfigManager` 避免 import 时执行数据库操作

### 3. DCA 独立配置 (`dca/config.py`)
- **基础参数**: DAILY_AMOUNT_RMB=30, DIP_AMOUNT_RMB=40, RMB_USDT_RATE=6.81
- **固定数量模式**: DAILY_QTY=0.01, DIP_QTY=0.02 (张数控制)
- **状态管理**: STATE_DIR/state/dca_state.json, EQUITY_LOG_FILE
- **Dashboard 端口**: 5001 (与主系统 5002 区分)

### 4. 环境变量加载机制
- **dotenv 支持**: 各模块通过 `load_dotenv()` 加载 `.env` 文件
- **优先级**: 环境变量 > .env 文件 > Python 模块默认值
- **关键环境变量**: 
  - `XNLH_ROOT`, `XNLH_DATA_DIR`: 项目根目录和数据目录
  - `OKX_API_KEY`, `OKX_API_SECRET`, `OKX_PASSPHRASE`: OKX 交易所凭证
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`: Telegram 通知
  - `DASHBOARD_USER`, `DASHBOARD_PASS`: Dashboard 认证
  - `LOG_LEVEL`, `HTTP_PROXY`: 日志级别和代理设置

## 设计决策与约定

### 配置分层策略
1. **基础设施层**: 路径、数据库连接通过 `settings.py` 集中管理
2. **业务逻辑层**: 策略参数通过 `strategy_config.py` 的版本化对象管理
3. **运行时层**: 敏感信息通过 `.env` 和环境变量注入
4. **模块级配置**: 特定功能模块的独立参数（如 DCA）在各自 config.py 中定义

### 安全约束
- **禁止硬编码**: API 密钥、密码等敏感信息必须通过环境变量或 `.env` 文件配置
- **Dashboard 认证**: 强制要求 `DASHBOARD_USER` 和 `DASHBOARD_PASS` 环境变量
- **OKX 凭证验证**: 启动时检查 `OKX_API_KEY`, `OKX_API_SECRET`, `OKX_PASSPHRASE` 是否配置

### 环境适配
- **本地开发**: 默认使用 Windows 路径 `D:/XNLH/...`
- **服务器部署**: 通过 `XNLH_ROOT` 和 `XNLH_DATA_DIR` 环境变量切换到 `/opt/xnlh/...`
- **Dashboard 双路径**: 同时加载项目内 `.env` 和服务器 `/opt/xnlh/.env` 作为后备

### 配置验证与监控
- **目录自动创建**: `ensure_dir()` 函数确保必要的日志、报告、备份目录存在
- **配置摘要打印**: 模块可执行时输出完整配置概览，便于调试
- **健康检查集成**: Dashboard 实时显示系统配置状态和服务健康情况