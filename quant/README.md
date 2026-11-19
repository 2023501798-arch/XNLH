# quant/ — Python：录制、面板、研究、运维

主干保留研究、离线 Python 回测引擎与只读运维工具；2026-11-08 以前的实盘突破引擎与 Rust 回测扩展保存在标签 `pre-restructure-20261108` 里。

## 目录

| 目录 | 做什么 | 上服务器吗 |
|---|---|---|
| `backtest/` | 四阶段模块化回测引擎、`SLTPEngine`、`PortfolioBacktestEngine`、`DuckDBCatalog` 与冻结参数预设（见 [backtest/README.md](backtest/README.md)） | 否 |
| `config/` | 市场日历、交易时段指纹、路径解析 | 是 |
| `core/` | 共用小件：交易时段判断 `sessions.py`、Telegram 告警 `alert.py` 与可选 Rust 加速桥 `rust_accel.py` | 是（`rust_accel.py` 仅本机） |
| `hl/` | Hyperliquid 只读客户端 `client.py`、标的与精度映射 `symbols.py`，以及发布用的 `hl_meta.json` 种子 | 是 |
| `dashboard/` | 只读面板：`app.py`（登录、拒绝带密钥的环境、路由）、`status.py`（各部分单独读取）、模板和静态文件 | 是 |
| `scripts/` | 录制、同步、回测、发布、备份、门禁，见下表 | 部分 |
| `research/` | 定价、数据读取、研究规格与结果、登记表，见 [research/README.md](research/README.md) | 否 |
| `services/` | systemd 单元、crontab 副本、logrotate | 是 |
| `tests/` | Python 测试 | 否 |
| `trading/` | 回测共用的纯只读信号生成、因子基类与标的参数配置（不含实盘执行） | 否 |
| `universe/` | 回测共用的只读选池与滚动回测评估模块（`rolling_backtest.py`、`asset_score_v2.py`、`config.py`） | 否 |

## scripts/

| 文件 | 做什么 |
|---|---|
| `scripts/run_modular_backtest.py` | **回测主入口**：四阶段模块化管道回测 CLI、实验台账查询与比较 |
| `scripts/backtest_hl_baseline.py` | 单体回测基准脚本 |
| `scripts/check_breadth.py` | 面包度门禁只读历史计算与诊断工具 |
| `scripts/onchain_recorder.py` | 链上录制器：结果市场合约和最活跃永续的盘口、成交、标记价，以及结算 |
| `scripts/market_collector.py` | xyz 股票永续的盘口和成交采集器 |
| `scripts/sync_candles_1m.py` | 每天 08:00 UTC 抓 1m K 线 |
| `scripts/watch.py` | 巡检：每 5 分钟看服务、数据新鲜度、磁盘和账户，有问题发 Telegram；每天一份日报 |
| `pull_backups.py`、`server_link.py` | 本机每天拉回服务器备份、1m K 线和录制数据 |
| `release_files.sh`、`release_lib.sh`、`release_manifest.py` | 把 main 上的文件发布到服务器；清单列出服务器要的全部文件 |
| `code_check.py`、`gate_receipt.py` | 门禁：语法、未定义名字、契约、Python 测试、Rust 测试、文档 |
| `generate_asset_identity.py`、`generate_market_calendar.py`、`check_market_calendar.py` | 由 `contracts/` 生成并核对资产编号和市场日历 |

## 规矩

- 运行数据只认仓库根 `data/` 或 `$XNLH_DATA_DIR`；`quant/data/` 已移除，不再作为回退。
- 面板只读，不持有任何私钥；环境里出现凭据就拒绝启动。
- 服务器上的代码改动只走 `release_files.sh`，先合入 main 再发布。
- 临时脚本只放 `scratch/`，不进 git。
