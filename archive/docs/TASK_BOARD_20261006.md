# XNLH 历史任务看板归档 (2026-09-24 ~ 2026-10-06 轮次: 订单流检验 · 闭包正名 · 信号加固)

> **归档说明**: 2026-09-24 至 2026-10-06 期间已结工单（包含订单流假突破检验、trading/ 闭包正名、SQLite 写入防踩踏加固、signal-builder 测试覆盖、信号分叉误报复核等）已完成验收或封存。为保持主看板聚焦，将详细排查过程、对账流水与复核教训全量归档至此。
> **原文溯源**: 精简自 `origin/main@85c6264` 的 `quant/docs/TASK_BOARD.md`，完整原文见该提交。
> **归档时间**: 2026-10-07 UTC

---

## 历史已结任务详细流水 (2026-09-24 ~ 2026-10-06)

### 投研与验证项 (Research)

- [x] `T-RES-02` **订单流做 1H 入场过滤器的可行性判定 (用户 2026-10-04 立项: 先判能不能验证, 再决定做不做)** : `done` (2026-10-06 omp 翻牌; 第 1 步 N=57 已完成, `DEC-20261004-02` 已封存)
  - **用户原始判断 (立项依据)**:
    - **判断 1 (措辞收窄)**: 凛冬堡"被动挂单死于逆选择"的结论封存时要写成 — **"在 14 天样本、taker 成本、5s 快照粒度下不可行"**, **不得写"彻底验死"**。原因: 有一部分是 5s 快照模拟不了排队位置与撤单时序造成的, **属模拟局限, 非市场结论**。结论本身不改, 今后不再投入时间。
    - **判断 2 (方向对, 瓶颈是样本量)**: 订单流做 1H 入场过滤方向正确, 但有三个硬问题: ① Trades 只覆盖 20 只美股/半导体标的, 生产主战场是 108 个加密与衍生品标的, 两者交集多大还不知道; ② 14 天里 1H 突破信号在这 20 只上可能只有几十个, 过滤器要证明"被剔除的单显著更差", 几十个样本统计功效不够; ③ 这批数据已被 5s 和 1m 两轮实验用过, 再测只能预先登记假设, 不能边看边调。
  - **第 1 步实施与结果**:
    - `build_breakout_opening_signal` (纯 Mode B, 默认参数) 在 14 天订单流窗口 (`2026-09-20 07:00` → `2026-10-04 07:00` UTC) 内的 **入场事件数 N = 57**。
    - **口径**: N 计**入场事件** (每个连续 `signal != 0` 段的首根 bar), 不是信号 bar 数。生产 `has_entered_today` 保证每日每标的最多一次入场。
    - **分布**: 17 只标的 (18 只有行情, HOOD 零信号); 美股窗 (13-20 UTC) **50** 笔, 韩股窗 (0-6 UTC) **7** 笔。
    - **门禁**: 57 笔全部落在 gate OFF 日 (09-21 ~ 09-28 共 6 个交易日), `N_gate_on = 0`。
    - **SKHX / SMSN**: 在生产库 `ohlcv_1h` 0 根 bar (只在 L2 有数据, 不在 `alpha_os.db`)。
    - **结论**: N = 57 < 60 → 按预设分支走 `N < 60`: 不做样本内结论, 只做特征工程 + 影子记录方案草案。
  - **N 对账 (agy 报 96 vs omp 报 57)**:
    - 两个数字全部定位: agy 的 96 = 自造 1H 源 (`trades/*.jsonl.gz` 聚合) × 21 天窗口; omp 的 57 = 生产 1H 源 (`alpha_os.db`) × 14 天窗口。生产同源口径下确为 57。
  - **封存记录**: 详见 `DECISIONS.md` [DEC-20261004-02]。

- [x] `T-RES-03` **订单流做 1H 入场过滤器 — 廉价代理先行 (108 只长历史 1H)** : `done` (2026-10-04 omp; 结论被 `DEC-20261004-02` 取代)
  - **动机**: 代理有效才说明订单流值得精细化; 代理无效, 订单流版很可能也不值得投入。
  - **实测结果**: 工具 `quant/research/lindongbao/tools/breakout_proxy_filter.py` 预登记 4 指标 (`CLOSE_POS≥0.50` / `VOL_ZSCORE≥0` / `RANGE_EXP≥1` / `TRADE_INT≥1`)。实测 **N=3460** 入场事件: 保留组每笔 **−24.85bp** vs 无过滤 **−9.52bp** vs 被剔除组 **−8.01bp** → 过滤后每笔期望下降 15.3bp, 分月 4/4 同向恶化。
  - **结论**: 代理路线否定, OHLCV 不含假突破信息, 转向影子记录攒样本 (设计见 `SHADOW_RECORD_DESIGN.md`, 暂不部署)。

- [x] `T-RES-01` **投研沙盒清理与工具收拢**: `done` (2026-10-04 agy 交付)

---

### 系统运维与重构项 (Operations & Refactoring)

- [x] `T-OPS-18` **`hl/__init__.py` 拆分 + `quant/run_real.py` 归档**: `done` (2026-10-06 交付并获批准)
  - **动因**: `quant/hl/__init__.py` 把 broker 与 signer 一并 re-export, 导致外部 import 误载下单代码。
  - **执行**:
    1. `hl/__init__.py` 移除 signer/broker re-export, `__all__` 收缩为 `[SymbolResolver, get_symbol_resolver]`;
    2. `quant/run_real.py` 经 git mv 归档至 `archive/legacy/run_real.py`;
    3. `code_check.py:341` 增加双向断言 (归档必须存在 + 原路径必须不存在, 防复活);
    4. 远端服务器 `/opt/xnlh/quant/run_real.py` 物理删除, deploy.py 同步移除清单。

- [x] `T-OPS-19` **`quant/trading/` 正名: 生产共享库 (非整体废弃)**: `done` (2026-10-06 omp 补齐闭包分析)
  - **事实**: AST 静态分析推翻"trading 目录整体废弃"的说法, 生产闭包实际加载 10 个在役模块 (`state`, `models`, `db`, `signal_builder`, `health`, `factor_base`, `pool_bridge`, `strategy_config`, `alert`, `drawdown_monitor`)。
  - **交付**: 文档修正措辞为"生产共享库", 确认 10 个模块全部有在役引用方, 原地不动。闭包外退役判定拆为 `T-OPS-28` 承接。

- [x] `T-OPS-20` **测试基线环境隔离: `test_pyo3_acceleration.py` 不再依赖 `/mnt/d` SQLite**: `done` (2026-10-06 复核)
  - 确认 WSL 9p IO 限制已自愈, 4 passed 0 failed, 无需改动。

- [x] `T-OPS-21` **面板护栏增加值形态判据 (EVM 私钥 / Bot Token)**: `done` (2026-10-06 omp 实现)
  - 在变量名黑名单后追加正则 `^(0x)?[0-9a-fA-F]{64}$` 与 Telegram bot token 格式校验, 命中即拒绝启动。

- [x] `T-OPS-24` **Breadth Gate 状态翻转 Telegram 告警与新鲜度监控**: `done` (2026-09-30 交付)
  - `xnlh-ops` 实现门禁状态翻转推送到 Telegram, 并在 `heartbeat` 与 `preflight` 中加入 36h 新鲜度校验。

- [x] `T-OPS-12` (逐笔孪生对账) / `T-OPS-25` **数据对账审计项**: `done` (2026-09-30 交付)

- [x] `T-OPS-29` **全系统规则集中瘦身、20 篇上限锁定与资产归档**: `done` (2026-10-05 交付合入)
  - 遵从精简原则, 三大入口规范单文件 < 80 行, 锁定全仓活跃文档上限 20 篇。

- [x] `T-OPS-30` **信号同源分叉 (误报, 已撤回 — 原编号 T-OPS-29 改为 30)**: `done` (2026-10-07 dsh 独立复核推翻, omp 自证后撤回)
  - **起因**: omp 曾向 `build_breakout_opening_signal` 输入乱序 bars, 见输出数组与有序输入不匹配, 误判"Rust 不内部排序去重", 并立工单称违反铁律 2。
  - **撤回依据 (dsh 独立复核)**:
    1. 代码本体: `signal-builder/src/lib.rs:259-276` 早在 10-02 (`920b3a9`, T-FIX-22) 就实现了慢速路径, 检测到乱序或重复时间戳时自动执行 `sort_by` + `dedup (keep last)`, 算完后按 `orig_idx` **回填原始维度**;
    2. 既有单测 `test_build_breakout_opening_signal_with_duplicates_and_behavior` 一直在断言内部去重且一直通过;
    3. omp 误读根因: 慢速路径按输入数组的原始顺序回填输出, omp 把"输出顺序 != 排序后顺序"误判为"未排序"。
  - **自证与留痕**: omp 改写测试 `test_ttest01_output_refilled_in_input_order_internal_sort`, 按 `timestamp -> signal` 映射断言乱序与有序输入语义 100% 一致通过。证明 Rust 实现自 10-02 起即完全正确, 撤回该工单, 编号重排为 T-OPS-30 消除重号。

- [x] `T-DB-01` **Rust 侧 SQLite `busy_timeout` 与风控写入防吞错**: `done` (2026-10-01 交付部署, commit `13f12e6`)
  - 全 Rust 连接统一配置 `busy_timeout(3000ms)` 并加上 PRAGMA WAL; 风控状态持久化失败重试退避改为 45 秒; 首次重试立即执行。

---

### 文档、测试与问题修复 (Docs, Tests, Fixes)

- [x] `T-DOC-02` **SYSTEM_MANUAL 接管表述过期修正**: `done` (2026-10-02 交付)
- [x] `T-DOC-03` **任务面板 ID 撞名解撞**: `done` (2026-10-02 交付)
- [x] `T-DOC-06`, `T-DOC-07`, `T-DOC-09`, `T-DOC-10`, `T-DOC-20`, `T-DOC-21`, `T-DOC-29`: `done` (均已交付并随各次发布合入)
- [x] `T-TEST-01` **`signal-builder` 行为级单测补齐**: `done` (2026-10-06 omp 补齐 7 项测试, 覆盖上影线过滤、开仓区间、回填语义等)
- [x] `T-TEST-02`, `T-TEST-03`: `done` (测试套件健全)
- [x] `T-OBS-15` **云上系统只读核查**: `done` (2026-09-29 交付)
- [x] `T-OBS-25` **选股结果符号归一化**: `done` (2026-10-06 交付, 修复跨所别名在基线回测中静默缺席的问题)
- [x] `T-FIX-09`, `T-FIX-10`, `T-FIX-11`, `T-FIX-12`: `done` (2026-09-25 交付)
- [x] `T-FIX-13` **日股信号窗显式映射 (KIOXIA / SOFTBANK)**: `done` (2026-09-29 部署)
- [x] `T-FIX-14` **`state_log` 断更误读收口**: `done` (2026-09-29 对账收口)
- [x] `T-FIX-16`, `T-FIX-17`, `T-FIX-18`, `T-FIX-19`, `T-FIX-20`, `T-FIX-21`, `T-FIX-22`, `T-FIX-23`: `done` (2026-09-30 ~ 2026-10-02 交付)
- [x] `T-FIX-25` **`get_asset_metas` 降级防开仓**: `done` (2026-10-06 交付, 资产元数据不完整时 fail-closed 禁止新开仓)
- [x] `T-FIX-26`: `done`
- [x] `T-REVIEW-01`: `done`
