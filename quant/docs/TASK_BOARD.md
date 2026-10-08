# XNLH 项目任务总看板 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-10-08 23:35 UTC (agy: 登记 T-OPS-43 闭环对账修复 reduce-only 残仓与链上 SL 掉单假武装漏洞)  

---

## 🧭 当前生产与基准状态锚点 (System State Anchors)

### 1. 线上生产实盘 (`xnlh-aliyun`)
- **二进制 SHA256**: `bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90` (7,848,344 B, ELF 64-bit)
- **来源 Commit**: `bbedbc3` (部署建档见 `DEC-20261009-01`, 2026-10-08 23:42:02 UTC restart)
- **运行状态**: `xnlh-real.service` active / MainPID 2237520 / `NRestarts=0` / RSS ~7.2MB / 0 持仓 / Breadth Gate ON
- **风控核心键**: `peak_equity=805.651642` (未被重置), `equity` 30s 连续写入, 日志带 UTC 时间戳
- **异常计数**: panic / ERROR / `[T-DB-01]` / `[E01 Warning]` / `[SL-Guard] Warning` 均为 0
- **回滚备份**: `/opt/xnlh/bin/xnlh-real.bak-662b0b8a` (sha256: `662b0b8a...`)
- **下一个硬时点**: **2026-10-13 12:15 UTC** (周二选股换池 cron `15 12 * * 2`, P11 窗口 09-29~10-13 结算)

### 2. 回测基准状态: 正式基线 (已锁定)
- **正式基准**: `+28.58%` (76 笔 / MDD -4.12% / 胜率 63.2% / 获利因子 2.38 / 期末 $642.88)
  - 脚本与命令: `PYTHONPATH=. python quant/scripts/backtest_hl_baseline.py`
  - 参数口径: **Plan C** 策略参数 (3% 硬止损 + 1.5% BE + 0.2% 缓冲 + 1.5% 移动止损 + 8% 止盈 + 3h 超时 + HL VIP0 费率 0.86bps)，策略层入参与实盘 `config.rs` 一致；注意两端参数签名函数未统一 (回测为 `presets.build_param_hash`，实盘为 `config.calculate_params_hash` 且含风控项)，回测原生不输出实盘的 `bd92ed9d` 签名。
  - 对应一致快照锚点 (2026-10-07 05:48 UTC 拉取, 本地 integrity_check 全 OK):
    - `data/alpha_os.db`: `d6d9dc8f9c490c0685e660b2130495199a52c6642d5ad2cb3671659df2176a0c`
    - `data/trading_log.db`: `21b2e5c20f62296310b3bf72ed95429abc0f1ac83589a48009609a114596d2f1`
    - `quant/universe/universe.db`: `e441d3b371748dc778dfc3c0ee34feff5b7eeafa2902856ff3a30083292a2bbf`
  - 对照组实测 (同一快照关门禁 `breadth_gate=False`):
    - 收益回落至 `+24.21%`，MDD 恶化至 `-6.36%` (+2.24pp)，交易数暴增至 `132 笔` (多 56 笔)，胜率降至 56.1% (-7.1pp)，PF 降至 1.76，期末 `$621.07` (净值低 -3.39%，多亏 $21.81)；
    - 分期明细实测: P5~P8 两侧逐笔完全一致 (+15.51%, +4.68%, +1.45%, +4.83%)；多出的 56 笔全落入 P9~P11，三期收益分别为 -2.78% (22笔)、-0.30% (21笔)、-0.33% (13笔)。实证门禁避开的是连续三期阴跌磨损，而非断崖式急跌。
  - 状态: **正式基线，已锁定定档** (2026-10-08 用户确认定档)。
  - 历史旧基线归档: `+21.21% / 138 笔` (含 Mode A 插针洗盘，已退役); `+20.09% / 76 笔` (旧通用费率压制，已纠正); `+23.05% / 102 笔` (旧分库 7 周期产物，不可比已归档)。

### 3. 生产运维查验硬指标
- **日志标记查验**: 出现 `[T-DB-01]`, `[E01 Warning]`, `[SL-Guard] Warning`, `[Equity] WARN` 必须留痕归因。
- **数据连续性判据**: `trading_log.db` 的 `equity` 表相邻时间戳间隔 > 90 秒即为丢点。

---

## 🎯 任务全景与聚焦调度

```
【硬时点：2026-10-13 12:15 UTC】 ───> 资产池 14 天轮换调度 (Python run_daily / universe.db 写池)
【换池后高危防身与架构收口】 ──────> 挂 SL 防 429(T-OBS-22) / 扫库收敛(T-OBS-26) / 符号收口(T-OPS-32) / 闭包清理(T-OPS-28)
【日常运维巡检 Checklist】 ────────> 首笔成交(T-OBS-16) / 门禁日志(T-OBS-17) / 滑点(T-OBS-18) / 降级(T-OBS-19/24)
【挂起 / 冻结 / 历史归档】 ─────────> 权限冻结(T-SEC-01/02) / 状态机过度工程挂起(T-OPS-07/06) / 远期投研移入README
```

---

### 一、硬时点准备（2026-10-13 12:15 UTC）

- [ ] **资产池 14 天到期轮换调度与入库核验 (P11 结算 / P12 启动)**: `open`
  - **调度机制**: 云端周二 cron `15 12 * * 2` 调用 Python `run_daily.py` (内调 `pool_bridge.py`)。
  - **硬性验收**: 
    1. 选出新一期 5 只资产标的，写入 `quant/universe/universe.db`；
    2. 同步写入 `data/trading_log.db` 的 `pool_symbols`；
    3. 生产 Rust `xnlh-real` 进程（`pool_monitor` 线程）平稳热感知新池，不发生 panic 或进程退出。
  - **前置准备**: 确认 Python 限速工具就绪（防打满 HL 额度），换池前后核验 0 持仓或持仓平移状态。

---

### 二、换池后高危防身与架构收口（实盘代码 / 引擎 / 数据）

- [x] `T-OPS-43` **闭环对账修复 reduce-only 残仓误清与链上 SL 掉单假武装漏洞**: `done` (branch `agy/T-OPS-43-reconcile-reduce-only-and-sl-guard-gaps`)
  - **动因**: Check 1 (reduce-only 拒单误判残仓直接清空缓存导致裸奔)、Check 2 (报错文本黑名单易漏检)、Check 3 (交易所撤销止损后本地影子键仍让权导致止损裸奔)。
  - **交付**: ① 遇 reduce-only 强制调用 `get_positions()` 对账链上残仓，残仓存在则更新重试，仅全平才清理；② 补齐 Hyperliquid 报错文案矩阵并定向单测覆盖；③ 引入 `live_exchange_sls` 存活表对账挂单，链上单失效/被撤影子键立即注销由本地软止损无缝接管；④ 本地全量门禁 13/13 PASS。

- [x] `T-OPS-42` **执行链路过度防御瘦身与出场单一裁决官落地**: `done` (branch `agy/T-OPS-42-trading-core-slimming-decoupling`)
  - **动因**: 全系统存在多达 18 处同步阻塞点（最坏耗时 27.7s）；出场逻辑中交易所硬止损单与本地市价止损发单竞态打架；SQLite 锁等待 3s 迎战 Python 30s 倒挂；入场 pending_fill 占用 120s 锁；每秒 REST 轮询堵塞 WS 行情流。
  - **交付**: ① 统一 SQLite `busy_timeout` 为 5000ms 消除跨进程锁倒挂；② 剔除 HL Client 429 同步 sleep 250ms，瞬时短路冷却收敛至 5s；③ 确立出场单一裁决官：有交易所硬止损时本地绝不抢发市价平仓单，挂 SL 重试退避压缩至 50ms/100ms；④ 彻底移除 `exit_cooldowns`，平仓遇 `reduce-only` 拒单立即认清并瞬时清理本地缓存；⑤ 移除 `pending_fill` SQLite 写入与 120s 死等，改用纯内存原子集合 `in_flight_entries`；⑥ 主循环 REST 请求降频为无仓 30s / 有仓 5s 节拍，彻底解耦并释放 WS 毫秒行情流；⑦ 本地全量门禁 13/13 PASS。

- [x] `T-OBS-22` **`[SL-Guard]` 挂 SL 失败与 429 报错重试兜底**: `done` (branch `agy/T-OBS-22-sl-retry-429`)
  - **动因**: 生产实盘已在 `engine.rs` 增加 429 短路保护，但入场开仓后若挂交易所 SL 遭遇 429 触发限速，须明确重试窗口与持仓暴露兜底。
  - **交付**: ① `engine.rs` `arm_exchange_sl` 遇 429/瞬断增加最多 3 次尝试（250ms/500ms 渐进退避）；② 连续 3 次失败打印 CRITICAL 并直发 Telegram 高危警报（带 HTML 转义与 300s 标的级限频防风暴）；③ 定向单测 81/81 全部通过。

- [x] `T-OPS-33` **`quant-go` (`xnlh-ctl`) 控制台全面维护与生产事实对齐**: `done` (branch `agy/T-OPS-33-go-ctl-hardening`)
  - **动因**: 实盘 Rust 与 Python 近期修复与增添状态（SL 告警、连亏、峰值、14天换池），Go 控制台需同步对齐符号契约、风控全景与质检规则。
  - **交付**: ① 统一权威符号契约 `symbols.go`（别名、前缀双向兼容、CLOID 归一）；② 探针与对账解决假阴性与虚假差异；③ DB 与状态看板升级风控全景（连亏/峰值/回撤/SL告警）；④ 数据库新鲜度阈值校准为 15 天，新增 equity 90s 连续性丢点核查；⑤ 监控面板去硬编码动态池；⑥ Go 单测、静态检查与构建 100% 通过。

- [ ] `T-OBS-26` **`get_equity` 性能收敛与单周期缓存优化**: `open`
  - **动因**: 整点开仓循环与断路器更新时，`get_equity` 会频繁全表扫描 SQLite 11 个 DEX 资金统计，浪费 IO 与 CPU。
  - **范围**: 在 `engine.rs` 引入 tick/周期级缓存，同一评估周期内复用 equity 读数，杜绝循环内重复全扫。
  - **执行节点**: 待 10-13 换池平稳后开工。

- [ ] `T-OPS-32` **标的符号命名与单一契约收口（消除 6 处分叉与软链）**: `open`
  - **现状**: 符号转换散落在 Python（`symbols.py`）、Rust（`hl-client` / `refresh`）、Go 三端共 6 处；本地 `hyperliquid_1h.db` 依赖软链指向 `alpha_os.db`。
  - **范围**: ① 建立强类型单一符号转换契约，彻底统一 `XYZ-`、裸名转换规范；② 消除业务代码对软链 `hyperliquid_1h.db` 的直接依赖，彻底拔掉软链。
  - **执行节点**: 待 10-13 换池平稳后开工。

- [ ] `T-OPS-28` **`quant/trading/` 闭包外退役模块归档**: `open`
  - **范围**: 经 AST 闭包分析，确认除 10 个活模块（`pool_bridge.py`, `signal_builder.py` 等）外，将无外部引用的历史死代码迁入 `archive/legacy/`。
  - **执行节点**: 待 10-13 换池平稳后开工。

---

### 三、日常运维巡检 Checklist（日常运行抽查，非待办工单）

> 本节为日常巡检核对项，不作为工程阻塞工单，按生产查验硬指标执行。

- [ ] `T-OBS-16` **盯首笔真实成交**: 产生新交易时核验 SL 挂单与 `[SL-Guard]` 触发日志。
- [ ] `T-OBS-17` **门禁状态翻转日志核验**: 关注每日 07:15 UTC `Breadth Gate` 计算与 Telegram 推送。
- [ ] `T-OBS-18` **实盘成交滑点与执行质量核查**: 仅在产生交易后取生产库 `.backup` 只读副本抽查。
- [ ] `T-OBS-19` / `T-OBS-24` **健康度与降级标记抽查**: 检查是否出现 `positions_degraded` 或 preflight 降级警告。

---

### 四、挂起 / 冻结 / 历史归档区

#### 1. 权限与敏感配置冻结
- [ ] `T-SEC-01` **收紧 agent 对生产服务器权限边界**: `frozen`（用户 10-01 决定暂不修改 sudoers / 暂不建专用 key）。
- [ ] `T-SEC-02` **清理 `authorized_keys` 来源不明公钥**: `frozen`（用户 09-30 决定暂不删除）。

#### 2. 过度工程无限期挂起
- [ ] `T-OPS-07` / `T-OPS-06` **Rust 状态机重写换池调度**: `suspended`
  - **说明**: Python `run_daily.py` 换池历经多月运行平稳，全 Rust 重构状态机投入产出比极低且引入新风险，无限期挂起；生产继续由 Python 调度。
- [ ] `T-OPS-14` **面板降权 + 主 `.env` 文件系统层隔离**: `suspended`（配合 T-SEC-01 冻结）。
- [ ] `T-TEST-04` **信号同源 ±1 tick 边界测试**: `suspended`（非核心阻断）。

#### 3. 远期投研规约剥离
- `T-RES-04` (Bonferroni 分母=158) / `T-RES-05` (独立子账户方案) / `T-RES-06` (60天向前记录) / `T-RES-07` (H1-H4 规格):
  - **说明**: 属于远期独立 Alpha 投研方法论规范，当前实盘仅运行 Plan C 单一策略，主看板不挂活跃工单；规范全文由 [`quant/research/README.md`](../research/README.md) 单一事实源维护。

#### 4. 本轮（2026-10-07）收官结项与环境清理
- [x] `T-OPS-31` **全库数据清单与跨语言环境基线梳理**: `done` (入账 [quant/data/README.md](../data/README.md))
- [x] `T-OPS-22` **本地 `data/` 陈旧镜像隔离标记**: `done` (创建 `data/README.mirror`，明确离线快照严禁推断线上)
- [x] `T-DOC-31` / `T-DOC-32` **任务总看板理顺与大脱水**: `done` (清退 19 项虚胖噪音，聚焦换池与高危防身)
- [x] `T-OBS-23` **引擎日志 UTC 时间戳规范化**: `done` (已随 `e1f9884` 部署上线并稳定运行)
- [x] `T-OBS-20` **Gate 无数据新鲜度日志拦截**: `done` (已实证拦截并记录 `[Gate]` 日志)
- [x] `T-OPS-26` **breadth --refresh 证据误读澄清**: `done` (已合入主干 `main`)
- [x] **5 个僵尸/过期分支物理清理**: `done` (`dsh/T-OPS-26`, `omp/T-RES-02`, `omp/T-RES-04`, `agy/T-FIX-27`, `agy/T-RES-01` 均已物理删除)

#### 5. 历史归档索引指针
- 完整原文精简自 `origin/main@85c6264` 之 `TASK_BOARD.md`，详尽流水见对应归档：
  - [2026-09-24 ~ 2026-10-06 历史已结项流水 (`archive/docs/TASK_BOARD_20261006.md`)](../../archive/docs/TASK_BOARD_20261006.md)
  - [2026-09-23 轮次历史已结项流水 (`archive/docs/TASK_BOARD_20260923.md`)](../../archive/docs/TASK_BOARD_20260923.md)
  - [2026-09-20 及之前历史任务归档 (`archive/docs/TASK_BOARD_20260920.md`)](../../archive/docs/TASK_BOARD_20260920.md)
