---
doc_id: STA-001
title: XNLH 生产基线现行状态快照
type: status
status: active
owner: quant-team
created_utc: 2026-09-11T06:46:00Z
updated_utc: 2026-09-16T07:30:00Z
supersedes: REP-008
related:
  - CLAUDE.md
  - quant/docs/TASK_BOARD.md
  - quant/docs/DECISIONS.md
---

# Production Status

## 本轮状态口径（2026-09-13 部署上线确认）
- **deployed_status**: 2026-09-13 18:38 UTC 通过 `deploy.py` 完成云端冷备（`/opt/xnlh_backup_20260913_183622.tar.gz`，375MB）与全量部署（commit `05e0dae`），83 个发布文件 MD5 100% 强一致；`xnlh-real`、`xnlh-dashboard`、`xnlh-market-collector` 全部 active (running)；云端快速体检 12/13 PASS（仅 1 项未注资提示，预期内）；外网 Basic Auth 直连 `:5002` 200 OK。
- **closed_tasks**: T-39（HL真实资金费）、T-40（平仓幂等与异常包裹）、T-41（双路出场定因）、T-43（下单量相对容差）、T-44（保本武装恢复最紧动态止损）、T-45（废除假敞口）、T-47（注释/默认TP/bar_watch阻断）、T-48（user_fills加权均价回查）、T-49（HL管道限流与forming bar剔除）、T-50（报表头动态插值与Rust CLI入参强校验）、T-51（KR清单单一权威与质量评分分布）、T-52（参数哈希覆盖与资产类型校验）、T-53（Rust面包度门禁快照解耦）、R02（逐笔对账硬闸门）、R06（面板公网Basic Auth与币安WS隔离）。
- **active_production_commit**: `05e0dae`（生产运行），本地工作树保持干净并对齐任务看板（`5f614e2`）。
- **production_freeze**: 周一开盘前生产撮合代码严格冻结，不触碰任何运行中状态。
- **pending_tasks** (8 条): **P2** — T-55（执行层极端异常分支治理 E01~E04，定档 09-19~20 周末 T-16 批）、T-16 阶段二（撮合状态机 Rust 下沉；阶段一已交付）、T-18（ER24 特征离线回填）、T-19（选股评估插件化解耦）；**P3** — T-42（非 KR/US 时区会话扩展）、T-45（真实名义敞口表）、T-46（`event_log` 归档）、T-64（部署重启触发 HL 429 假警）。**2026-09-15 闭环**: T-25（跨 DEX equity 口径实测，结论无需修码）、T-57（因子命名收敛）、T-58~T-62、T-63（双引擎数据层错配）、T-65（三段式保本止损移植 + 逐 bar 对账）、T-66（拉新并发化 + 币安僵尸步骤清除）、**T-68（门禁恢复双通道）、T-69（门禁数据源解析错位）**；T-54/T-56（09-14 提前完成）。**2026-09-16 闭环**: **T-70（`session_detect` 数据源收敛至 `ohlcv_1h`，清理云端废弃库）**、**T-71（面包度门禁日频化升级：`check_breadth --refresh --write` 全宇宙并发拉新 + crontab 每日 12:15 UTC 自动判定）**、**T-72（生产执行端全量 Rust 单二进制接管决策与 10 条强类型架构契约）**、**T-74（实盘分频双轨 2s 极速风控 + 整点精准 K 线落库保鲜入场与 HIP-2 创新区多 DEX 穿透闭环）**。

## 门禁实况（2026-09-16 07:24 UTC 实测，T-71 日频化落地）
- **数据源**: `_find_db()` 经 `config.paths.DB_ALPHA_OS` 解析至 `/opt/xnlh/data/alpha_os.db`（104 标的 / 78MB / 最新 bar 07:00 UTC）。
- **judge() 实时**: 104 标的并发增量拉新（新增 1890 根 bar，0 失败）；`day=2026-09-16`｜`B=30%`｜`7日内高点 51%`｜`回撤 -21pp`｜`state=ON`｜`当日新触发: False`｜`活跃周期最低 B=26%`。
- **引擎镜像**: 已写入 `/opt/xnlh/data/trading_log.db` 的 `shadow_state`。
- **调度治理**: 由原周频改为**每日美股盘前 12:15 UTC 自动日频拉新并判定写入**（crontab 已部署），解决断崖行情滞后与平日覆盖率不足问题。
- **市场背景**: 自 2026-09-10 触发以来持续处于冷态保护，回撤 -21pp，**门禁 ON 正确拦截新开仓**。

## Baseline（生产运行基线）
- previously_recorded_code_commit: 107fbe4 (历史生产记录；实际线上 commit 待查询)
- production_freeze: 历史冻结声明待重新核验；本地已有未发布整改，不宣称生产无 P1
- market_collector: xnlh-market-collector 云端活跃运行 (20 只活跃标的 1Hz L2 深度, 14 天 TTL, 本地 sync_market_data.py 分钟级 SQLite 聚合)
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
- rotation_schedule: 14d (Tuesday 12:00 UTC)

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
- breadth_gate_current: **ON** — 自 2026-09-10 触发起生效（2026-09-15 11:02 UTC 写入引擎镜像），B=32%、7 日内高点 62%、回撤 -29pp，**尚未跌破 30%**（周期最低 31%）→ 实盘**停止新开仓**，持仓止损止盈照常。
- breadth_gate_prev_rule: 原判据为"相对 **7 天前** B 下降 >= 10pp"，在断崖行情下结构性失效（单日跌幅可超过 45~55% 触发区宽度 10pp，"仍在高位"与"跌够 10pp"永不重叠）—— 2026-09-14 三笔做空被反弹止损 **-18.674 USDC** 即该盲区代价。修订依据与 A/B 回测见 DECISIONS.md。
- holiday_guard: NYSE/NASDAQ + KRX official holidays block new entries
- liquidity_gate: Spread <= 20bps, top 5 depth >= $2,000, 1000U slippage <= 0.15%

## Do-not-change
- 严禁因局部或短期结果删市场、删韩股、关停 B 模式
- 严禁将平台迁移、退出规则修改、新因子上线混成一次发布
- 严禁在未完成 T-19 专属选股评估前直接切换实盘 TRADING_FACTOR
- 保持周二 12:00 UTC 既有轮换节拍不变

## Open risks
- 生产已运行于 Hyperliquid L1 主网统一账户体系（Portfolio Margin），现货与合约共享全局保证金，由 `broker.py` 自动识别 `spotClearinghouseState`，禁止人工二次划转。
- 周二选股管线与数据保鲜已 100% 原生化至 Hyperliquid 102 标的与 VIP0 费率，币安 API 外部调用已彻底拔除。
- ER(24) 仅作为只读状态特征入库（T-18），未实证前严禁参与开仓与选股决策。
