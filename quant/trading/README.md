# quant/trading/ — 交易域模块：冻结基准与在役依赖

> **现状（2026-09-21）**：生产实盘执行已由纯 Rust 引擎承担 —— `quant-rs` 的 `xnlh-real`
> （双轨：WS 毫秒级出场 + REST 1s 兜底、UTC 整点入场）与 `xnlh-ops`（运维工具链）。
>
> 本目录 = **冻结基准（Python 对照镜像）**：保留用于双端同源物理对账与单测，
> **严禁作为生产进程运行**（归档声明见 `archive/README.md`；旧入口 `quant/run_real.py` 已退役）。
> 引擎期模块（`engine.py` / `risk.py` / `order_manager.py` / `alpha_engine.py` …）不再驱动生产；
> 生产执行与风控的权威描述见 `CLAUDE.md` 与 `quant-rs/README.md`。

---

## 一、仍被在役 Python 链路引用的模块（活跃面）

| 模块 | 在役用途 | 调用方 |
|:---|:---|:---|
| `pool_bridge.py` | 选股池 → `trading_log.db: pool_symbols`（引擎整点热装载，无需重启）| 周二 `run_daily` step4.5 |
| `strategy_config.py` | 池权重/合约配置注册（桥接、面板共用）| pool_bridge / 面板 / `config.settings` |
| `db.py` | `trading_log.db` 连接门面 | pool_bridge / 审计工具 |
| `state.py` | `shadow_state` 键值读写（门禁状态镜像等）| run_daily step46 / oos_parity |
| `alert.py` | Telegram 告警（Python 侧：选股/桥接/门禁周报）| run_daily 各步 |
| `signal_builder.py` | 信号函数 **Python 蓝本**（与 Rust `signal-builder` 物理同源）| 面板重算 / 对账 / 研究 / `config/market_calendar` |
| `factor_base.py` + `factors/` | 因子框架与注册表（面板展示与研究用）| 面板 `/api/*` |
| `health.py` | 面板健康检查（只读）| 面板 `/api/health` |
| `models.py` | 订单/信号数据结构（工具链与测试共用）| `quant/hl` / 审计工具 |
| `risk.py` / `engine.py` / `alpha_engine.py` | 参数交叉审计对象与集成验证蓝本 | `param_audit.py` / `verify_integration.py` |

## 二、历史退役归档（`T-OPS-28` 归档至 `archive/legacy/trading/`）

以下 12 个早期 Python 实盘时代的执行层、订单流与仓位监控模块已于 2026-10-09 完整归档至 [`archive/legacy/trading/`](../../archive/legacy/trading/README.md)，并通过 `quant/trading/__init__.py` 透明兼容挂载供历史单测寻址：

`exchange.py` / `shadow_exchange.py` / `order_manager.py` / `portfolio.py` / `portfolio_manager.py` / `drawdown_monitor.py` / `bar_watch.py` / `event_log.py` / `exit_rules.py` / `monitor.py` / `snapshot.py` / `daily_report.py`。

## 三、纪律

1. 本目录代码**不得启动为生产进程**（AGENTS.md 铁律）；研究、回测、对账、面板可引用。
2. 修改 `signal_builder.py` 等**对账蓝本**前，先跑双端对账（`compare_rust_py.py`），维持"Python 回测 = Rust 引擎 = 实盘"三方同源。
3. 生产执行、门禁、熔断、SL 机制的权威描述见 `CLAUDE.md` 与 `quant-rs/README.md`。
