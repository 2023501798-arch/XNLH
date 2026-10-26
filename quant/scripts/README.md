# 脚本职责与状态矩阵 (`quant/scripts/`)

运维主命令已全面收拢至 Go 二进制 (`quant-go/bin/xnlh-ctl`)。
Python 脚本仅保留异构对账判官、生产基础环境工具与回归对照组。

入口按职责区分，保持原 CLI 路径：

- 日常检查：`code_check.py`；回测主入口：`run_modular_backtest.py`。
- 选股和采集相关维护：见第 2 节；实际调度以服务模板及 crontab 发布清单为准。
- 异构审计与冻结对照：见第 1、3、4 节。冻结引擎实现集中在 `quant/reference/trading/`，继续通过旧 `trading.*` 接口验证，不随生产清单发布。
- `sync_assets.py --check` 用于双端页面资源只读比对；实际写入操作按当前工具的显式命令和帮助执行。

---

## 1. 核心异构门禁判官 (永久保留 Python，防自指偏见)

| 脚本 | 核心职责 | 调用路径 |
| :--- | :--- | :--- |
| `code_check.py` | 全系统聚合门禁 (AST/参数/物理撮合/Ops/Go单测) | 日常默认快速模式；提 PR 合入前必跑 `python quant/scripts/code_check.py --full`；纯文档见 AGENTS §1 |
| `param_audit.py` | 白盒参数 50/50 项跨端同源审计 | 由 `code_check.py` 调度 |
| `verify_integration.py` | 选股输出到撮合装载全链集成门禁 | 由 `code_check.py` 调度 |
| `compare_rust_py.py` | Python 回测 vs Rust 引擎逐笔物理撮合对账 | 由 `code_check.py` 调度 |
| `rust_contract_audit.py` | Rust 代码库契约与未处理错误静态审计 | 由 `code_check.py` 调度 |
| `verify_ops_parity.py` | Python vs Rust 运维指标与面包度计算等价性 | 由 `code_check.py` 调度 |

---

## 2. 生产运行与发布依赖 (在役维护)

| 脚本 | 核心职责 | 调用路径 |
| :--- | :--- | :--- |
| `check_breadth.py` | 计算市场面包度指标与状态判定 | 云端 crontab / ops 调度 |
| `init_trading_db.py` | 初始化空交易数据库表结构 | 部署流程 / 单测 |
| `backfill_hl_history.py` | 历史 1H 行情补录工具 | 按需调用 |
| `market_collector.py` | 行情轮询采集服务 | `xnlh-market-collector.service` |
| `deploy_rust_binary.py` | Rust 二进制构建核验与发布 | 生产变更发布 |

---

## 3. 策略基准回测

| 脚本 | 核心职责 | 状态 |
| :--- | :--- | :--- |
| **`run_modular_backtest.py`** | **回测主入口**：四阶段算子管道（选池/门禁/信号/出场）+ 实验台账落库 + 富看板报告 + 实验列举/比较。所有常用变化都走命令行参数，**不需要另写回测脚本** | **现役主入口**；回测能力、参数、查询与比较、常见错误的完整说明见 [`quant/backtest/README.md`](../backtest/README.md) |
| `backtest_hl_baseline.py` | 单体基准脚本，正式基线 +28.58% / 76 笔的来源 | 活跃基准，单测依赖；日常已被主入口覆盖，复现基线锚点时用 |

> 查询模式（`--list` / `--compare` / `--compare-baseline`）以**只读**方式打开 `experiments.db`；
> 台账不存在时明确报错并退出（退出码 2），不会凭空建库。完整参数表见回测 README §4。

---

## 4. 存量对照组 (日常运维一律改用 `quant-go/bin/xnlh-ctl`)

以下脚本因回归测试套件 (`test_risk_review_regressions.py`) 或跨语言对照保留，日常运维禁止调用：

| 脚本 | 现状与痛点 | 现役替代命令 (`quant-go/bin/xnlh-ctl`) |
| :--- | :--- | :--- |
| `healthcheck.py` | 冷启动慢 (~60s) | `xnlh-ctl check` (30ms) |
| `audit_hl_account.py` | 串行拉取 (~20s) | `xnlh-ctl account` (1.5s) |
| `audit_hl_liquidity.py` | 缺乏滑点门禁 | `xnlh-ctl liquidity` (4s) |
| `compare_trades.py` | 格式简陋 (~12s) | `xnlh-ctl trades` (24ms) |
| `deploy.py` | 存量部署脚本 | `xnlh-ctl deploy` (18ms) |
| `sync_market_data.py` | 存量数据同步 | 受回归测试保护 |

> 历史一次性及废弃脚本已归档至 `archive/scripts/`。

---

## 5. 新建 worktree 后补 gitignored 资产四步

① `ln -sfn` 链接 `data/*.db` 与 `quant/universe/universe.db`；  
② `trading_log.db` 若是残留实体文件，改成软链；  
③ `cargo build --release --bin xnlh-real --bin xnlh-ops --bin backtest-cli`；  
④ 复跑 `python quant/scripts/code_check.py --full` 必须 13/13 PASS。

