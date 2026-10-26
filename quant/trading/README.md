# quant/trading/ — 交易域模块：冻结基准与在役依赖

> **目录职责（2026-10-26）**：本目录保留面板、选股、采集、研究共用的信号、模型、数据库门面、状态、桥接、告警与因子框架。
>
> 冻结执行参考已集中到 [`../reference/trading/`](../reference/trading/)；
> **严禁作为生产进程运行**。Python 实盘旧入口 `quant/run_real.py` 保持退役，生产执行仍由 Rust `xnlh-real` 承担。
>
> 旧 `trading.*` 导入接口保留：包内唯一兼容搜索路径指向参考目录，不再指向历史归档。
> `alpha_engine.py` / `engine.py` / `risk.py` / `health.py` 的实现文件位于参考目录；
> 其类名、参数、单例和测试 monkeypatch 路径保持不变。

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
| `models.py` | 订单/信号数据结构（工具链与测试共用）| `quant/hl` / 审计工具 |

## 二、冻结执行参考与历史材料

[`../reference/trading/`](../reference/trading/) 存放十六个仍供本地验证的实现：

- 原本混放在本目录的四个模块：`alpha_engine`、`engine`、`risk`、`health`。
- 原 `archive/legacy/trading/` 挂载的十二个模块：`bar_watch`、`daily_report`、`drawdown_monitor`、`event_log`、`exchange`、`exit_rules`、`monitor`、`order_manager`、`portfolio`、`portfolio_manager`、`shadow_exchange`、`snapshot`。

四个冻结引擎模块用于参数审计、集成验证和回归测试；其中 health 只由冻结引擎引用，不是现役面板健康接口。
这些文件原样迁移，不修改交易计算；调用仍使用 `trading.*`，不增加 `quant.reference.*` 公共接口。
历史归档位置只保留迁移说明，不保留第二份实现。其他历史入口与证据继续留在归档区。

默认生产清单排除参考目录；只有本目录的现役共享模块随原有清单发布。
打包后的真实入口导入测试验证面板、选股和采集链不依赖参考目录或历史归档。
迁移清单与验证见[整理记录](../../archive/docs/DIRECTORY_CLARITY_CODEX_20261026.md)。

## 三、纪律

1. 本目录代码**不得启动为生产进程**（AGENTS.md 铁律）；研究、回测、对账、面板可引用。
2. 修改 `signal_builder.py` 等**对账蓝本**前，先跑双端对账（`compare_rust_py.py`），维持"Python 回测 = Rust 引擎 = 实盘"三方同源。
3. 生产执行、门禁、熔断、SL 机制的权威描述见 `CLAUDE.md` 与 `quant-rs/README.md`。
