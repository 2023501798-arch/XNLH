# XNLH 历史 Python 生产代码归档说明 (Archive)
doc_id: ARCHIVE-001
updated_utc: 2026-09-18T00:00:00Z

## 1. 架构变迁背景
根据 `PLAN-RUST-CONV-001` 与生产验收决策（DEC-20260917-01、DEC-20260917-02）：
XNLH 已全面完成向 **纯 Rust 生产单引擎架构** 的收敛。
云端生产服务器的所有实盘进程与定时调度任务已全量切换为 Rust 原生编译二进制：
- **实盘交易引擎**: `quant-rs/bins/xnlh-real` (常驻 systemd 服务，内存 20.2MB，WS 毫秒级出场)
- **生产运维与门禁**: `quant-rs/bins/xnlh-ops` (`breadth`, `refresh`, `heartbeat`, `reconcile`, `rotate`)

## 2. 目录职责分工与豁免层
| 目录 | 状态 | 职责说明 |
|---|---|---|
| `quant-rs/` | **生产主干 (Rust)** | 唯一的线上实盘执行引擎、运维工具与回测引擎 |
| `quant/dashboard/` | 只读保留 (Python) | 运维 Web 监控面板 (只读 SQLite 库，无写入权限) |
| `quant/scripts/` | 验证豁免层 (Python) | 双端同源对账（`compare_rust_py.py`、`verify_ops_parity.py`）及部署脚本 |
| `quant/research/` | 探索保留 (Python) | 因子离线分析、数据探索、Jupyter 实验 |
| `quant/trading/` | 冻结基准 (Python) | 保留作为双端同源物理对账的 Python 对照镜像及 243 项单测目标，**严禁作为生产进程运行** |
| `quant/universe/` | 生产交接中 (Python) | **选股生产对照与过渡** — 现役周频选股管线。Rust `universe-engine` 与 `xnlh-ops rotate --full` 已完成 100% 同源对齐验证，待 2026-09-29 接管（`DEC-20260925-02`）|
| `quant/run_real.py` | 废弃归档 (Python) | 旧实盘入口，已由 `xnlh-real` 彻底替代，线上服务配置已物理拔除 |

## 3. 历史阶段报告与交接归档 (`archive/reports/`)
以下历史阶段性调研、上线交接、故障复盘及基准快照已移出活文档目录 `quant/docs/`：
- `HANDOVER_SUMMARY_20260910.md`: 2026-09-10 阶段交接与架构梳理
- `PRODUCTION_BASELINE_SNAPSHOT_20260912.md`: 割接 Hyperliquid 前旧币安基准快照
- `MARKET_TAGS_202608.md`: 2026年8月阶段性市场行情标签
- `WSL_SWITCHOVER_20260824.md`: WSL 环境割接复盘
- `BUG_AUDIT_20260823.md`: 8月系统性缺陷清账
- `MIGRATION_MANUAL_20260829.md`: 早期环境迁移指南
- `HL_MIGRATION_BACKLOG_20260908.md`: Hyperliquid 早期迁移积压列表
- `HL_EXEC_AUDIT_FIX_20260912.md`: L1 割接执行审计与修复复盘
- `BREADTH_GATE_20260903.md`: 面包度早期算法调研
- `BREADTH_GATE_STOCK_PURITY_20260906.md`: 股票纯度与数据源过滤报告
- `RISK_ENVELOPE_REPORT.md`: 风控包络线分析报告
- `factor_mining_hl_20260911.md`: 早期 Hyperliquid 因子离线挖掘报告
- `factor_auth_scan_hl_20260911.md`: 早期 158 因子认证扫描底稿
- `regime_profile_dual_mode.md`: 动量双模策略市场状态分布底稿

## 4. 历史退役独立子系统 (`archive/legacy_*`)
- `archive/legacy_dca/`: 早期针对 OKX 平台的合约定投系统（包含定投引擎、回测对比、简易看板，已于 2026-08 停用）。
- `archive/legacy_options/` & `archive/legacy_options_rs/`: 欧式期权子系统 Python 原型与 Rust 核心（因缺乏真实历史数据源未完成验收，封存归档）。

## 5. 平台历史文档与台账归档 (`archive/docs/`)
- `TASK_BOARD_20260920.md`: 2026-09-20 及之前历史已完成工单台账 (~135 KB)
- `DECISIONS_ARCHIVE_20260920.md`: 2026-09-20 及之前早期架构决策台账 (~131 KB)
- `CHANGELOG_HISTORY.md`: `CLAUDE.md` 顶部 25 轮早期发布战报剥离归档 (LOG-001)
- `RUNBOOK_SHORT_ROLLOUT.md`: 做空恢复 (T-72) 灰度上线与回滚 SOP (RUN-003)
- `AUDIT_RECONCILE_COVERAGE.md`: 对账脚本覆盖完整性扫描与审计记录 (AUD-001)

