# Production Status

## 当前快照：2026-10-25（codex工程收尾）

服务/文件/日志只读取证时间09:02:03 UTC，账本证据另截至05:15:06 UTC；两类时点分开。real运行/磁盘SHA `ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e`、PID2855416、active/NRestarts0；来源4ec4fa3。dashboard为Python Flask（PID2637525），collector PID1755712，均运行。ops仍d8df08e5。

09:01:53心跳$785.76/0仓；09:00:02行情360bars同步、Gate CLOSED（day10-25/b_now0.1143/drop-11.4pp）。后台本金候选是空观察且不可消费，成本无唯一生命周期保持未分配，NAV未启用。不能用日志证明完整资金覆盖或全部业务正确。

既定工程修复按范围收尾，最新发布记录已合main99e7e0b；转入现有面板适配准备。本地常用Go工具未包含已合Doctor修复，后续需重建安装；不是生产交易引擎漏发。详见[当前看板](TASK_BOARD.md)与[收尾及面板地图](../../archive/docs/ENGINEERING_CLOSEOUT_CODEX_20261025.md)。

**以下均为有日期的历史记录，不作为当前生产锚点。**


 
+## 2026-10-09 架构瘦身、去杂归档与治理现状 (T-CLEAN-01 / T-CLEAN-02 / T-OPS-28)
+- **全仓环境瘦身与去杂闭环**:
+  1. **T-CLEAN-01 归档入口收拢与总索引立项**: 物理清除 356MB 外部分散旧备份（`backup/` 4 个 sqlite 快照、`data/archive/` 旧币安库等），确立 `archive/` 为全仓唯一法定归档入口；重构 `archive/README.md`，编制架构契约、重大决策、量化实证与退役代码四维总索引。
+  2. **T-CLEAN-02 根除幽灵空目录自动复活病根**: 拔除 `quant/config/settings.py` 顶层 `mkdir` 副作用调用，物理清除 `logs/`、`reports/`、`data/backup/` 幽灵空目录；物理清退 `quant/data/` 内部未跟踪的 8700 多个旧切片文件与 484MB 聚合库（释放近 2GB 本地空间）。
+  3. **T-OPS-28 历史退役交易模块无损归档**: 将早期 Python 实盘时代的 12 个历史执行层模块（`exchange.py`, `order_manager.py`, `portfolio.py` 等）通过 `git mv` 完整保留历史迁入 `archive/legacy/trading/`；通过 `quant/trading/__init__.py` 透明兼容挂载供历史单测寻址，解除假实盘认知冲突。
+- **当前系统健康度与门禁基线**:
+  - 日常快速门禁 `python quant/scripts/code_check.py` **9/13 PASS**（TESTS 59/59 通过，PARAM_AUDIT 52/52 吻合，DOCS_AUDIT 100% 同源）；
+  - 工作树纯净零污染，零幽灵空目录。
+- **线上实盘状态 (`xnlh-aliyun`) 锚点**:
+  - 二进制 SHA256: `bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90` (commit `bbedbc3`);
+  - 运行状态: `xnlh-real.service` active / MainPID 2237520 / 0 持仓 / Breadth Gate ON / `peak_equity=805.651642`。
+- **下一个硬时点**: **2026-10-13 12:15 UTC** (周二选股换池 cron `15 12 * * 2`)。
 
 ## 费率口径基准
 - **HL xyz**: 代币股票单边 0.864 bps（交易所 userFills 账单 61 笔实测）；
 - **HL 加密永续**: 约 4.32 bps（推导，未实测）；
 - **MSTR 等加密相关标的**: 未核实；
 - **币安旧基线**: 以 `quant/backtest/presets.py` 为准。

## 2026-10-02 部署（T-FIX-23 跨语言缺陷治理、资金费补齐与生产稳态验收）
- **deployed**: 2026-10-01 19:52 UTC `deploy_rust_binary.py` + 19:53 UTC `deploy.py --no-restart-real` —— 部署前守卫：工作树干净 ✓ / **在途持仓 0** ✓。
  - `xnlh-real` SHA256: `cbd76bd8543709d6a263c934ca4b43866eaa61989b0f0213c87e9e168889b7fc` (备份留底为 `/opt/xnlh/bin/xnlh-real.bak-7bad98f3`);
  - `xnlh-ops` SHA256: `bced62a243010cf44ec112398caced6ad43e4240cb21884507b55fe9c4d5f53c`;
  - 生产服务验收: `xnlh-real` active (PID 2040156, 常驻 8.9MB), `xnlh-dashboard` active;
  - 对应发布 commit: `3cd5ab6` (以及后续看板同步 `f1c9e1e`)。
- **最新生产资金与风控现状**:
  - 账户净值: `$785.76`，保证金占用 `$0.00`，持仓数 `0`，历史交易 `20` 笔;
  - 风控基准: `peak_equity=805.651642` 完好未被抖动重置;
  - 大盘门禁: Breadth Gate **ON** (`b_now: 0.5286, drop: -11.4pp`)，闭门拦截新开仓;
  - 资产池: `ARM, KIOXIA, NBIS, SKHYNIX, SNDK` (5 标的等权 0.20，热装载完毕)。
- **核心修复落地 (T-FIX-23 / CON-002 / GO_OPS_CONTRACT)**:
  1. 撮合与风控: `gate.rs` 缺 key fail-closed 对称；`breaker.rs` 连亏与日损落库错误补偿机制（标记 `pending_persist` 防止重启失忆）；整点 K 线同步失败 15s 退避重试；出场记账与对账记录预估资金费（`funding_paid`）。
  2. 选股与回测: `run_daily.py` flock 互斥防踩踏；`sync_pool` 空池拦截保护；`portfolio_engine.py` 支持 1h 股票资金费结算；最大回撤边界对齐 `>=`。
  3. 运维端安全: `control.go` trip 命令走 Base64 管道杜绝 Shell 注入；untrip 剥离越权清零连亏；deploy 增加 pre-mv SHA 强校验；diff 快照改为 `.backup` 原子备份；常驻池查询修正为 `trading_log.db` 的 `pool_symbols`；补全 Go 单元测试套件。
- **全系统体检门禁**:
  - `cargo test --workspace` 160+ passed;
  - `go test ./...` 7/7 package passed;
  - `pytest quant/tests/` 256 passed / 3 skipped;
  - `python quant/scripts/compare_rust_py.py` 0 discrepancies;
  - `python quant/scripts/code_check.py` 13/13 PASS;
  - 云端 `python quant/scripts/healthcheck.py` 14/14 PASS (关键代码文件 MD5 100% 同步).
- **as_of_utc**: 2026-10-01T20:25:00Z

## 2026-09-29 当前生产快照（as_of 2026-09-29T19:59:55Z）
- **分批部署**: T-FIX-13 于 19:53:55 UTC 部署，commit `58b16d2`，当批 `xnlh-real` SHA256 `db013f03541847f2f45401e4fd0d99820baff7e1f06dcf0ffbec823332cb93ac`；T-FIX-16 于 19:57:55 UTC 部署，commit `59f8d67`，最终 `xnlh-real` SHA256 `67b9b3db3093aed32850d7bdff651b919e1a1eb5486914cc640f9fac47a8b3a9`。两批均使用 `deploy_rust_binary.py`，分别留有旧二进制备份；两次部署前均确认空仓，生产服务验收为 `active`。
- **最新只读验收**: 19:59:55 UTC 远端 SHA256 与本地 release 产物一致；服务自 19:57:55 UTC 运行；整点 FeedSync 已更新池内 ARM/KIOXIA/NBIS/SKHYNIX/SNDK，Breadth Gate ON 并拦截新开仓；权益 `$785.76`、持仓 0。此次只替换 Rust 二进制，没有写入风控影子状态或重置 peak/kill-switch 历史。
- **资产池**: `ARM, KIOXIA, NBIS, SKHYNIX, SNDK`（等权 0.2；universe.db PRODUCTION 与 `trading_log.pool_symbols` 一致，引擎已热装载）。
- **选股执行者**: 仍为 **Python `run_daily`**（cron `15 12 * * 2`）；Rust `xnlh-ops rotate` 未上 cron —— 今日 dry-run 决策层对账通过，接管前三件套已补齐，但 **T-OPS-07（逐标的七态状态机移植）为 cron 切换硬前置**。
- **生产资金/风控现状**: 0 持仓；最后一笔成交 2026-09-28 06:00 UTC；breadth gate **ON**（B_now≈48.6%、7 日回撤 -20pp，开仓窗关）；风控参数与合约一致（单标 20% / 回撤 10% / 日亏 5% / 连亏 6 / 冷却 12h）。
- **今日事故与修复**:
  ① **volume-gate 双侧失效**（DEC-20260929-01/T-FIX-12）：NCLD(vol pct 13.1)/SOFTBANK(36.4) 曾进池 —— Python 键名不匹配 + 别名盲区、Rust rotate 传 `None` 全灭；双侧修复后按门槛正确淘汰；
  ② **日股会话误判**（DEC-20260929-02/T-42）：KIOXIA/SOFTBANK 落 `Default=Us` → is_eod 反置 + 东证假日不拦；Rust 补 `JP_STOCK_CODES` + `JP_HOLIDAYS_2026` + `SessionType::Jp` 路由。信号层初版仍靠指纹，后由 T-FIX-13 显式映射修复并分批部署；JP/KR 窗相同，收益口径零变化。
- **Rust 接管前三件套（本地已完成，未提交未部署 / DEC-20260929-03）**: 未收敛 Telegram 告警、breadth 门禁 `universe.db kv` 镜像（fail-closed）+ 周二周报推送、选股日报 `xnlh-ops universe-report [--push]`（落 `daily_reports`）；有进有出场景双轨对账：轮换层（标的/L_score/state_log 文本/最终池）**100% 同源**。
- **本地门禁基线**: `cargo test --workspace` 153 passed / 0 failed；`cargo clippy --workspace --all-targets -- -D warnings` 0 error；`cargo fmt --all -- --check` 0 diff；`pytest` 249 passed / 3 skipped；`compare_rolling_rust_py.py` 两步通过；`code_check.py --skip-blind` **13/13 PASS**。验证发生于本轮最终源码部署前。
- **未决项**: ① `T-OPS-07` 逐标的七态状态机移植（Rust 接管切换前置）② EU 会话假日表（宇宙内无欧股标的）。
  - 已收口 (2026-09-29 深夜): `T-FIX-14` state_log "断更" 为 **phantom** —— 12:15 cron 日志尾部被误认为 14:29 手动运行输出；当日三次运行 (12:15 旧代码 8 条 / ~13:35 修复后 4 条 / 14:29 收敛 0 条) 与 state_log 342 条全对账一致，账本完整可信。
  - 已收口并部署 (2026-09-30 / T-FIX-13 / DEC-20260929-04): 日股信号窗改显式映射；commit `58b16d2`，当批 SHA256 `db013f03541847f2…`，后由最终生产版本承载。
  - 已收口并部署 (2026-09-30 / T-FIX-16 / DEC-20260930-05): 权益可信度双闸门与 3 周期确认窗口；commit `59f8d67`，最终生产 SHA256 `67b9b3db3093aed3…`。历史 peak `$785.76` 未人工还原；部署未改写 kill-switch 或其他风控状态。
- as_of_utc: 2026-09-29T19:59:55Z

## 2026-09-25 部署（T-FIX-05..11 资金链路防护、回滚留底加固与门禁全绿）
- **deployed**: 13:37 UTC `deploy_rust_binary.py` + 13:39 UTC `deploy.py` —— 部署前守卫：工作树干净 ✓ / **在途持仓 0** ✓。
  `xnlh-real` sha256 `6ea8eeaafe64d7bf481bb885c1cdc5010d84d9085889bc3c9829b7a470d1480f`（远端与本地**强一致**）；
  `xnlh-ops` sha256 `d22226b606a5bd796e3c134094c961babbd03bd3b8f3caa5b3dc690c5306f75b`；
  service `active`（PID 1839858，NRestarts=0，常驻 8.8MB）；boot 周期 13:39:43 UTC，池 5 标的，方向范围双向。
- **资金链路防护三道锁落地 (T-FIX-05..07)**:
  ① **持仓视图降级守卫 (T-FIX-05)**: `evaluate_exits_and_risk` 与 `reconcile_external_closes` 强制校验 `self.broker.positions_degraded()`。若任意 DEX 接口失联或降级，立即跳过外部平仓判定，严禁误删本地持仓键，严禁向交易所发出撤销止损指令；持仓缓存采用增量合并而非全量覆盖，并拦截虚假 `__FLAT__` 快照写入。
  ② **稳定业务键与超时保留锁 (T-FIX-06)**: 入场下单改按当前 K 线闭合时间戳派生 `TRD_{sym}_{bar_time}`，并在同一根 K 线周期内重试时保持相同 `cloid`；`evaluate_entries` 加入 `has_pending_fill` 门禁；网络不可达或超时异常时保留 pending 锁禁止重发，带 >120s 自动过期自愈机制。
  ③ **外部平仓原子幂等 (T-FIX-07)**: `trades` 表建立 `idx_trades_trade_id` 唯一索引；外部平仓改用确定性 ID `EXT_{sym}_{entry_time}`；实现 `insert_or_ignore`；平仓记录、事件、断路器增量（仅插入成功时）与持仓键清理收敛至单 SQLite 事务原子提交。
- **生产发布留底与一键秒级回滚实装 (T-FIX-09，回滚点缺口彻底闭环)**:
  ① 覆盖部署前自动将现役远端二进制以 SHA256 留底备份为 `/opt/xnlh/bin/xnlh-real.bak-<sha>` 及 `xnlh-ops.bak-<sha>`（自动保留最近 5 代，已生成 `xnlh-real.bak-ecbbe5c9`，证实此前生产现役实为 `ecbbe5c9` / `xnlh-ops` 为 `aaeaa45a`；此前文档误记的 `09b309f4` 属未落地的本地中间构建，已在此勘误）；
  ② 彻底废除切回废弃 Python 引擎的危险逻辑，实现 `--rollback [sha]` 纯 Rust 二进制秒级原子回退（经 `--dry-run` 实测通过）。
- **网络与运维逻辑加固 (T-FIX-10..11)**:
  ① **429 错误上下文保真**: `hl-client::post_with_retry` 消除 429 退避耗尽后 `last_err` 退化为 `Unknown HTTP error` 的缺陷，退避阶梯拓宽至 200/600/1500ms 并保真状态码与响应样本；
  ② **选股防误写生产池硬护栏**: `xnlh-ops rotate` 改写 `pool_symbols` 增加 `--allow-deprecated-algo` 强制参数，防误冲洗生产池；
  ③ **外部平仓估值标记透明化**: `reconcile_external_closes` 显式标准化 `(estimated: trigger_px)` 与 `(estimated: entry_px_fallback)`。
- **部署后验收**: `./quant-go/bin/xnlh-ctl doctor` 显示 HEALTHY 全绿（8 项体检全部 PASS）；`status` 正常；`xnlh-real` 8.8MB 常驻内存，0 崩溃重启；大盘门禁正常放行（state=OFF）。
- **选股全链路 Rust 100% 同源核验闭环 (DEC-20260925-02)**:
  ① **双端 100% 吻合**: 实地核验 Python `compute_asset_scores` 与 Rust `xnlh-ops rotate`，Top 5 标的（`XYZ-SNDK`, `XYZ-SMSN`, `XYZ-NBIS`, `XYZ-KORU`, `XYZ-ORCL`）、L_score 排名、七态状态机换防动作（ARM 降级、ORCL 晋升）与收敛性判定完全逐字一致；
  ② **接管生产换池就绪**: 废止 DEC-20260919-03 不等价判定，Rust `xnlh-ops rotate --full` 具备替代 Python `run_daily.py` 完整能力，计划于下周二（2026-09-29 12:15 UTC）正式接管资产池轮换。
- **本地门禁**: `cargo test --workspace` 101 项全部通过；`code_check.py --skip-blind` 13/13 PASS；双引擎 `compare_rust_py.py` 0 discrepancies。
- **Go 极速监控面板端点契约补齐与前端双副本 SHA256 门禁实装 (T-OPS-08 / DEC-20260925-06)**:
  ① **补齐 4 大缺失 API**: 实现 `/api/price_history`（48H close 趋势）、`/api/market_radar`（24H 激增与四态判定）、`/api/data_center`（底层多库体积与行数）与 `/api/factors`（因子信号状态）；
  ② **修复高频轮询抹空前端缺陷**: 重构 `HandlePositionMonitor` 输出 `details` 字典与 `prices` 映射，消除持仓空白；重构 `HandleFastPoll` 聚合全量监控数据，根治 2s 轮询将页面清空的重大缺陷；
  ③ **双副本防漂移自动化门禁**: 同步前端徽章至 100% 逐字一致，并在 `code_check.py` 第 12 道门禁实装前端 HTML/CSS/JS 三文件 SHA256 强校验；
  ④ **全链路测试验收**: `server_test.go` 覆盖 19 个端点契约与深度断言，`quant-go` 7/7 package 全通，`code_check.py --skip-blind` 13/13 PASS。
- as_of_utc: 2026-09-25T16:45:00Z

## 2026-09-23 部署（T-FIX-03 保本锁上链）+ 观察期里程碑
- **deployed**: 06:18 UTC `deploy_rust_binary.py` —— 部署前守卫：`quant-rs` 树干净 ✓ / **在途持仓 0** ✓。
  `xnlh-real` sha256 `cd7d4c0c…`（远端与本地**强一致**）；`xnlh-ops` 同批同步；service `active`、
  **NRestarts=0**、常驻 18.9MB；boot 周期 06:19:09 UTC、池 5 标的、方向范围双向。
- **C-09 参数哈希（实测更正）**: 启动行 `bd92ed9d…` 与部署前**一致**、无 FATAL ——
  `BE_THRESHOLD/BE_BUFFER` 在本次改动前**已在参数指纹清单**（引擎侧保本逻辑早已引用），故哈希不变；
  此前"哈希将变更"的预判已实测更正。
- **部署后验收**: `doctor` **0 问题**；`reconcile` → **链上持仓与本地 100% 对齐 / 链上 0 挂单（全 DEX 已扫）**；
  equity 799.09、`__FLAT__` 快照正常。新功能日志 `Upgrading exchange SL to breakeven` = 0（尚无持仓 peak 达标，属预期）。
- **待观察点（T-FIX-03 ②）**: 首个 peak ≥ 1.5% 的持仓应出现交易所 SL 换挂（trigger → entry±0.2%）——
  判据 = 日志该行 + `reconcile` 无孤儿单。
- **⚠️ 回滚点缺口**: 部署脚本只备份 service 文件、**不自动留底二进制**（`/opt/xnlh/bin/` 只有 09-21 两代 .bak）；
  本次如需回滚 = 从 `08569a3^` 重建后重部署（建议连脚本 `.bak-<sha>` 一步一并立项）。
- **观察期里程碑（同日）**: **做空恢复后首个完整空头循环闭合** —— KORU SHORT 22.5913(@02:00 UTC) →
  `timeout`(@05:00 UTC) 22.6043，净 **−0.238 USDC**（含费），trades 表/链上双落账一致。
- as_of_utc: 2026-09-23T06:20:00Z

## 2026-09-21 部署与首笔实盘验收（T-75 观察期开启）
- **deployed**: 03:00 UTC 批次 —— Python 侧 82 文件增量同步（引擎零重启）+ Rust 二进制两次热替换
  （首轮 `8905aa1a…`；修复 SL 判据后终轮 `2e8eafd6…`，含 `3af6428`）。期间两笔持仓由链上 SL 兜底，
  重启 boot 周期对存量持仓显示 HOLDING、零重复开仓。
- **首笔实盘验收 ✅（观察期验收点）**: 02:00 UTC SAMSUNG 多单（1.618 @ 195.466，滑点 ~1.6bps）→
  `event_log` 两口证据 `position_opened` + `sl_armed`（trigger 193.6872 = 信号 bar 开盘 ×0.997）→
  **链上实测挂单** `trigger=Price below 193.69 / limit 189.81(=×0.98 滑点缓冲)`；03:00 UTC 第二笔
  KORU 多单（15.2 @ 20.804，SL 20.4933）。shadow_state / 链上 / position_snapshots 三方逐项一致。
- **同批修复（部署中核验发现）**: ① **SL 判据恒假**（`tpsl=="sl"` —— HL 响应无该字段）导致残留 SL 清理
  整条失效 + doctor 误报裸奔 + reconcile 误报未归因 → 改 cloid 精确归属 + "先挂后撤"清理；
  ② reconcile 本地持仓改"最新一批"（修平仓残留幽灵仓误报）；③ `cancel-all` 补 dotenv 自加载。
  **部署后实证**: reconcile 两笔 SL `[OK] cloid 一致`、doctor **0 问题**。
- **首个完整循环闭合 ✅（06:00 UTC）**: SAMSUNG `timeout` 出场（持满 3h，197.6，**+3.40 USDC**）+
  KORU `eod` 出场（20.73，**−1.18 USDC**，合计 +2.22）；`trades`/`event_log` 双落账（exit_type/净盈亏/
  手续费齐全），出场链路逐段留痕（触发 → 市价成交 → 撤旧 SL → FLAT 快照 → 告警）；终态链上
  **0 持仓 / 0 挂单（全 DEX）**、doctor **0 问题**；权益 790.77 → 793.03。实测发现**平仓同周期
  补挂孤儿 SL 的残余窗口**（reduce-only 空仓无风险；2 轮对账内自动撤除）→ 登记 `T-FIX-02`（`T-FIX-01` 同待修）。
- **deployed（第三批，06:57 UTC）**: `dfbeecb`（电报人话化 + HTML 降级重发 + preflight 全绿压缩）+
  `ca6feb1`（C-09 参数哈希 fail-closed 启动断言 + 契约审计器接入 `code_check` 第 11 道门禁）——
  `xnlh-real` sha256 `1cd61c93…` / `xnlh-ops` `881d27d6…`；旧版 `2e8eafd6…` 留底
  `/opt/xnlh/bin/xnlh-real.bak-2e8eafd6`（ops 同留底）。**部署后验收**: 启动日志 C-09 哈希行
  `bd92ed9d…` 与期望一致、无 FATAL；doctor 0 问题；reconcile 链上一致；新 ops `preflight` **8/8 全绿**
  （压缩单行格式首次生效）、`signals` 正常。
- **本地门禁（部署时点复跑）**: `code_check` **11/11 PASS** —— `RUST_CONTRACT`（第 11 道新门禁，实盘域
  ERROR 0 / WARN 12 非阻断）、BLIND +16.75%、PARAM_AUDIT 50/50、RUST/OPS parity 100%、TESTS 242 passed。
- **deployed（第四批，08:37 UTC）**: `T-FIX-01/02`（`aa44e71`）—— 外部平仓方向回退快照符号
  （`external_close_direction`）+ 平仓后剔除陈旧持仓表（`drop_just_closed`，一处修三处：孤儿 SL /
  幽灵快照 / 计数滞后）。`xnlh-real` sha256 `3b0906db…`；上一代 `1cd61c93…` 留底
  `/opt/xnlh/bin/xnlh-real.bak-1cd61c93`。**部署后验收**: 服务 active、NRestarts=0；C-09 哈希行一致
  无 FATAL；doctor 0 问题。**复验点**: 下一笔平仓日志不得再出现 "armed → Orphan candidate" 配对。
- as_of_utc: 2026-09-21T08:40:00Z

## 2026-09-20 部署口径（Rust 二进制重建 + Python 增量同步 + 两项行为级变更）
- **deployed**: 12:41 UTC Python 侧增量同步（`deploy.py --no-restart-real`，实盘引擎未重启）；14:34 UTC
  Rust 二进制重建部署（sha256 `534660c1…`，含 R1~R5 审计残留 + T-75 止损口径对齐 + 做空开关）。
- **行为级变更（实盘首次以该口径运行，自 2026-09-21 起观察）**:
  ① 交易所 SL 由固定 3% 收紧为 `min(3%, 信号结构止损≈0.3%)`（对齐 Python engine.py:1263 与回测口径，见 DEC-20260920-05）；
  ② 恢复做空（空头占全库信号 50.2%）。**观察清单与秒级回滚（ALLOW_SHORT=0）见 RUN-003**。
- **门禁**: 官方体检 14/14 PASS；`code_check` 10/10 PASS；Rust 89 项 / Python 247 项测试全绿；双引擎对账 100%。
- **部署纪律**: `deploy_rust_binary.py` 已加护栏 —— 工作树有未提交改动时拒绝部署（`--allow-dirty` 可显式放行），
  且部署前强制 `cargo build --release`（消除旧产物直接上传）。
- as_of_utc: 2026-09-20T15:10:00Z

## 本轮状态口径（2026-09-19 P0 asset ID 修复落地、下单链路全通）
- **deployed_status**: 2026-09-18 全面完成纯 Rust 生产架构收敛（`PLAN-RUST-CONV-001`）。云端实盘引擎为编译二进制 `/opt/xnlh/bin/xnlh-real`（常驻内存仅 10.4MB，微秒级双轨事件驱动出场风控），运维任务全面由 `/opt/xnlh/bin/xnlh-ops` 接管（breadth/heartbeat/reconcile/rotate）；云端体检 **14/14 PASS**，关键文件 MD5 100% 强一致；旧 Python 生产实盘入口与历史阶段文档全面收口至 `archive/` 归档。**2026-09-18 17:29 UTC 部署 P0 修复二进制**：`apply_builder_dex_asset_ids` 按官方公式（`100000 + dex_index×10000 + i`）在 ExchangeClient 初始化后覆盖注入正确 L1 Asset ID，消除 `Asset 250 is out of range` 拒单，当日 SNDK / NBIS 实盘成功开仓。
- **closed_tasks**: T-39~T-53、R02、R06、T-54、T-56~T-66、T-68~T-71、**T-72（生产执行端全量 Rust 单二进制接管）**、**T-74（实盘分频双轨极速风控与 HIP-2 创新区多 DEX 穿透）**、**T-75（tokio-tungstenite 原生双流直连与面板防缓存版本击穿）**、**PLAN-RUST-CONV-001（Rust 运维与选股工具链全面收敛及归档治理）**、**P0-asset-id（HIP-3 builder DEX L1 资产 ID 错配修复，下单链路全通）**。
- **active_production_commit**: `d2d0474`（持续与 GitHub main 同步，工作树干净）。
- **production_freeze**: 生产撮合与运维全面由 Rust 二进制托管，禁止启动 Python 生产进程。
- **pending_tasks** (4 条): **P2** — T-55（执行层极端异常分支治理 E01~E04，定档周末）、T-18（ER24 特征离线回填）、T-19（选股评估插件化解耦）；**P3** — T-42（非 KR/US 时区会话扩展）、T-45（真实名义敞口表）、T-46（`event_log` 归档）、T-64（部署重启触发 HL 429 假警）。

## 门禁实况（2026-09-16 07:24 UTC 实测，T-71 日频化落地）
- **数据源**: `_find_db()` 经 `config.paths.DB_ALPHA_OS` 解析至 `/opt/xnlh/data/alpha_os.db`（104 标的 / 78MB / 最新 bar 07:00 UTC）。
- **judge() 实时**: 104 标的并发增量拉新（新增 1890 根 bar，0 失败）；`day=2026-09-16`｜`B=30%`｜`7日内高点 51%`｜`回撤 -21pp`｜`state=ON`｜`当日新触发: False`｜`活跃周期最低 B=26%`。
- **引擎镜像**: 已写入 `/opt/xnlh/data/trading_log.db` 的 `shadow_state`。
- **调度治理**: 由原周频改为**每日美股盘前 12:15 UTC 自动日频拉新并判定写入**（crontab 已部署），解决断崖行情滞后与平日覆盖率不足问题。（2026-09-22 错峰至 **07:15 UTC** — 韩股收盘后一小时，解除与周二 run_daily 的同分钟双刷，见 `SYSTEM_MANUAL §4.4-2`。）
- **市场背景**: 自 2026-09-10 触发以来持续处于冷态保护，回撤 -21pp，**门禁 ON 正确拦截新开仓**。

## Baseline（生产运行基线）
- previously_recorded_code_commit: 107fbe4 (历史生产记录；实际线上 commit 待查询)
- production_freeze: 历史冻结声明待重新核验；本地已有未发布整改，不宣称生产无 P1
- market_collector: xnlh-market-collector 云端活跃运行 (20 只活跃标的 **5s** L2 深度, 14 天 TTL, 本地 sync_market_data.py 分钟级 SQLite 聚合)
- factor: dual_mode_1h
- exit_preset: BREAKOUT_V20 (Plan C: be_threshold=0.015, be_buffer=0.002, trailing_sl=0.015, fixed_sl=0.03, take_profit=0.08, max_hold=3)
- leverage: 2.0x (CROSS)
- max_positions: 5 (dynamic pool full concurrency, weight=0.20)
- pool_single_source: 标的池为运行账本数据，以 `trading_log.db: pool_symbols` 与 `python quant/scripts/healthcheck.py --quick` 实时查询为准；本节仅记录带时间戳的实测快照。
- current_pool_snapshot_20260915: **KORU, NBIS, ORCL, SAMSUNG, SNDK (5 标的满员, w_sum=1.0000, active=True)** — 各 20% 等权。
- pool_anomaly_20260915_resolved: 09-15 05:16 UTC 强制轮换后生产池曾由 5 缺员为 4（`XYZ-ARM` 被降 SHADOW、`XYZ-MRVL` 转 `DECAY`）。**根因 = 目标池按"Top5 直取"计算，与状态机隔离规则（QUARANTINE/DECAY 绝不晋升）不自洽 → 目标池 ≠ 可达 PRODUCTION 集合 → 收敛检查恒假 → 不盖章 + 池子缺员**。已于 2026-09-15 10:08 UTC 经 `run_daily --force-rotate` 用新逻辑修复：剔除 `DECAY` 的 MRVL 后由 `ORCL`（L_score 84.9，原被 Top5 截断丢弃）补位 → 池恢复满员，**`last_rotation_date` 成功盖章为 2026-09-15（此前卡在 09-08）— T-59 在生产环境首次实证**。

## 回测口径基线（2026-09-15 双引擎同源验证后实测）
- **口径**: v2 三层打分选股 · 14 天滚动换股 · Top5 等权(各 20%) · **纯 Mode B**(插针已退役) · **三段式保本**(be_threshold=0.015 / be_buffer=0.002) · HL 真实费率 · 全周期无前视。
- **数据源**: `alpha_os.db`（本轮实测最新 bar 2026-09-15 02:00 UTC；云端已至 13:00，末段差异不影响结论）。
- **门禁开 (`breadth_gate=True`)**: **+23.05%**（$500 → $615.26）｜年化 +98.01%｜MDD **−8.38%**｜夏普 **4.881**｜卡玛 11.69｜交易 **102** 笔｜7 周期(4 正 3 负)｜周均 +3.08%｜最差周 **−2.69%**｜使用标的 14。
- **门禁关 (`breadth_gate=False`)**: **+17.63%**（$500 → $588.13）｜年化 +70.68%｜MDD −8.73%｜夏普 2.911｜卡玛 8.10｜交易 125 笔｜7 周期(5 正 2 负)｜周均 +2.45%｜最差周 −4.42%｜使用标的 17。
- **门禁边际价值**: 收益 **+5.42pp**、夏普 **+68%**、卡玛 **+44%**、最差周改善 **1.73pp**；代价是**少做 23 笔交易**（125→102）—— 即"砍掉大亏与无效小赚"，而非事后止损。
- **这版数字为何可信**: ① T-65 补齐 Rust 孪生**三段式保本止损**（此前 Rust 侧该逻辑完全缺失）；② T-63 修复双引擎**四层数据错配**（快照未注入 / 两侧 K 线库不同 / `XYZ-` 符号缺归一 / Rust 满池口径）；③ 对账工具参数漂移收口（`bar_hours` 默认 6 → 权威 1.0、`slippage` 0.0001 → 0.0003、`funding` 0 → 0.0001）。**验证**: 双引擎 **+17.63% vs +17.63%** 逐项一致、5 标的逐 bar **信号 / 止损价 / 权益三序列零偏差**。
- **必须打折的项（勿据此宣称策略水平）**: 样本仅 **7 个周期（≈3.5 个月）**；夏普 4.88 属历史拟合，实盘预期显著回落；每期仅 5 标的，集中度高；**实盘对照样本仅 5 笔**（09-14 插针时代单），不足以对照定论。
- **复现**: `python3 quant/scripts/backtest_perf_snapshot.py`（本节数字即由它生成，双版本一次跑出）；**双引擎互证**用 `python3 quant/scripts/compare_rolling_rust_py.py`；单标的基线用 `quant/scripts/backtest_hl_baseline.py`。

## 2026-09-15 部署记录（Mode A 退役连锁收口）
- **deploy**: 2026-09-15 经 `deploy.py` 完成增量部署（20 文件，含 4 处 Rust 侧改动），发布文件 MD5 100% 一致，`xnlh-real` / `xnlh-dashboard` 重启正常，云端体检 **13/13 PASS**。
- **同日顺带治愈两项运行态问题**: ① 代码漂移（部署前 8 个文件 PARITY 不一致 → 全量一致）；② `KORU` 数据陈旧 67h → 引擎重启后装载含 KORU 的新池并立即拉数至当日 10:00 UTC（"引擎内存池 ≠ 数据库池"自愈）。
- **生效确认**: 引擎日志 `[realtime] 4/4 symbols updated (exchange=hyperliquid)` + `KORU: FLAT (Standby...)` 证实新池与纯 Mode B 口径已在主网运行；`Position reconciliation completed`、近 200 行日志零 CRITICAL。
- **T-59 实证完成（同日 10:08 UTC）**: 经 `--force-rotate` 强制轮换，新收敛逻辑**一次性通过** — 目标池剔除 `DECAY` 的 MRVL 后由 ORCL 补位至 5 标的，`last_rotation_date` 由 09-08 更新为 **2026-09-15**（收敛检查首次成功），池子恢复满员；引擎重启后装载 5 标的池并自动补刷 ORCL 数据至当日 10:00 UTC，体检 **13/13 PASS**。
- last_rotation_date: 2026-09-15 (收敛成功并盖章 — T-59 实证)
- next_rotation_date: 2026-09-29 (本次 09-15 提前轮换, 14D 节拍顺延)
- rotation_schedule: 14d (Tuesday **12:15** UTC，Python `run_daily` 驱动)

## 2026-09-15 云端数据库分库执行（对齐本地）
- **背景**: `split_databases.py` 于 09-14 只在本地执行（生成 251.7MB `binance_tradifi.db`），**云端从未执行** —— 云端 `alpha_os.db` 仍为 446.3MB / 227 标的（含 119 个币安停更遗留 + 7 张死表）。
- **脚本缺陷修复**: 数据目录原为本地布局硬编码 `ROOT/quant/data`，在云端会落到不存在的 `/opt/xnlh/quant/data`，sqlite3 随即**静默建空库** → 脚本"跑成功"而真库毫发无损（静默空转）。改为支持 `XNLH_DATA_DIR` 回退（与 `check_breadth._find_db` / dashboard `_DATA_DIR` 同款），并新增 `--check` 只读自检 + 目标库 fail-closed 存在性守卫。
- **执行**: 2026-09-15 10:46~10:49 UTC **停机执行**（空仓窗口：韩股已收、美股未开；因 VACUUM 需独占锁而引擎每 45s 写库，不停机必失败）：停引擎 → 备份 446.3MB → 分库 → 启引擎。
- **结果**: `alpha_os.db` **446.3MB → 78.6MB**（释放 367.8MB），标的 **227 → 108 个纯 Hyperliquid 标的**，现役表仅剩 `ohlcv_1h`；币安历史全量迁入 `binance_tradifi.db`（252.9MB：ohlcv_15m 134.9万行 / us_1h 45.3万行 / us_1d 10.8万行 / 1d 1.4万行 / 停更 1H 265,022 行 119 标的）。
- **验证**: 云端体检 **13/13 PASS**，池内 5 标的行情新鲜（10:00 UTC），引擎零 CRITICAL。
- **回滚点**: `/opt/xnlh/data/backup/alpha_os_pre_split_20260915.db`（446.3MB，确认稳定后可删以释放空间）。
- **面板口径已闭环 (T-61, 同日)**: 原"Hyperliquid 选股库"一行读 `hyperliquid_1h.db` 的 `COUNT(DISTINCT symbol)`（HL 全市场 **370 标的** = 104 股票代币 + 266 crypto/builder 永续），与"选股范围"口径不符。已改为双计数拆分显示：`n_stock`（HIP-2 股票）+ `symbols_all`（全市场），标签改"选股库 (HIP-2 股票)"，显示 `104 标的 / 全市场 370`；MD5 一致 + dashboard 重启生效。
- factor_naming: **契约 ID** = `dual_mode_1h`（`FactorRegistry` 注册名 / `universe.db` 主键值 / `trades.alpha_name`，2026-08-15 冻结发布，**不改**）｜ **显示名** = `momentum_breakout`（面板 API / HTML / 面板 JS / PWA 描述 / 引擎启动日志 / 信号 reason / 参数指纹前缀 `mb1h_` 全部统一展示）。全链代码符号（函数 / 常量 / 类 / 模块文件）已于 2026-09-15 收敛为 breakout 体系 — 见 **DEC-20260915-03**。
- active_exchange: Hyperliquid L1 (Mainnet, cutover completed on 2026-09-12)
- signal_mode: **纯 Mode B 开盘真突破**。Mode A 插针洗盘于 2026-09-15 退役（`presets.BREAKOUT_V20_SIGNAL.enable_sweep=False` + `strategy_config.factor_params` 显式声明）。此前代码中 Mode A 为**无条件启用**，与文档长期宣称的"已停用"不符 — 该次提交是实质策略口径变更。
- hl_backtest_baseline: +20.09% ($500 -> $600.43, MDD -5.73%, WR 57.9%, PF 1.99, 76 trades | **纯 Mode B 口径** + HL 真实 K 线 + Taker 0.0086% / Maker 0.0029% + Plan C + TP 8% + Breadth Gate | 命令: `python quant/scripts/backtest_hl_baseline.py`)
- hl_backtest_baseline_prev: +21.21% ($606.04, MDD -8.62%, WR 51.4%, PF 1.53, 138 trades) — 含 Mode A 的旧口径，保留供溯源对照（Mode A 的 62 笔只贡献 ~1.1pp 收益却让 MDD 恶化 2.9pp）。
- binance_backtest_baseline: **数字待重新锁定**。原记录 +9.07% ($545.34) 系 09-12 数据窗口；09-14 database split 后数据源已变更，当前 `code_check` BLIND 段实测 +17.63%，两者不可直接比较，待专项复核后重钉。
- as_of_utc: 2026-09-15T11:50:00Z

## 2026-09-15 T-25 跨 DEX equity 口径实测闭环（结论：无需修码）
- **方法**: 三方对照 — `audit_hl_account.py` 链上只读审计 + 逐 DEX `user_state` 原始字段探针 + 引擎账本。
- **跨 DEX 语义**: 统一账户 (Portfolio Margin) 下 **9 个 DEX（主 DEX 与 xyz/flx/vntl/km/abcd/cash/para/mkts/hyna）的 `accountValue` 全为 0** — 各 DEX 不持有独立余额，全局资金真相在 `spotClearinghouseState`。故 `get_balance` 的"主 DEX ≤0 → 回落现货 USDC"路径**即官方口径**；若改为 Σ per-dex 聚合反而**双计**。
- **逐位吻合**: `get_balance()` 实测 `{'total': 789.496054, 'margin': 789.496054, 'free': 789.496054, 'used': 0.0}` — equity 与链上 `USDC total = 789.496054` **逐位相等**；`free` 取自现货 `total − hold`（可用保证金口径，持仓时 `hold` 随占用上升）。
- **持仓期联动（满尺寸实证）**: 09-14 持仓期 **303 行** equity 记录随 uPnL **逐分钟波动**（801.86 → … → 790.91），幅度与当日 5 笔交易盈亏合计 −12.31 吻合；静态现金口径下持仓期应恒定，实测非恒定。
- **附带澄清**: `equity` 表 `capital` 列与 `equity` 恒等（303 行 delta 全 0）系 `engine.py:1676` 每周期 `self.capital = equity`（复利口径的当前策略资金）设计使然，**非写入缺陷**。
- **读数提示 (非缺陷)**: `audit_hl_account.py` 的 `Withdrawable` 取**主 DEX** 字段（无主 DEX 余额时显示 0.00），与 `get_balance()['free']` 口径不同；后者才代表实际可用资金。


## Gates and Guards
- breadth_gate: 以 check_breadth.py 判定为准（**2026-09-15 口径修订，DEC-20260915-01**）：有效覆盖前提下，`B >= 45%` 且**相对 7 日内最高 B 回撤 >= 10pp** 且 `B <= 55%` 触发 ON；触发后需先跌破 30%（B_COLD）、再首次回升，次日恢复。30% 是恢复前置条件，非触发条件。周二管线写入引擎镜像。
- breadth_gate_current: **OFF** — 2026-09-18 实测：`B=61.43%`，7日内高点 61.43%，回撤 0pp，`state=OFF`，**实盘正常开仓**（当日 SNDK / NBIS 已开仓）。
- breadth_gate_prev_rule: 原判据为"相对 **7 天前** B 下降 >= 10pp"，在断崖行情下结构性失效（单日跌幅可超过 45~55% 触发区宽度 10pp，"仍在高位"与"跌够 10pp"永不重叠）—— 2026-09-14 三笔做空被反弹止损 **-18.674 USDC** 即该盲区代价。修订依据与 A/B 回测见 DECISIONS.md。
- holiday_guard: NYSE/NASDAQ + KRX official holidays block new entries
- liquidity_gate: Spread <= 20bps, top 5 depth >= $2,000, 1000U slippage <= 0.15%

## Do-not-change
- 严禁因局部或短期结果删市场、删韩股、关停 B 模式
- 严禁将平台迁移、退出规则修改、新因子上线混成一次发布
- 严禁在未完成 T-19 专属选股评估前直接切换实盘 TRADING_FACTOR
- 保持周二 **12:15** UTC 既有轮换节拍不变

## Open risks
- 生产已运行于 Hyperliquid L1 主网统一账户体系（Portfolio Margin），现货与合约共享全局保证金，由 `broker.py` 自动识别 `spotClearinghouseState`，禁止人工二次划转。
- 周二选股管线与数据保鲜已 100% 原生化至 Hyperliquid 102 标的与 VIP0 费率，币安 API 外部调用已彻底拔除。
- ER(24) 仅作为只读状态特征入库（T-18），未实证前严禁参与开仓与选股决策。
