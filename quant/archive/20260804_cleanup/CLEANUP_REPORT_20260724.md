# XNLH 量化系统架构优化报告

**日期**: 2026-07-24
**范围**: 目录清理与架构优化（不涉及trading/模块）
**备份位置**: archive/cleanup_20260724/

---

## 一、清理统计

| 目录 | 清理前 | 清理后 | 删除数 |
|------|--------|--------|--------|
| scripts/ | 101个 | 4个 | 97个 |
| research/tools/ | 58个 | 6个 | 52个 |
| shadow/ | 7个 | 0个(删除) | 7个 |
| execution/ | 10个 | 0个(删除) | 10个 |
| db/ | 2个 | 0个(删除) | 2个 |
| **总计** | **178个** | **10个** | **168个** |

---

## 二、详细清理内容

### 2.1 scripts/ (101 → 4)

**保留的脚本**：
- `backup.py` — 数据库备份
- `export_latest_data.py` — 导出最新数据
- `fetch_latest_to_local_db.py` — 同步服务器数据到本地
- `compare_backtest_vs_real_signals.py` — 回测vs实盘信号对比

**删除的脚本分类**：

| 类别 | 数量 | 示例 |
|------|------|------|
| check_* | 15个 | check_db_status.py, check_eth_data.py, check_hype_trailing_stop.py |
| debug_* | 3个 | debug_db.py |
| test_* | 12个 | test_cancel_stop_orders.py, test_order.py, test_risk_check.py |
| inspect_* | 5个 | inspect_balance_keys.py, inspect_binance.py |
| fix_* | 6个 | fix_decision_log_timestamps.py, fix_zec_double_record.py |
| compare_* | 4个 | compare_backtest_vs_real_signals.py (保留一个) |
| backtest_* | 8个 | backtest_local_today.py, backtest_recent_week.py |
| 其他临时 | 44个 | audit_old_vs_new.py, final_check_all.py等 |

### 2.2 research/tools/ (58 → 6)

**保留的工具**：
- `cancel_stop_order.py` — 取消止损单
- `ob_5min_backtest.py` — 5分钟OB回测
- `run_research.py` — 研究运行器
- `validate_factors.py` — 因子验证
- `validate_oi_factor.py` — OI因子验证
- `validate_oi_final.py` — OI因子最终验证

**删除的工具分类**：

| 类别 | 数量 | 示例 |
|------|------|------|
| 版本重复(v2-v5) | 8个 | cancel_stop_order_v2-v5.py, ob_5min_backtest_v2/v3.py |
| validate_vp系列 | 7个 | validate_vp.py/v2/eth/extended/orderbook/walkforward.py |
| celestial系列 | 8个 | advanced_celestial.py, lunar_declination_backtest.py |
| behavioral系列 | 3个 | behavioral_comprehensive/deep/patterns.py |
| 其他一次性 | 26个 | cycle_analysis.py, time_based_strategy.py等 |

### 2.3 shadow/ (7个 → 删除)

**删除原因**: 旧的shadow交易系统，功能已被`trading/shadow_exchange.py`替代。

**删除内容**:
- `ret6h_shadow.py` — BTC ret_6h shadow交易
- `fomo_shadow.py` — FOMO continuation shadow交易
- `cloud.py` — 云部署支持
- `config.py` — Shadow配置
- `trader.py` — Shadow trader
- `orderbook_collector.py` — Orderbook数据收集

### 2.4 execution/ (10个 → 删除)

**删除原因**: 旧的执行系统，功能已被`trading/engine.py`替代。

**删除内容**:
- `live_engine.py` — 旧版LiveEngine v2
- `ccxt_trader.py` — CCXT trader wrapper
- `config.py` — 旧配置(OKX)
- `signal_generator.py` — 旧信号生成
- `executor.py` — 旧订单执行
- `binance_data.py` — 旧Binance数据
- `ws_datasource.py` — WebSocket数据源
- `debug_signal.py` — 信号调试

### 2.5 db/ (2个 → 删除)

**删除原因**: 旧的数据库helper，功能已被`trading/db.py`替代。

**删除内容**:
- `database.py` — TradeDB类
- `__init__.py`

---

## 三、优化后的目录结构

```
D:/XNLH/quant/
├── trading/                # 生产交易系统 (不改动)
│   ├── engine.py           # 主引擎 (1484行)
│   ├── alpha_engine.py     # 信号生成 (oiv_chg_6h)
│   ├── models.py           # 数据模型
│   ├── portfolio.py        # 仓位管理
│   ├── risk.py             # 风控
│   ├── exchange.py         # 交易所接口
│   ├── shadow_exchange.py  # Shadow交易
│   ├── order_manager.py    # 订单管理
│   ├── monitor.py          # 交易记录
│   ├── alert.py            # Telegram报警
│   ├── health.py           # 健康检查
│   ├── strategy_config.py  # 策略配置
│   ├── drawdown_monitor.py # 回撤监控
│   ├── event_log.py        # 事件日志
│   ├── snapshot.py         # 数据快照
│   ├── daily_report.py     # 每日报告
│   └── db.py               # 数据库连接
│
├── backtest/               # 回测引擎
│   ├── engine.py           # SLTPEngine (999行)
│   ├── backtest_oiv_6h.py  # oiv_chg_6h回测
│   ├── engine_registry.py  # 引擎参数注册
│   ├── optimizer.py        # 参数优化
│   ├── walk_forward_*.py   # Walk-Forward
│   └── regime/             # 市场regime检测
│
├── validation/             # 验证系统
│   ├── pipeline.py         # 5-gate因子验证
│   ├── strategy/
│   │   └── run_all.py      # 9-gate回测审计
│   └── trading/
│       └── run_all.py      # 交易验证
│
├── research/               # 研究框架
│   ├── PIPELINE.md         # 研究流程
│   ├── PROTOCOL.md         # 7层验证协议
│   ├── ALPHA_REGISTRY.md   # 因子总表
│   ├── RESEARCH_LOG.md     # 研究日志
│   ├── features/           # Feature计算
│   ├── tests/              # 统计验证
│   ├── prototype/          # 原型策略
│   ├── ideas/              # 假设
│   ├── experiments/        # 实验记录
│   ├── tools/              # 研究工具 (6个)
│   ├── agent/              # 研究agent
│   └── alpha_factory/      # Alpha生成工厂
│
├── alpha/                  # Alpha注册表
│   ├── registry.py         # AlphaRegistry
│   └── alpha_registry.db   # 注册数据库
│
├── factor_library/         # 已验证因子库
│   ├── LIFECYCLE.md        # 生命周期追踪
│   └── {factor_name}/      # 每个因子的alpha_card.yaml
│
├── features/               # Feature系统
│   ├── store.py            # Feature Store (55个feature)
│   ├── importance.py       # Feature重要性
│   └── metadata.py         # Feature元数据
│
├── risk/                   # 风控工具
│   ├── position_sizer.py   # 仓位计算
│   └── decay_monitor.py    # 因子衰减监控
│
├── data/                   # 数据系统
│   ├── query.py            # 数据加载 (DuckDB)
│   ├── alpha_os.db         # OI/OHLCV/Funding
│   ├── clean_data.db       # 跨资产OHLCV
│   └── fetch_*.py          # 数据抓取脚本
│
├── dashboard/              # Web Dashboard
│   ├── app.py              # Flask应用
│   └── templates/          # HTML模板
│
├── knowledge/              # 知识库
│   ├── base.py             # Alpha知识库
│   └── ALPHA_KNOWLEDGE_BASE.md
│
├── regime/                 # 市场Regime
│   └── market_regime.py    # Regime检测
│
├── alpha_os/               # Alpha OS数据管道
│   ├── run.py              # 管道编排
│   ├── live_data.py        # 实时数据
│   └── live_feature.py     # 实时Feature
│
├── scripts/                # 运维脚本 (4个)
│   ├── backup.py           # 数据库备份
│   ├── export_latest_data.py
│   ├── fetch_latest_to_local_db.py
│   └── compare_backtest_vs_real_signals.py
│
├── archive/                # 归档
│   └── cleanup_20260724/   # 本次清理备份
│       ├── scripts/        # 97个旧脚本
│       ├── research_tools/ # 52个旧工具
│       ├── shadow/         # 旧shadow系统
│       ├── execution/      # 旧执行系统
│       └── db/             # 旧数据库helper
│
├── experiment/             # 实验管理
├── validators/             # 验证器
├── reports/                # 报告
├── docs/                   # 文档
├── logs/                   # 日志
└── quant/                  # 子包
```

---

## 四、架构优化总结

### 4.1 清理效果

- **文件数**: 629个Python文件（清理前约800+个）
- **目录数**: 28个顶级目录 → 23个
- **重复代码**: 大幅减少（版本堆积、一次性脚本）

### 4.2 保留的核心模块

| 模块 | 职责 | 文件数 |
|------|------|--------|
| trading/ | 生产交易 | 16个 |
| backtest/ | 回测引擎 | 10个 |
| validation/ | 验证系统 | 5个 |
| research/ | 研究框架 | 20个 |
| alpha/ | 注册表 | 2个 |
| factor_library/ | 因子库 | 23个 |
| features/ | Feature系统 | 8个 |
| risk/ | 风控工具 | 3个 |
| data/ | 数据系统 | 15个 |
| dashboard/ | Web界面 | 6个 |

### 4.3 待优化项（后续Phase）

| Phase | 内容 | 预计时间 |
|-------|------|----------|
| Phase 2 | 配置集中管理 (config/settings.py) | 2天 |
| Phase 3 | engine.py拆分 (1484行→4个文件) | 3天 |
| Phase 4 | 数据库整合 (8个.db→3个) | 2天 |
| Phase 5 | 统一Direction枚举 | 1天 |

---

## 五、注意事项

1. **trading/模块未改动** — 所有生产代码保持原样
2. **备份完整** — 所有删除的文件都在`archive/cleanup_20260724/`中
3. **功能无损** — 删除的都是旧版本/一次性脚本，核心功能不受影响
4. **数据库不变** — 所有.db文件保持原样

---

> 本次优化专注于目录清理和架构整理，不涉及交易逻辑修改。
> 下一步：配置集中管理 (Phase 2)
