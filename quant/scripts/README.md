# 脚本职责与状态矩阵 (`quant/scripts/`)

运维用 `xnlh-ops`（服务器）和本目录脚本。应急控制用 `control.py`。

入口按职责区分，保持原 CLI 路径：

- 日常检查：`code_check.py`；回测主入口：`run_modular_backtest.py`。
- 选股和采集相关维护：见第 2 节；实际调度以服务模板及 crontab 发布清单为准。
- 异构审计与冻结对照：见第 1、3、4 节。退役的 Python 引擎已删除。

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
| `sync_candles_1m.py` | 每天保存已收完的 1m K 线（交易所只留约 3.5 天），`data/candles_1m/标的/日期.csv.gz`，不过期 | 云端 crontab 08:00 UTC |
| `release_real.sh` | 门禁、快进 main、替换 `xnlh-real`，失败自动回退（调 `release_cutover.py`） | 需用户“执行” |
| `release_manifest.py` | 服务器需要的仓库文件清单，换服务器时用它打包 | 被测试和恢复步骤使用 |
| `release_files.sh` | 用 main 上的提交替换 `xnlh-ops` 和仓库文件，失败放回旧件，不碰引擎 | 需用户授权 |
| `control.py` | 本机应急控制：`status`、`trip`、`untrip`、`resume-review`、`halt`，只依赖 SSH、sqlite3 和 systemctl | 写操作需 `--confirm` 和用户授权 |
| `server_link.py` | 经本地代理连服务器，供上面的脚本共用 | 被调用 |
| `pull_backups.py` | 把服务器最新账本和选股库备份拉到本机并逐份校验 | 本机每日运行，`--status` 看新鲜度 |

---

## 2.1 备份与恢复

**本机备份**：`python3 quant/scripts/pull_backups.py` 拉到 `D:\XNLH-backup\<日期>\`，只读服务器。校验摘要、解压、`quick_check`、风控键、交易池和记录新鲜度，成交数变少时保留旧份。服务器只留 7 天，所以本机至少每周要成功一次。

**定时拉取**：Windows 任务 `XNLH-PullBackups` 每天 11:30（北京时间）运行，电脑没开就在下次开机时补跑。它跑的是 `D:\XNLH-backup\tools\` 里的副本，不受仓库当前分支影响，日志在 `D:\XNLH-backup\pull.log`。**`pull_backups.py` 或 `server_link.py` 合入后要重新复制到这里。** 失败时经服务器 `xnlh-ops notify` 告警。成功时写 `/opt/xnlh/data/last_local_pull`，盘前自检超过 3 天黄、超过 6 天红；服务器只留 7 天备份。

**交易所比备份新**：账本备份最多差一天。恢复后先对账，再让引擎开仓。

**服务器失联且有持仓**

1. 用主钱包登录交易所，先看持仓和止损单。止损单在交易所，服务器失联不会撤掉它们。
2. 自行决定是否手动平仓。这一步只有你能做，云端只有代理钱包。
3. 服务器恢复或换机前，先在控制台确认旧机器已关机。**任何时刻只允许一台机器交易。**

**换服务器**（2026-11-07 在本机隔离环境按本节走过：第 2 至 5 步、面板、周二任务和引擎启动。没有在真实新机器上走过，systemd、cron 和真实钱包未验证）

1. Ubuntu 24.04，用户 `admin` 免密 sudo，时区 UTC，sshd 开 2222。装 `sqlite3`、`python3-venv`。发布和应急控制都要用 sudo，定时备份要用 `sqlite3`。
2. 在 main 上运行 `python3 quant/scripts/release_manifest.py | tar -czf payload.tgz -T -`，解到 `/opt/xnlh`，建 `.venv` 并装 `quant/requirements.txt`，在本地构建 `xnlh-real` 和 `xnlh-ops` 放到 `bin/`。面板视频 `wallpaper.mp4` 不在清单里，要的话单独放。
3. 手工放回 `.env` 和 `.env.dashboard`，权限 600。它们不在任何备份里，要你另外保存。`.env` 必须有 `HL_AGENT_PRIVATE_KEY`、`HL_MASTER_ADDRESS`、`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`。`.env.example` 里这些都是注释，只作说明。`.env.dashboard` 必须有 `DASHBOARD_USER`、`DASHBOARD_PASS`。可借机换代理钱包和 Telegram Token。
4. 建目录和软链，再解压备份：`mkdir -p data/logs data/backup`，`ln -s alpha_os.db data/hyperliquid_1h.db`，`trading_log.db.gz` 到 `data/trading_log.db`，`universe.db.gz` 到 `quant/universe/universe.db`。本机 `D:/XNLH-backup/candles_1m/` 整个放回 `data/candles_1m/`，老的 1m 数据交易所已经没有了。
5. 行情库不备份，从交易所重新拉，要先回填再判门禁：
   - `XNLH_DATA_DIR=/opt/xnlh/data .venv/bin/python quant/scripts/backfill_hl_history.py --universe --hours 2400 --db /opt/xnlh/data/alpha_os.db`，约 7 分钟。已退市标的没有数据，所以退出码 2 是正常的，要看输出里的 PASS 数量，演练时是 PASS 104、FAIL 15。
   - `XNLH_DATA_DIR=/opt/xnlh/data ./bin/xnlh-ops breadth --refresh --write`。不回填直接跑只有约 200 根 K 线，门禁判不了，会报“面包度数据不足”并拒绝写库。
6. 装 `quant/services/` 下的服务；日志轮转放 `/etc/logrotate.d/xnlh`；`xnlh-needrestart-exempt.conf` 放 `/etc/needrestart/conf.d/xnlh-exempt.conf`；`xnlh.crontab` 装进 crontab。这些文件不在第 2 步的包里，从 main 取。先只启动面板和行情采集器。
7. **启动引擎前必须核对钱包。** 跑 `xnlh-ops doctor`，核对持仓，用 `xnlh-ops report` 确认权益和账本相近。**引擎读到可信的零权益，连续 3 个周期且持续 90 秒，就会重置风控基准：峰值和连亏清零，自动熔断解除，只有 10% 复盘节点保留。主 DEX 有钱而现货为零时不算可信的零，但主 DEX 也为零时照样会重置。** 所以先备份一份 `data/trading_log.db`，地址填错时不要让引擎跑起来。确认后再启动 `xnlh-real`。回撤基准从备份恢复，不要手改。
8. 收尾：本机改 `XNLH_SSH_HOST` 或 `server_link.py`、`release_lib.sh` 里的地址，手动跑一次 `pull_backups.py`，直到盘前自检的“本机备份”变绿。盘前自检在新机器上报告时钟、服务、引擎活性都要变绿才算完成。

**手动回退引擎**（需用户当次授权，先确认空仓）

`release_real.sh` 只在切换过程中自动回退。上线后才发现问题时，从 `/opt/xnlh/backup/release-<短 SHA>/` 取上一版。先核对它的 sha256 和发布记录一致：

```bash
sudo systemctl stop xnlh-real
sudo install -o root -g root -m 755 /opt/xnlh/backup/release-<短 SHA>/xnlh-real /opt/xnlh/bin/.xnlh-real.rollback
sudo mv -T /opt/xnlh/bin/.xnlh-real.rollback /opt/xnlh/bin/xnlh-real
sudo systemctl start xnlh-real
```

然后看心跳，跑 `xnlh-ops doctor`，核对 `peak_equity` 和 `kill_switch_stopped` 没有变。

---

## 3. 策略基准回测

| 脚本 | 核心职责 | 状态 |
| :--- | :--- | :--- |
| **`run_modular_backtest.py`** | **回测主入口**：四阶段算子管道（选池/门禁/信号/出场）+ 实验台账落库 + 富看板报告 + 实验列举/比较。所有常用变化都走命令行参数，**不需要另写回测脚本** | **现役主入口**；回测能力、参数、查询与比较、常见错误的完整说明见 [`quant/backtest/README.md`](../backtest/README.md) |
| `backtest_hl_baseline.py` | 单体基准脚本，正式基线 +28.58% / 76 笔的来源 | 活跃基准，单测依赖；日常已被主入口覆盖，复现基线锚点时用 |

> 查询模式（`--list` / `--compare` / `--compare-baseline`）以**只读**方式打开 `experiments.db`；
> 台账不存在时明确报错并退出（退出码 2），不会凭空建库。完整参数表见回测 README §4。

---

## 4. 存量对照组

以下脚本因回归测试套件 (`test_risk_review_regressions.py`) 或跨语言对照保留，日常运维禁止调用：

| 脚本 | 现状与痛点 | 替代 |
| :--- | :--- | :--- |
| `audit_hl_liquidity.py` | 缺乏滑点门禁 | 无，按需运行 |
| `compare_trades.py` | 实盘和回测逐笔对账，只读本地账本副本 | 现役 |
| `sync_market_data.py` | 存量数据同步 | 受回归测试保护 |

> 历史一次性及废弃脚本已归档至 `archive/scripts/`。

---

## 5. 新建 worktree 后补 gitignored 资产四步

① `ln -sfn` 链接 `data/*.db` 与 `quant/universe/universe.db`；  
② `trading_log.db` 若是残留实体文件，改成软链；  
③ `cargo build --release --bin xnlh-real --bin xnlh-ops --bin backtest-cli`；  
④ 复跑 `python quant/scripts/code_check.py --full` 必须 13/13 PASS。

