# XNLH 历史 Python 实盘交易模块归档 (Legacy Trading)

> **工单编号**: `T-OPS-28`  
> **归档时间**: 2026-10-09  
> **归档原则**: 妥善封存高价值历史资产，代码零丢弃；主目录瘦身去杂，解除实盘认知冲突。

---

## 一、为什么归档

线上真实的实盘交易引擎早在 2026-09-17 已全面收敛并切换至 **纯 Rust 原生单引擎架构**（`quant-rs/bins/xnlh-real`，常驻 systemd，毫秒级单一裁决官出场，内存 7.2MB）。
线上生产**完全没有一行 Python 实盘交易进程在运行**。

本目录下的 12 个模块属于早期 Python 实盘时代的执行层、订单流与仓位管理代码，在 Rust 化后已彻底退出生产业务。为了彻底解决活跃目录 `quant/trading/` 名不副实、误导认知与文件复杂堆叠问题，按 `T-OPS-28` 工单规程将这批高价值历史代码打包归档至此。

---

## 二、归档资产清单与历史职责

| 归档模块 | 历史架构职责 | 现役接替者 (纯 Rust) |
|---|---|---|
| `exchange.py` | 早期 Python 交易所连接器与 REST 下单适配器 | `quant-rs/crates/hl-client` |
| `shadow_exchange.py` | 早期影子模式（Shadow Trading）仿真撮合交易所 | `quant-rs/crates/hl-client` |
| `order_manager.py` | 早期 Python 订单状态跟踪与生命周期管理 | `quant-rs/bins/xnlh-real` (单一裁决官状态机) |
| `portfolio.py` | 早期仓位管理与多标的持仓数据结构 | `quant-rs/crates/portfolio-engine` |
| `portfolio_manager.py` | 早期并发持仓限额（Max 5）风控调度器 | `quant-rs/bins/xnlh-real` 内部并发风控 |
| `drawdown_monitor.py` | 早期系统净值回撤与日内峰值监控器 | `quant-rs/bins/xnlh-real` (peak_equity 实时持久化) |
| `bar_watch.py` | 早期 1H K 线整点对齐与触发监控 | `quant-rs/bins/xnlh-real` 整点定拍器 |
| `event_log.py` | 早期 SQLite 交易事件结构化日志记录器 | SQLite `trading_log.db` + Rust 原生落地 |
| `exit_rules.py` | 早期保本损（Break-Even）与移动止损出场规则 | `quant-rs/crates/sltp-engine` (毫秒级出场) |
| `monitor.py` | 早期交易健康度与心跳监控器 | `quant-rs/bins/xnlh-ops` + Go `xnlh-ctl` |
| `snapshot.py` | 早期系统状态内存快照生成器 | `quant-rs/bins/xnlh-real` 状态机快照 |
| `daily_report.py` | 早期每日盈亏统计与报表生成器 | `quant-rs/bins/xnlh-ops` 报表 |

---

## 三、兼容性与调用机制

为了保证历史回归单测（如 `test_task_board_regressions.py`）能够继续验证历史契约防回踩：
1. `quant/tests/conftest.py` 已将 `archive/legacy` 加入全局 `sys.path`；
2. `quant/trading/__init__.py` 通过 `__path__.append(...)` 机制对本归档目录进行了透明挂载；
3. 历史测试继续可用，同时主生产工作区保持纯净干练。
