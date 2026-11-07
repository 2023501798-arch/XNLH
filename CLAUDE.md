# CLAUDE.md

XNLH 多资产量化交易系统。两条线：Rust 负责生产撮合和运维（`xnlh-real`、`xnlh-ops`），Python 负责离线投研、周二选股、只读面板和本机运维脚本。
行为边界遵循 `AGENTS.md`，编码与沟通风格遵循 `GEMINI.md`。

> **必读指针**：动规则、做决策、接任务前，`quant/docs/DECISIONS.md` 与 `quant/docs/TASK_BOARD.md` 是必读，不是可查。

---

## 1. 任务 → 文件映射表 (Task-to-File Map)

| 任务场景 | 核心目标文件 | 验证方式 |
|---|---|---|
| 查看/修改风控参数 | `quant-rs/bins/xnlh-real/src/config.rs` ↔ 本文 §3 | `cargo test -p xnlh-real` |
| 调整突破策略信号 | `quant/trading/signal_builder.py` ↔ `quant-rs/crates/signal-builder/` | `python quant/scripts/compare_rust_py.py` |
| 周二选股打分/换池 | `quant/universe/run_daily.py` ↔ `quant/universe/asset_score_v2.py` | `pytest quant/tests/test_rotation_freeze.py` |
| 实盘对账与健康检查 | `xnlh-ops doctor`（服务器）/ `quant/scripts/control.py status`（本机）/ `compare_trades.py --live-db <副本>` | `control.py status` 只读 |
| 生产部署与备份 | `quant/scripts/release_real.sh`（引擎）/ `release_files.sh`（ops 和文件）/ `pull_backups.py` | 报备四要素等用户批准，禁止私自执行 |
| 全量代码合入门禁 | `quant/scripts/code_check.py` | `python quant/scripts/code_check.py --full`，提 PR 合入前必跑；纯文档见 AGENTS §1 |
| 临时测试与排查脚本 | 唯一目录：`scratch/` | 随用随清，严禁入 git |
| 文档地图与资产台账 | `README.md` §文档地图 | 上限与例外见 README.md「规则约束」 |

---

## 2. 生产数据库读写矩阵 (单一事实源)

生产数据库位于 `/opt/xnlh/data/` 与 `/opt/xnlh/quant/universe/`（本地对应 `data/`）：

| 数据库 | 核心数据表 | 写入方 | 只读方 | 业务约束 |
|---|---|---|---|---|
| `trading_log.db` | `trades`, `equity`, `position_snapshots` | **Rust `xnlh-real`** (独占) | Python 看板, 对账工具 | 核心账本，Python 严禁写入 |
| `trading_log.db` | `shadow_state` | **Rust `xnlh-real`** / **`xnlh-ops breadth`** (07:15) / **Python `run_daily`** (周二镜像) / **`oos_parity.py --auto`** (历史预注册门禁告警) | 看板, 对账工具, `xnlh-real gate.rs` | 门禁状态与选股/熔断影子键 |
| `trading_log.db` | `pool_symbols` | **Python `run_daily.py`** (独占) | Rust `xnlh-real`, 看板 | 双周换池单事务原子写 (5 标的) |
| `alpha_os.db` | `ohlcv_1h` | **Rust `xnlh-real`** (池内 5 标的, 整点) / **`xnlh-ops`** (全宇宙, 每日 07:15 补至当日 06:00) | 策略信号, 面包度计算, 看板 | 行情总库；池内按小时、全宇宙按**日频**刷新 |
| `hyperliquid_1h.db` | `ohlcv_1h` | **Python `run_daily.py`** | 选股打分, 离线回测与研究 | 历史 1H K 线库 |
| `universe.db` | `symbols`, `asset_scores`, `rolling_eval` | **Python `run_daily.py`** (独占) | 看板, 选股对账 | 选股引擎内部状态与打分 |

- **环境实体区别（F04，2026-10-13 核对）**：上述表描述生产逻辑职责。生产13:02副本清单记录四个不同实体；本地 data/hyperliquid_1h.db -> alpha_os.db 是同一物理行情库的两个入口，不能按独立写权限域或两份备份描述。以 Path.resolve() 与设备/inode识别实体，备份按实体去重并保留逻辑名映射；只读方两条入口均须只读打开。当前保留别名，拔链/分库/路径重写仍按AGENTS先审批计划。本地镜像不代表当前生产新鲜度。

- 看板进程 (`quant/dashboard/app.py`) 全局只读 (`mode=ro`)，禁止任何写操作。
- `quant/trading/` 虽禁作实盘主进程，但仍为选股在役依赖（`run_daily` 经 `trading.state` 写 `shadow_state`，12 个文件在 import 闭包中随部署上云）。
- **资金安全底线**：Master 钱包冷存资金所有权，云端仅持有无提现权限的 Agent Wallet 代理私钥。

---

## 3. 现役风控参数与硬限制

- **单标的仓位上限**: `WEIGHT_PER_ASSET = 0.20` (单笔 20%，2.0x 杠杆下名义敞口 40%，5 仓打满 200%)。
- **累计最大回撤熔断**: `MAX_DRAWDOWN_LIMIT = 0.10` (高位回撤 ≥10% 停机告警)。
- **单日亏损熔断**: `DAILY_LOSS_LIMIT = 0.05` (日损 ≥5% 停机)。
- **连续亏损熔断**: `CONSECUTIVE_LOSS_LIMIT = 6` (连续 6 笔亏损停机，冷却 12 小时)。
- **出场控制**: Plan C 保本锁 (+1.5% 触发，挂成本 +0.2%)、硬止损 3%、跟踪止盈 1.5%、止盈 8%、持仓上限 3 小时、当日收盘强平 (EOD)。
