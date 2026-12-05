# CLAUDE.md

XNLH：Hyperliquid 上的预测市场与链上交易系统。Rust 放交易所客户端、共用核心和运维工具（`quant-rs/`）；Python 放链上录制、xyz 采集、1m 同步、只读面板、研究、发布和备份（`quant/`）。
行为边界遵循 `AGENTS.md`，编码与沟通风格遵循 `GEMINI.md`。2026-11-08 以前的突破策略、选股、回测和交易引擎在标签 `pre-restructure-20261108`。

> **必读指针**：动规则、做决策、接任务前，`quant/docs/DECISIONS.md` 与 `quant/docs/TASK_BOARD.md` 是必读，不是可查。方向以 `quant/research/PM_BLUEPRINT.md` 为准。

---

## 1. 任务 → 文件映射表

| 任务场景 | 核心文件 | 验证方式 |
|---|---|---|
| 结果合约定价、波动率 | `quant/research/pm_pricing.py` | `pytest quant/tests/test_pm_pricing.py` |
| 读录制下来的数据 | `quant/research/pm_data.py` | `pytest quant/tests/test_pm_data.py` |
| 链上录制器 | `quant/scripts/onchain_recorder.py` ↔ `quant/services/xnlh-onchain-recorder.service` | `pytest quant/tests/test_onchain_recorder.py` |
| 面板 | `quant/dashboard/app.py`、`status.py`、`static/js/panel.js` | `pytest quant/tests/test_dashboard_status.py` |
| 交易时段、市场日历 | `quant/core/sessions.py`、`quant/config/market_calendar.py` ↔ `contracts/market-calendar.*` | `python quant/scripts/generate_market_calendar.py --check` |
| 资产编号 | `contracts/asset-identity.*` → `quant/hl/symbols.py`、`hl-client` | `python quant/scripts/generate_asset_identity.py --check` |
| 交易所客户端（Rust） | `quant-rs/crates/hl-client/` | `cargo test --workspace --offline` |
| 生产发布与备份 | `quant/scripts/release_files.sh`、`release_manifest.py`、`pull_backups.py` | 发布前按 AGENTS 报备，等用户批准 |
| 合入门禁 | `quant/scripts/code_check.py` | `python quant/scripts/code_check.py --full`（六道） |
| 临时脚本 | 只放 `scratch/` | 不进 git |

---

## 2. 服务器停服记录与历史数据布局

最近一次仓库记录（2026-11-18，见 [DEC-20261118-01](quant/docs/DECISIONS.md#decision-dec-20261118-01-shutdown-cleanup)）显示，录制器、采集器和面板服务已停用并移除，远端数据与备份当时保留。主机退订和环境文件事项仍列在[任务面板](quant/docs/TASK_BOARD.md)。这不是实时服务器状态。

本机备份在 `D:\XNLH-backup\`。下表描述停服前的服务器数据布局与写入方，仅作历史参考：

| 位置 | 内容 | 写入方 | 保留 |
|---|---|---|---|
| `onchain/` | 结果市场合约与最活跃永续的盘口、成交、标记价、合约清单与结算 | `xnlh-onchain-recorder` | 服务器 3 天，本机长期 |
| `market_data/`、`trades/` | xyz 股票永续盘口和成交 | `xnlh-market-collector` | 服务器 14 天，本机长期 |
| `candles_1m/` | 120 个 xyz 标的的 1m K 线 | `sync_candles_1m.py`（每天 08:00 UTC） | 长期 |
| `alpha_os.db` | 全宇宙 1 小时线 | `xnlh-ops breadth --refresh`（每天 07:15 UTC，不写门控） | 长期 |
| `trading_log.db` | 旧引擎的账本，引擎已停 | 无人写入 | 只读保留 |

- 面板只读，不持有私钥；环境里出现凭据就拒绝启动。
- 读生产数据库要单独取得同意，只用 `.backup` 副本。
- **资金安全底线**：主钱包冷存资金，服务器只持有无提现权限的代理钱包私钥。

---

## 3. 风险上限（user 2026-11-08 定）

- 结果市场实盘总止损 200 U，到了就停，等 user 决定。
- 单日最多亏 50 U，同一到期时间合计最多亏 60 U，单份合约最多压 30 U，每次 10 到 20 U。
- 上实盘前，模型校准和扣费后的验证都要过；平台上只留够用的资金，利润定期提走。
