# XNLH 项目任务总看板 (TASK_BOARD)

> **版本定位**: 全项目统一任务调度中心、跨模型/跨会话无损交接港  
> **核心原则**: 事实单一权威、断点精确到命令、零口头假承诺、严格区分离线开发与生产运行  
> **最后刷新**: 2026-10-07 19:30 UTC (agy: T-DOC-31 看板理顺、三档分流、过期时点出清与历史全量下沉归档)  

---

## 🧭 当前生产与基准状态锚点 (System State Anchors)

### 1. 线上生产实盘 (`xnlh-aliyun`)
- **二进制 SHA256**: `fdd606c3bc44ce977df6879c7381a4e60a65c66021be3fedb8ee6633e2dea1a9` (7,829,400 B, ELF 64-bit)
- **来源 Commit**: `e1f9884` (部署建档见 `DEC-20261007-01`, 2026-10-07 04:40:23 UTC 替换 / 04:42:16 restart)
- **运行状态**: `xnlh-real.service` active / MainPID 2188302 / `NRestarts=0` / RSS ~20MB / 0 持仓 / Breadth Gate ON
- **风控核心键**: `peak_equity=805.651642` (未被重置), `equity` 30s 连续写入, 日志已带 UTC 时间戳
- **异常计数**: panic / ERROR / `[T-DB-01]` / `[E01 Warning]` / `[SL-Guard] Warning` 均为 0
- **回滚备份**: `/opt/xnlh/bin/xnlh-real.bak-ba8a464a` (sha256: `ba8a464a...`)
- **下一个硬时点**: **2026-10-13 12:15 UTC** (周二选股换池 cron `15 12 * * 2`, P11 窗口 09-29~10-13 结算)

### 2. 回测基准状态: 候选基线 (待锁定)
- **候选基准**: `+28.58%` (76 笔 / MDD -4.12% / 胜率 63.2% / 获利因子 2.38 / 期末 $642.88)
  - 脚本与命令: `PYTHONPATH=. python quant/scripts/backtest_hl_baseline.py`
  - 参数口径: **Plan C** 策略参数 (3% 硬止损 + 1.5% BE + 0.2% 缓冲 + 1.5% 移动止损 + 8% 止盈 + 3h 超时 + HL VIP0 费率 0.86bps)，策略层入参与实盘 `config.rs` 一致；注意两端参数签名函数未统一 (回测为 `presets.build_param_hash`，实盘为 `config.calculate_params_hash` 且含风控项)，回测原生不输出实盘的 `bd92ed9d` 签名。
  - 对应一致快照锚点 (2026-10-07 05:48 UTC 拉取, 本地 integrity_check 全 OK):
    - `data/alpha_os.db`: `d6d9dc8f9c490c0685e660b2130495199a52c6642d5ad2cb3671659df2176a0c`
    - `data/trading_log.db`: `21b2e5c20f62296310b3bf72ed95429abc0f1ac83589a48009609a114596d2f1`
    - `quant/universe/universe.db`: `e441d3b371748dc778dfc3c0ee34feff5b7eeafa2902856ff3a30083292a2bbf`
  - 对照组实测 (同一快照关门禁 `breadth_gate=False`):
    - 收益回落至 `+24.21%`，MDD 恶化至 `-6.36%` (+2.24pp)，交易数暴增至 `132 笔` (多 56 笔)，胜率降至 56.1% (-7.1pp)，PF 降至 1.76，期末 `$621.07` (净值低 -3.39%，多亏 $21.81)；
    - 分期明细实测: P5~P8 两侧逐笔完全一致 (+15.51%, +4.68%, +1.45%, +4.83%)；多出的 56 笔全落入 P9~P11，三期收益分别为 -2.78% (22笔)、-0.30% (21笔)、-0.33% (13笔)。实证门禁避开的是连续三期阴跌磨损，而非断崖式急跌。
  - 状态: **候选基线，待用户最终确认定档**。
  - 历史旧基线归档: `+21.21% / 138 笔` (含 Mode A 插针洗盘，已退役); `+20.09% / 76 笔` (旧通用费率压制，已纠正); `+23.05% / 102 笔` (旧分库 7 周期产物，不可比已归档)。

### 3. 生产运维查验硬指标
- **日志标记查验**: 出现 `[T-DB-01]`, `[E01 Warning]`, `[SL-Guard] Warning`, `[Equity] WARN` 必须留痕归因。
- **数据连续性判据**: `trading_log.db` 的 `equity` 表相邻时间戳间隔 > 90 秒即为丢点。

---

## 🎯 任务全景与三档分流调度

```
【第一档：当前可做（只读 / 离线 / 文档）】 ───> 数据清单(T-OPS-31) / 镜像隔离(T-OPS-22) / 看板整理(T-DOC-31)
【第二档：10-13 换池后动（代码 / 引擎 / 重构）】 ─> trading退役(T-OPS-28) / 符号收口(T-OPS-32) / 状态机移植(T-OPS-07)
【活跃投研与监控项（按既有跟踪）】 ───────> 登记簿分母(T-RES-04) / 子账户方案(T-RES-05) / 纸面记录(T-RES-06)
【第三档：已冻结 / 暂缓 / 历史关闭项】 ──────> 权限收紧(T-SEC-01) / 历史封存项(T-RES-02/03) / 全量历史归档
```

---

### 第一档：当前可执行（只读 / 离线 / 文档整理）

- [ ] `T-OPS-31` **全库数据清单与跨语言环境基线梳理**: `open` (2026-10-07 立项, 只读)
  - **背景**: 库路径有软链混淆 (`hyperliquid_1h.db -> alpha_os.db`)，且存在 site-packages 内 `quant_rs` 与工作区同名误区。
  - **事实确认**:
    1. 生产服务器 `xnlh-aliyun` **未安装 `quant_rs`**，全 Python 进程在纯 Python 降级模式平稳运行；
    2. 本地 WSL `site-packages/quant_rs` 是 `quant-rs/crates/quant-pyo3` 编译的 `.so` 扩展，非纯 Python 包；
    3. `alpha_os.db` 的 `ohlcv_1h` 具主键 `(ts, symbol)`，整点 FeedSync 显式剔除 forming bar，入库幂等无重复乱序。
  - **范围**: 交付数据清单文档（6 库真实路径、软链、最新时间戳、符号风格、表结构）；明确 `quant_rs` 跨端基线。
  - **验收**: 库清单齐备，无断链无假设。

- [ ] `T-OPS-22` **本地 `data/` 陈旧镜像隔离标记 (`README.mirror`)**: `open`
  - **动因**: 本地 `data/` 是云端拉取的离线快照，曾因时效滞后引发“09-29 假熔断”误判。
  - **范围**: ① 本地 `data/` 根目录创建 `README.mirror`，明确标注“陈旧快照，禁止据此推断线上实时状态”；② 确认 `bus-ts.db` 等孤立库用途。
  - **验收**: 本地目录标记完成，文档提示到位。

- [x] `T-DOC-31` **任务看板理顺、过期时点清退与历史归档**: `done` (2026-10-07 agy 交付)
  - **交付物**:
    1. 清退过期 10-06 选股时点与已办待办；
    2. 2026-09-23 轮次（`T-OPS-01` ~ `T-OPS-13`、`T-FIX-05` ~ `T-FIX-08`）全量下沉归档至 `archive/docs/TASK_BOARD_20260923.md`；
    3. 2026-09-24 ~ 2026-10-06 已结工单全量下沉归档至 `archive/docs/TASK_BOARD_20261006.md`；
    4. 纠正 `T-OPS-29` 编号冲突，将误报撤回任务重编为 `T-OPS-30`，保留 10-05 规则精简为 `T-OPS-29`；
    5. 任务看板重构为清晰三档分流。

---

### 第二档：等 10-13 换池后执行（实盘代码 / 引擎 / 目录重构）

- [ ] `T-OPS-28` **`quant/trading/` 闭包外模块退役判定与归档** (`T-OPS-18` 拆出): `open` (依赖 T-OPS-19 已完成; **未获用户明确批准不动代码**)
  - **背景**: `quant/trading/` 既有生产依赖的活代码（`pool_bridge.py` 换池写库、`signal_builder.py` 同源蓝本等 10 个在役模块），又有已退役的历史代码。
  - **范围**: ① AST 静态分析精算进出名单；② 确认无外部引用的模块迁入 `archive/legacy/`；③ 生产闭包内 10 模块原地不动。
  - **前置**: 待 10-13 换池平稳完成后执行。

- [ ] `T-OPS-32` **标的符号命名与映射单一事实源收口**: `open` (2026-10-07 梳理立项)
  - **现状**: 符号转换散落在 6 处（Python `to_hl_symbol`/`from_hl_symbol`/`to_api_name`、Rust `hl-client::resolve_hl_api_coin`、Rust `refresh::to_hl_symbol`、Go `NormalizeSymbol`/`resolveCoin`）。
  - **范围**: 统一收敛为标准契约，消除各语言各工具独立处理 `XYZ-`、`xyz:` 和别名的重复逻辑。
  - **前置**: 换池稳定后进行。

- [ ] `T-OPS-07` **逐标的七态状态机移植到 Rust (`evaluate_transitions` 同源)**: `open`
  - **阻断关系**: 本项未完成前，**严格阻断 `T-OPS-06` (Rust 接管换池 cron)**；生产换池继续由 Python `run_daily.py` 维持。
  - **范围**: Rust `universe-engine::registry` 补齐六条转换判据，双轨对账确认转换集 100% 逐字吻合。

- [ ] `T-OPS-06` **资产池 14 天轮换调度接管 (`xnlh-ops rotate --full --write`)**: `blocked_pending_T-OPS-07`
  - 阻断解除前不得切换生产 crontab。

- [ ] `T-OBS-21` **选股打满 HL 额度限速与引擎 429 告警抗压**: `open`
  - Python 侧选股限速工具已实现，待 10-13 换池后伴随发布生效；引擎侧 429 短路保护已上线。

- [ ] `T-OBS-22` **`[SL-Guard]` 挂 SL 失败与 `[Risk] Error` 告警补齐 (含 429 遇到止损单排查)**: `open`
  - 补齐止损挂单失败向外部 Telegram 的即时报警，杜绝无硬止损外部零感知。
  - **排查专项**: 明确回答入场开仓后若挂交易所 SL 遭遇 429 限速，引擎重试窗口、持仓暴露时间与 Telegram 降级报警机制。

- [ ] `T-OBS-26` **`get_equity` 全 DEX 扫描冗余排查与性能收敛**: `open` (2026-10-07 立项)
  - 排查 `engine.rs` 整点开仓循环与断路器更新时，`get_equity` 是否重复触发全 11 个 DEX 扫描与资金统计，优化为单周期缓存避免 API 额度浪费。

- [ ] `T-OBS-24` **preflight 盘中健康度与降级实时可见性**: `open`
- [ ] `T-OBS-18` **实盘成交滑点与成交质量汇总**: `open` (仅限生产库 `.backup` 只读副本分析)
- [ ] `T-FIX-15` **选股数据保鲜按生产池标的 fail-closed**: `open` (非阻断，池内标的保鲜失败则中断轮换)
- [ ] `T-OPS-14` **面板降权 + 主 `.env` 文件系统层隔离**: `open` (面板改为独立低权限用户运行)
- [ ] `T-OPS-23` **搬迁前重算生产 import 闭包并核对清单自洽性**: `open` (T-OPS-18 的前置)
- [ ] `T-OPS-26` **breadth --refresh 部分失败静默**: `open` (低优先级)
- [ ] `T-TEST-04` **信号同源断言与 tick 精度单测补齐**: `open` (承接 T-TEST-01 未覆盖的 ±1 tick 边界)

---

### 进行中投研与常规监控项 (Research & Monitoring)

- [ ] `T-RES-04` **候选登记簿 Bonferroni 分母=158 (agy 补候选清单)**: `open`
- [ ] `T-RES-05` **容量规则先行: 子账户方案 (agy 起草/omp 复现, 风险路径)**: `open`
- [ ] `T-RES-06` **向前纸面记录 60 信号或 60 天**: `open`
- [ ] `T-RES-07` **派活工单 (H1~H4 规格)**: `open`
- [ ] `T-OBS-16` **盯第一笔成交 (含 SL/`[SL-Guard]` 核验)**: `open`
- [ ] `T-OBS-17` **重看门禁判定**: `open`
- [ ] `T-OBS-19` **positions_degraded 告警缺失排查**: `open`
- [ ] `T-OBS-20` **gate 无数据新鲜度检查**: `open`
- [ ] `T-OBS-23` **引擎日志时间戳核验与格式规范**: `open` (生产环境新日志已带 UTC 时间戳，待长期抽查)

---

### 第三档：已冻结 / 暂缓 / 历史关闭项

- [ ] `T-SEC-01` **收紧 agent 对生产服务器的权限边界**: `frozen`
  - **用户决定 (2026-10-01)**: 暂不修改 sudoers / 暂不建专用 key。
  - **解除条件**: 入金增资前、长周期无人值守前、账户规模变化时必须重新提请。
- [ ] `T-SEC-02` **清理 `authorized_keys` 来源不明公钥**: `frozen` (用户 09-30 决定暂不删除)
- [x] `T-OPS-29` **规则体系集中精简、20 篇上限锁定与资产归档**: `done` (2026-10-05 交付合入)
- [x] `T-OPS-30` **信号同源分叉 (误报已撤回)**: `done` (原编号 T-OPS-29 重号纠正为 30; 2026-10-07 dsh 复核推翻, omp 自证撤回; 确认 Rust 慢速路径自 10-02 起正常生效)
- [x] `T-RES-02` **订单流 1H 入场过滤器可行性判定**: `done` (N=57 样本不足，封存见 `DEC-20261004-02`)
- [x] `T-RES-03` **订单流廉价代理检验**: `done` (4 代理指标实测恶化，封存见 `DEC-20261004-02`)
- [x] `T-OPS-18` **`hl/__init__.py` 拆分与 `quant/run_real.py` 归档**: `done` (2026-10-06 用户批准并删除远端旧文件)
- [x] `T-OPS-19` **`quant/trading/` 正名为生产共享库**: `done` (2026-10-06 闭包清单补齐)
- [x] `T-OPS-20` **测试基线环境隔离核验**: `done` (9p IO 限制已自愈，4 passed)
- [x] `T-OPS-21` **面板护栏增加值形态判据 (EVM 私钥 / Bot Token)**: `done` (2026-10-06 落地)
- [x] `T-OPS-24` **Breadth Gate 状态翻转 Telegram 告警与新鲜度监控**: `done` (2026-09-30 落地)
- [x] `T-OPS-12` (逐笔孪生对账) / `T-OPS-25` **数据对账审计项**: `done`
- [x] `T-DB-01` **Rust SQLite busy_timeout 与写入防吞错**: `done` (2026-10-01 交付部署)
- [x] `T-DOC-02` **SYSTEM_MANUAL 接管表述过期修正**: `done` (2026-10-02 交付)
- [x] `T-DOC-03` **任务面板 ID 撞名解撞**: `done` (2026-10-02 交付)
- [x] `T-DOC-06`, `T-DOC-07`, `T-DOC-09`, `T-DOC-10`, `T-DOC-20`, `T-DOC-21`, `T-DOC-29`: `done`
- [x] `T-TEST-01` **`signal-builder` 行为级单测补齐**: `done` (2026-10-06 交付)
- [x] `T-TEST-02`, `T-TEST-03`: `done`
- [x] `T-OBS-15` **云上系统只读核查**: `done` (2026-09-29 交付)
- [x] `T-OBS-25` **选股结果符号归一化**: `done` (2026-10-06 交付)
- [x] `T-FIX-09`, `T-FIX-10`, `T-FIX-11`, `T-FIX-12`: `done` (2026-09-25 交付)
- [x] `T-FIX-13` **日股信号窗显式映射 (KIOXIA / SOFTBANK)**: `done` (2026-09-29 部署)
- [x] `T-FIX-14` **`state_log` 断更误读收口**: `done` (2026-09-29 对账收口)
- [x] `T-FIX-16`, `T-FIX-17`, `T-FIX-18`, `T-FIX-19`, `T-FIX-20`, `T-FIX-21`, `T-FIX-22`, `T-FIX-23`: `done`
- [x] `T-FIX-25` **`get_asset_metas` 降级防开仓**: `done` (2026-10-06 交付)
- [x] `T-FIX-26`: `done`
- [x] `T-REVIEW-01`: `done`
- [x] **2026-09-24 ~ 2026-10-06 轮次全量历史已结项详细流水**:
  - 全量归档至 [`archive/docs/TASK_BOARD_20261006.md`](../../archive/docs/TASK_BOARD_20261006.md)。
- [x] **2026-09-23 轮次全量已结项 (`T-OPS-01` ~ `T-OPS-13`, `T-FIX-05` ~ `T-FIX-08`)**:
  - 全量归档至 [`archive/docs/TASK_BOARD_20260923.md`](../../archive/docs/TASK_BOARD_20260923.md)。
- [x] **2026-09-20 及之前历史任务归档**:
  - 全量归档至 [`archive/docs/TASK_BOARD_20260920.md`](../../archive/docs/TASK_BOARD_20260920.md)。
