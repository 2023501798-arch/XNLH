# XNLH 运行与版本状态

> 更新：2026-11-19，agy。最上面一节是现在的状态，下面是最近的变更；决策全文见 [DECISIONS](DECISIONS.md)，工作队列见 [TASK_BOARD](TASK_BOARD.md)，长期留档见 [经验手册](EXPERIENCE_HANDBOOK.md)。

## 当前状态（2026-11-19，本地系统收尾就绪）

服务器 `8.219.7.110` 保持停服清代码仅留数据（见 [DEC-20261118-01](DECISIONS.md#decision-dec-20261118-01-shutdown-cleanup)）。本机 `main` 已收齐完整 Python 回测引擎与 Windows 原生门禁修复（`e4f9b29b`）、非实盘/非资金/非规则分支常备自合授权（`5b15adc1`）、移除无出处 `PROJECT_DIGEST.md`（`ea192a66`）、Windows 原生 `pull_backups`/`server_link`/`pm_data` 迁移（`3c0fd842`），并将散落在 `quant/docs/history/` 与 `quant/research/` 的历史台账、已结方案与结题研究统一收口至 [archive/](../../archive/README.md)（[DEC-20261119-02](DECISIONS.md#decision-dec-20261119-02-archive-consolidation)）；本地已清完构建/测试缓存并保留全部研究与离线回测数据（含 `data/baseline/` 与截至 `2026-11-03` 的 `quant/universe/universe.db`）。[本地收尾记录](DECISIONS.md#decision-dec-20261119-01-local-closeout)

## 上一次变更（2026-11-18，回测恢复、规则自合授权与总纲清理并入 main）

分支 `agy/T-RESTORE-20261118-backtest`（合并 `f743e95f` Windows 门禁修复后全量门禁 `6/6` 通过）以 `e4f9b29b` 合入 `main`；随后合入 `AGENTS.md` 常备自合授权（`5b15adc1`）并移除无可靠出处的 `PROJECT_DIGEST.md` 及相关引述（`ea192a66`）。[回测恢复记录](DECISIONS.md#decision-dec-20261118-02-restore-backtest) / [总纲移除记录](DECISIONS.md#decision-dec-20261118-03-drop-project-digest)

## 上一次变更（2026-11-18 01:15 UTC，停服与本地收尾清理）

服务器 `8.219.7.110` 已停用并移除 `xnlh-onchain-recorder`、`xnlh-market-collector`、`xnlh-dashboard`，清空 crontab（备份在 `/opt/xnlh/backup/crontab-final-20261118.txt`），删除非数据代码与运行环境，只留 `/opt/xnlh/data`（5.9G）、`/opt/xnlh/backup`（369M）及 `.env` / `.env.dashboard`。本机清理构建缓存、失效 worktree 与测试空壳（释放 `4.68 GB`），保留全部数据并形成 [经验手册](EXPERIENCE_HANDBOOK.md)。[完整记录](DECISIONS.md#decision-dec-20261118-01-shutdown-cleanup)

## 上一次变更（2026-11-08 10:17，新面板上线）

main b331d915：只留预测市场和链上。服务器跑新面板（账户、录制器、结果市场、数据与备份、服务）、链上录制器、xyz 采集器；交易引擎停着，旧引擎和旧 Python 文件待移除。[完整记录](DECISIONS.md#decision-dec-20261108-04-panel-onchain)

## 上一次变更（2026-11-08 09:2x，整理阶段 0、6、1）

引擎仍停，录制器在录。整理已做完阶段 0、6、1：主干打标签、证据材料移出、突破定时任务停掉，只保留全宇宙小时线刷新。[完整记录](DECISIONS.md#decision-dec-20261108-03-restructure)

## 上一次变更（2026-11-08 08:04，链上录制器上线）

xnlh-real 仍停。新增 `xnlh-onchain-recorder` 只读录制结果市场和最活跃永续，数据保留 3 天，本机每天拉回。[完整记录](DECISIONS.md#decision-dec-20261108-02-onchain-recorder)

## 上一次变更（2026-11-08 04:2x，引擎已停）

突破策略验证失败，xnlh-real 已停并禁用，空仓。4 条推送定时任务暂停，其余照常。[完整记录](DECISIONS.md#decision-dec-20261108-01-breakout-stop)

## 上一次发布（2026-11-07 15:54，手账版面板）

来源b0b3b047已合main。替换面板 4 个文件并新增 2 个字体，面板已重启；real 43ad33c6、ops cfedd3d6 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-09-panel-notebook)

## 上一次发布（2026-11-07 13:2x，1m 完成判定）

来源d999f643已合main。sync_candles_1m.py 25e6d904；real 43ad33c6、ops cfedd3d6 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-08-review-followup)

## 上一次发布（2026-11-07 11:56，每日 1m K 线）

来源c5bda515已合main。新增脚本 sync_candles_1m.py 5bf57b80 和一行 crontab；real 43ad33c6、ops cfedd3d6 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-07-candles-1m)

## 上一次发布（2026-11-07 08:30，零权益风控和外部平仓）

来源217c727e已合main。real运行/磁盘SHA 43ad33c63e94a482193b951f0026ed4efd975ceb64d73cc5bff15b6a8a0e93df，08:30:13 UTC启动PID3204058。ops cfedd3d6。成交39笔、连亏4、权益752.686439、空仓。[完整记录](DECISIONS.md#decision-dec-20261107-06-zero-equity)

## 上一次发布（2026-11-07 07:07，定时备份和 ops）

来源9eb8f089已合main。ops 23893d17；real cabb5c1b 未变未重启。[完整记录](DECISIONS.md#decision-dec-20261107-05-backup-schedule)

## 上一次发布（2026-11-07 06:18，统一 Telegram，门禁 13 道）

来源fd73a30b已合main。real运行/磁盘SHA cabb5c1b8f1698dad4ef758cebd00878f7ad5f470e322470f02743d2fb919b78，06:18:01 UTC启动PID3189685。ops e06b3792；alert 25ad9dd3、check_breadth 655531fd、manifest b839f668。成交39笔、连亏4、权益752.686439、空仓。[完整记录](DECISIONS.md#decision-dec-20261107-04-one-telegram)

## 上一次发布（2026-11-07 03:16，删除 Go，引擎改告警文案）

来源69760ef1已合main。real运行/磁盘SHA bc4709d09fd08d748056ffb190cf1ddfbf0d2b4752ff84836f2eac3363fba9ce，03:16:33 UTC启动PID3179611。ops fd8ac7b1未变。成交39笔、连亏4、权益752.686439、空仓。[完整记录](DECISIONS.md#decision-dec-20261107-03-remove-go)

## 上一次发布（2026-11-07 02:38，精简和新 xnlh-ops）

来源2199c7d8已合main。real 2f9d0508 未变未重启；ops fd8ac7b1；run_daily 601cec49、trading/__init__ 74d5d21a、contracts/manifest dd5c0411。[完整记录](DECISIONS.md#decision-dec-20261107-02-subtraction)

## 上一次发布（2026-11-06 22:25，周二流程与备份）

来源c400db74已合main。只替换 run_daily/db/registry/hl client/面板 app 五个文件，real（2f9d0508）与 ops（08aa8df1）未变，面板 22:25:25 重启。本机备份在 D:\XNLH-backup，未排定时。[完整记录](DECISIONS.md#decision-dec-20261107-01-rotation-recovery)

## 上一次发布（2026-11-06 15:19，后端修复总分支）

来源8441365e已合main并部署。real运行/磁盘SHA 2f9d050822c1019469e75801e457da2908b22f8f2088ae504bdc68cd40f5398c，15:19:25 UTC启动PID3156574。xnlh-ops 08aa8df1…，面板app 9a3a4523…、JS 43e9ddba…、CSS 528c90be…、alert.py 69db95e8…，dashboard 15:26:38重启。后检15:28:55：成交39、连亏4、权益752.686439、peak 805.651642、kill 0、空仓、未结案0，doctor 0问题。[完整记录](DECISIONS.md#decision-dec-20261106-03-backend-all)

---

更早的版本与生产锚点见 [archive/ledgers/STATUS-2026-11-06-and-earlier.md](../../archive/ledgers/STATUS-2026-11-06-and-earlier.md)。
