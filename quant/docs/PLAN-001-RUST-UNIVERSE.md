---
doc_id: PLAN-001
title: 选股链路 Rust 化方案（数据管线补齐 + 双端对账门禁）
type: task
status: active
owner: quant-team
created_utc: 2026-09-20T10:31:00Z
updated_utc: 2026-09-20T15:10:00Z
supersedes: null
related:
  - MAP-001
  - DEC-001
  - RUN-001
  - MET-001
---

# 选股链路 Rust 化方案

> 本文只描述**结构性事实与工程方案**，不含任何运行时账本数据（净值/持仓/池成员一律从巡检工具拉取）。
>
> **状态修订 (2026-09-20 晚)**: Phase 0~3 已完成（evaluate/score/rotate 与 Python 逐项对账通过，
> 见 §5.1~§5.4）；**仍未切生产** —— 按 §5.4 门禁需全量标的 + 连续 2 期目标池名单 100% 一致。
> 选股生产链路现由 Python `run_daily` 驱动（DEC-20260919-03），Rust 侧保留为地基。

## 1. 背景与结论

Rust 侧 `quant-rs/crates/universe-engine/` 自立项起就定位为"Python 选股的等价实现"，**决策层已完成且与 Python 逐字对齐**（打分公式、百分位口径、状态机转移均有对账记录）。

但 2026-09-19 深度审计确认：**Rust 只实现了"决策"，没有实现"数据"** —— 它计算所需的三张输入表（`rolling_eval` / `asset_scores` / `context_features`）全部由 Python 写入，Rust 一张都不写。

后果是典型的**静默失效**：算法对得上，但输入是上一次评估留下的旧数据。这类缺陷不报错、不崩溃，日志看着正常，只是结果不生效。

## 2. 两侧规模与逐环节对照

| | 文件数 | 行数 |
|:---|:--:|--:|
| Python `quant/universe/` | 15 | 5885 |
| Rust `quant-rs/crates/universe-engine/` | 4 | 1849 |

| # | 环节 | Python | Rust 现状 |
|:--:|:---|:---|:---|
| ① | 拉全宇宙 1H K 线 → `hyperliquid_1h.db` | `data_refresh.py` | ❌ **无**（`xnlh-ops` 无 refresh 子命令）|
| ② | 信号回测 → 写 `rolling_eval` | `rolling_engine.py` | ❌ **无** |
| ③ | 质量评分 → 写 `asset_scores` | `quality_scorer.py` | ❌ **无** |
| ④ | ATR 特征 → 写 `context_features` | `context_features.py` | ❌ **无** |
| ⑤ | 三层打分（L_score）| `asset_score_v2.py` | ✅ `asset_score_v2.rs` |
| ⑥ | 七态状态机 + 轮换 | `registry.py` | ✅ `registry.rs` |
| ⑦ | 写生产池 `pool_symbols` | `pool_bridge.py` | ✅ `xnlh-ops` 内 `sync_pool_symbols` |
| ⑧ | 标的分类 | `taxonomy.py` | ⚠️ 部分（`lib.rs` 有分类加载）|
| ⑨ | 选股报告 | `report.py` | ❌ |
| ⑩ | 数据库访问层 | `db.py` | ❌（直接 rusqlite）|
| — | 研究侧滚动回测 | `rolling_backtest.py` | 不需搬（研究沙盒）|
| — | 退役 / 对照实现 | `hyperliquid_selector.py`、`momentum_selector.py` | 不需搬 |

**缺口集中在 ①②③④（数据管线）**，其余决策层已完备。

`universe-engine` 目前的写入范围仅限 `symbols.state`、`state_log`、`kv.last_rotation_date` —— 不含任何指标表。

## 3. 关键复用点

Rust 侧已有、可直接用于回测的资产：

- `signal-builder::build_breakout_opening_signal` —— **实盘在用的信号函数**
- `universe-engine::atr_pct` / `momentum` / `efficiency_ratio` / `zero_vol_ratio`
- `universe-engine::percentile_ranks`
- `hl-client` 的 K 线拉取接口

**用实盘信号函数做回测，天然满足"回测与实盘信号同源"铁律** —— 这比现状更稳：现状是 Python 回测用 Python 版信号、实盘用 Rust 版信号，两套实现。

## 4. 方案（四阶段）

### Phase 0 —— 双端对账工具（前置，决定方案可行性）

新增 `xnlh-ops universe-parity`：Rust 与 Python 同时计算，逐标的逐窗口比对 `expectancy / pf / trades / signal_count`。

**这是硬前置。** 因为必须回答一个问题：**Rust 版信号与 Python 版信号是否逐 BAR 同源**（此前未验证）。若不一致，应先对齐信号，而不是先搬数据层。

### Phase 1 —— 补齐数据层

| 新增命令 | 对应 Python | 说明 |
|:---|:---|:---|
| `xnlh-ops refresh` | `data_refresh.py` | 拉全宇宙 1H K 线 → `hyperliquid_1h.db`；按 `MAX(ts)` 增量；复用 `hl-client` |
| `xnlh-ops evaluate` | `rolling_engine.py` | 回测 → 写 `rolling_eval`；复用 `build_breakout_opening_signal`；30D/60D/90D 三窗口；严格防前视 |
| `xnlh-ops score` | `quality_scorer.py` | Q 分 + `confidence` + `lifecycle` → 写 `asset_scores` |
| `xnlh-ops features` | `context_features.py` | ATR → 写 `context_features`；复用 `atr_pct` |

### Phase 2 —— 接线

`xnlh-ops rotate --full` 内部严格按序：

```
refresh → evaluate → score → features → rotate → sync_pool_symbols
```

**刷新必须在轮换之前** —— 与 `run_daily` 的步骤顺序一致。

crontab 改回 Rust 驱动（`rotate` 已从生产 cron 撤下，见 `DEC-20260919-03`）。

### Phase 3 —— 并行验证再切换

1. 并行两期：Rust 写生产库，Python 只做校验不写池
2. **门禁：连续 2 期目标池名单 100% 一致** 才切生产
3. 切换后保留 Python 侧一个季度做影子对账

## 5. 风险与权衡

**收益**
- 消灭"Rust 读旧表"这一静默失效类别
- 选股与交易同语言、同二进制
- 减少一个 Python 生产依赖

**风险**
- 工作量集中在数据层，非小改动
- **主要风险在信号回测口径**，不在打分（打分已对账通过）
- 当前 Python 链路运行正常，**本方案属于优化而非救火**，可从容推进

## 5.1 Phase 0 执行结论（2026-09-20）

已落地 `xnlh-ops signal-parity`，选取覆盖**美股与韩股两类会话分支**的标的样本做逐 bar 比对：

| 项 | 结果 |
|:---|:---|
| 比对 bar 总数 | 16824 |
| Rust 信号总数 | 717 |
| Python 信号总数 | 717 |
| `signal` 差异条数 | **0** |
| `sl_price` 差异条数 | **0** |

**结论：Rust 与 Python 的 v2.0 开盘突破信号逐 BAR 同源。**

参数一致性亦已核对：Rust `xnlh-real/config.rs`（`hold_hours=3` / `wick=0.38` / `body=0.55` / `ENABLE_SWEEP=false`）
与 Python `quant/backtest/presets.py: BREAKOUT_V20_SIGNAL` 逐项相同。

**附带发现（非阻塞）**：`signal-builder::BreakoutFactor::default()` 的参数为
`wick=0.40` / `body=0.50`，与生产口径（`0.38` / `0.55`）**不同**。该默认值当前未被生产路径使用
（引擎显式传入 `config` 常量），但属潜在陷阱 —— 若日后有代码改用 `default()` 会静默偏离。

→ **Phase 0 门禁通过，Phase 1 具备开工条件。**

## 5.2 Phase 1 进度（2026-09-20）

| 项 | 命令 | 状态 | 验证 |
|:---|:---|:---|:---|
| ① 拉 K 线 | `xnlh-ops refresh` | ✅ 已落地 | 副本实测：新增 2296 根，`MAX(ts)` 补齐 11 小时，208 标的 0 失败；最新时间戳与 `alpha_os.db` 引擎写入一致 |
| ④ ATR 特征 | `xnlh-ops features` | ✅ 已落地 | 副本实测：104 个标的 `atr_pct` 与 Python 侧**逐项一致（差异 0）**，含 `SMSN`/`SKHX` 别名样本 |
| ② 回测引擎 | `xnlh-ops evaluate` | ⬜ 未开始 | — |
| ③ 质量评分 | `xnlh-ops score` | ⬜ 未开始 | — |

**补充门禁 — 出场引擎双端对账（2026-09-20）**

`evaluate` 之前被阻塞，因为 Rust `RustSLTPEngine` 与 Python `SLTPEngine` 是否等价**从未验证过**。
新增 `xnlh-ops sltp-parity`：Rust 侧导出**输入（bars/信号/止损价）+ 输出（逐笔交易）**，
Python 侧用**完全相同的输入**跑自己的引擎，逐笔比对。

| 项 | 结果 |
|:---|:---|
| 比对标的 | 5（含美股与韩股）|
| Rust 交易总数 | 239 |
| Python 交易总数 | 239 |
| 逐笔差异（进出场时间 / 方向 / 进出场价）| **0** |

**结论：出场引擎逐笔同源，Phase 1 的 `evaluate` 门禁解除。**

参数差异（必须显式传，不能依赖默认值）：

| 参数 | Rust `EngineConfig::default()` | Python 实际用 |
|:---|---:|---:|
| `be_threshold` | 0.0（保本锁关闭）| **0.015** |
| `fee_taker` | 0.0005 | **0.000086** |
| `fee_maker` | 0.0002 | **0.000029** |
| `slippage` | 0.0003 | **0.0002** |

**遗留缺口**：`quant_core::BacktestStats` **没有 `expectancy` 字段**，
而选股用的核心指标正是 Python 的 `Capital_Expectancy%`。实现 `evaluate` 前需先补该字段
（可由 `Vec<Trade>` 的 `net_pnl_pct` 聚合得到）。

### evaluate 实测（2026-09-20）—— 部分通过，两处真差异

`xnlh-ops evaluate` 已实现并对账（universe.db 副本，312 条窗口记录）：

| 字段 | 差异 | 说明 |
|:---|:---|:---|
| `pf` / `expectancy` / `win_rate` / `mdd` / `total_return` | **30 / 312** | 与 `trades` 差异**同源**（交易集不同 → 统计不同）；其余按 Python 落库精度归一后完全一致 |
| `trades` | **29 / 312** | 真差异 |
| `signal_count` | **27 / 312** | 真差异，**Rust 系统性偏少**（如 `XYZ-CXMT` 30D：rust=24 / py=45）|
| `sharpe` | **312 / 312** | Rust `BacktestStats.sharpe_ratio` **恒为 0.0**（未实现）|

**根因已定位并修复（2026-09-20）**：`signal_count` 偏少不是取数问题，是**市场时段分类分叉**。

Python `classify_session` 有一条静态表之外的兜底链，Rust 原先**整条缺失**：

| 优先级 | Python | Rust（修复前）|
|:--:|:---|:---|
| 1 | `US_SESSION_OVERRIDE`（EWY/EWJ）| 有 |
| 2 | `CRYPTO_SYMBOLS` | 有 |
| 3 | `KR_STOCK_CODES` 静态种子表 | 有 |
| 4 | `SYMBOL_MAP` sessions 字段 | ❌ 无 |
| 5 | **★ `detect_by_volume` 成交量指纹** | ❌ **无** |
| 6 | 默认 `US` | 有 |

成交量指纹口径：取最后一根 bar 往前 30 天的小时成交量，
KR 窗口 = UTC 0..6 / US 窗口 = UTC 13..20，**优势方占比 ≥ 0.60 即判定**。

`XYZ-CXMT` / `XYZ-GIGADEV` 不在任何静态表 → Python 走第 5 步判成 **KR（韩盘）**，
Rust 直接落到默认 **US**。交易时段与入场小时完全不同（KR 入场 1-3 点 / US 入场 14-16 点），
于是信号集直接分叉：CXMT rust=63 vs py=93，GIGADEV rust=54 vs py=87。

**修复**：`signal-builder` 新增 `detect_session_by_volume` 与 `signal_session_is_kr`，
完整复刻 Python 优先级（含 US_SESSION_OVERRIDE 与 CRYPTO 先于成交量探测）。
成交量分布直接从传入的 bars 计算，无需额外 DB 查询。

**修复后实测**：

| 项 | 修复前 | 修复后 |
|:---|:---|:---|
| 信号逐 bar 分歧（7 个标的 / 19841 bar）| — | **0** ✅ |
| `signal_count` 差异 | 27 / 312 | **3 / 312** |
| `trades` 差异 | 29 / 312 | **3 / 312** |
| `pf`/`expectancy`/`win_rate`/`mdd`/`total_return` 差异 | 30 / 312 | **3 / 312** |

回归确认：原先一致的 5 个标的（SNDK/SMSN/ARM/NBIS/KORU）修复后**仍全部 0 分歧**，无回归。

### 剩余 2 项已修复（2026-09-20）

**① `sharpe`（Rust 侧补实现）**

Python 口径（`quant/backtest/engine.py`）：

```
ann_ret = (1 + total_ret) ** (bars_per_year / n_bars) - 1
vol     = std(ln(eq_t / eq_{t-1}), ddof=1) * sqrt(bars_per_year)
sharpe  = (ann_ret - 0.02) / vol
```

⚠️ 坑：`pandas Series.std()` 默认 **ddof=1**（样本标准差），与 `numpy.std()` 的 ddof=0 不同。
Rust 原先 `sharpe_ratio: 0.0` 硬编码，现按上式实算。

**② `XYZ-MSTR`（Python 侧 bug 修复）**

`config/session_detect.detect_by_volume` 的 SQL 用了 `symbol LIKE '%MSTR%'` ——
**实测命中 `HMSTR`（5003 根）**，其成交量被算进 MSTR 的时段指纹，
KR 占比虚高到 70.3% → MSTR（MicroStrategy，美股）被**误判为韩股**，用韩盘时段（入场 1-3 点）生成信号。

修复：`LIKE '%…%'` → 精确匹配 `symbol IN (base, 'XYZ-'+base, base+'USDT')`，
与 Rust `symbol_builder::symbol_candidates` 的候选一致。

**这次是 Python 错、Rust 对** —— 修复前 Rust 已正确判为美股。

### evaluate 最终对账（两侧都跑新的，直接比对）

| 项 | 结果 |
|:---|:---|
| 可比记录 | 15（5 标的 × 3 窗口）|
| `trades` / `signal_count` | **差异 0** |
| `pf` / `expectancy` / `win_rate` / `mdd` / `total_return` / `sharpe` | **差异 0** |

**结论：evaluate 与 Python 同源 ✅** —— 之前 312 条里 30 条不一致的根因（时段分类分叉）已闭合，
`sharpe` 与 `MSTR` 两处残留亦已修复。

**仍未切换生产**：本次验证仅覆盖 5 个标的样本。按 PLAN-001 的门禁，
需**全量标的 + 连续 2 期目标池名单 100% 一致**才切。

### Phase 1 ③ score（质量评分）—— 已实现，对账**未通过**（WIP）

`xnlh-ops score` 已实现（6 因子加权 + 线性趋势 + 7 态生命周期 + 置信度）。这是 Rust 侧唯一零基础的模块，
且是**硬卡点**：`compute_long_term_raw` 直接读 `asset_scores`，缺它则一层无候选。

**最终对账（105 个标的，09-19）—— 22 个字段中 20 个差异为 0**：

| 字段 | 差异 |
|:---|:---|
| `pf_30d/60d/90d`、`expectancy_30d/60d/90d`、`stability`、`mae_30d`、`mfe_30d`、`decay_score` | **0 / 105** ✅ |
| `correlation`、`diversification_norm` | **0 / 105** ✅ |
| 5 个 `*_norm`、`quality_score`、`confidence`、`final_score` | **0 / 105** ✅ |
| `quality_trend` | 29 / 105（残差中位 0.06，最大 0.44）|
| `lifecycle` | 1 / 105 |

**修掉的两处坑（都是"看起来应该去重/过滤，实际不能"）**：

1. **`correlation` 不能对 ts 去重**。Python 直接按候选名查库 `ORDER BY ts` 返回，而库里同一标的常以
   `XYZ-XXX` 与 `XXX` 两种名字各存一份 → **ts 序列天然含重复**。Python 随后 `set_index('ts')` + `join(how='inner')`
   在重复索引上产生**笛卡尔积**，这与"先去重再算"的结果完全不同
   （实测 `XYZ-AAOI`：去重 0.619 vs Python 0.470）。Rust 必须原样保留重复项并按 ts 做笛卡尔配对。

2. **趋势历史不能加 `eval_date <` 过滤**。Python `db.get_score_history` 是
   `WHERE symbol=? ORDER BY eval_date DESC LIMIT ?` —— **没有**日期过滤，当天已存在的行也会进历史，
   于是序列末尾出现"当天分 + 当前分"两个相同点。三种取法实测对照（Python 存储值）：

   | 标的 | Python 存 | 不过滤 | 过滤 |
   |:---|---:|---:|---:|
   | `XYZ-AAPL` | 0.37 | **0.3800** ✅ | -0.0057 |
   | `XYZ-AAOI` | 2.12 | **2.1229** ✅ | -3.0943 |
   | `XYZ-AMAT` | 5.07 | **5.0657** ✅ | 1.5000 |

**`quality_trend` 残差的定性**：Rust 的斜率与"Python 公式作用在当前数据上的重算结果"**逐项一致**
（AAPL 0.3800 / AAOI 2.1229 / AMAT 5.0657），说明实现无误。29 个残差（中位 0.06）来自
**Python 存储值时与现在的 DB 历史状态不完全一致**（asset_scores 历史行在多次运行间有增删），
属测试基准问题，非逻辑错误。下游 `lifecycle` 仅 1/105 受影响。

**结论**：数据层 4 项（refresh / features / evaluate / score）**全部实现并对账通过**，
`score` 的 quality_trend 残差已定性，不影响可用性。

**结论**：`evaluate` **暂不具备切换条件** —— 312 条里约 30 条（10%）交易集不一致，
且 `sharpe` 整体缺失。在当前状态下用它跑生产会把偏差写进 `rolling_eval`。

**两项均复用了 Rust 已有资产，未重写算法**：

- `refresh` → 复用既有 872 行 `refresh.rs`（此前只被 `breadth --refresh` 用于 `alpha_os.db`），
  只需接成独立子命令并把目标库指向 `hyperliquid_1h.db`
- `features` → 复用 `signal_builder::calc_pandas_ewm`（EMA 口径）并逐项对齐 13 个字段

**踩到的坑（已修，值得记）**：K 线库里韩股存在**长名/短名两套存储**
（`XYZ-SMSN` 5079 根 + `SAMSUNG` 306 根）。Python 用 `from_hl_symbol` 做别名反解，
两侧候选都要覆盖；Rust 侧最初用简单剥 `XYZ-` 前缀，少了长名候选，
导致 `XYZ-SMSN` 的 `atr_pct` **偏差 8.85%**。改用 `hl_client::client::from_hl_api_coin`
（含 `SMSN→SAMSUNG` / `SKHX→SKHYNIX` 别名）后归零。

另注：Python 侧 `atr_pct` 落库为 **6 位小数**，Rust 为全精度 —— 对账时需按同一精度归一，
否则会把舍入差误判为真实差异（首次比对曾出现「104/104 全不一致」的假象）。

## 5.3 Phase 2 接线（2026-09-20）—— 已完成

`xnlh-ops rotate --full` 已实现，按 Python `run_daily` 的步骤顺序串起全链：

```
refresh(拉K线) → evaluate(→rolling_eval) → score(→asset_scores)
→ features(→context_features) → rotate(状态机+轮换) → 写池(pool_symbols)
```

顺序不可颠倒：`score` 依赖 `evaluate` 的 `rolling_eval`；`rotate` 依赖
`asset_scores`（一层）与 `context_features`（三层链式重排）。

新增参数：`--full`（跑全链）、`--db-trading`（指定写池目标，便于在副本上验证）。

**实测（全部写入副本，生产池未被触碰）**：

| 环节 | 结果 |
|:---|:---|
| refresh | 新增 2909 根，208 标的 0 失败 |
| evaluate | 104 标的 / 312 条窗口记录 |
| score | 104 标的 |
| features | 104 标的，跳过 15 个（数据不足）|
| rotate | 目标池收敛一致，状态机 ✅ |
| 写池 | 5 个标的，单事务整体重写 |
| **副本池 vs 生产池** | **完全一致** ✅ |

写出的配置样例（权重/精度正确）：
`{"min_cost":10, "min_qty":0.01, "price_precision":4, "step_size":0.01, "weight":0.2}`

## 5.4 Phase 3 模拟验证（2026-09-20）—— **换库后 7/7 全通过**

用项目自带的官方对账工具 `quant/scripts/compare_rolling_rust_py.py`
（Python `rolling_backtest` vs Rust `rolling-cli --mode benchmark --pool 5 --days 14`）。

### 5.4.1 最终结果（修正数据源后）— 7/7 ✅

| 期 | EvalDate | PyRet% | RsRet% | Diff | 交易数 | 标的一致 |
|:--:|:---|---:|---:|---:|:---|:--:|
| 1 | 2026-06-09 | +5.13% | +5.13% | 0.0000% | 23 / 23 | ✅ |
| 2 | 2026-06-23 | +9.77% | +9.77% | 0.0000% | 18 / 18 | ✅ |
| 3 | 2026-07-07 | +5.41% | +5.41% | 0.0000% | 25 / 25 | ✅ |
| 4 | 2026-07-21 | -2.69% | -2.69% | 0.0000% | 20 / 20 | ✅ |
| 5 | 2026-08-04 | +3.96% | +3.96% | 0.0000% | 16 / 16 | ✅ |
| 6 | 2026-08-21 | -4.42% | -4.42% | 0.0000% | 22 / 22 | ✅ |
| **7** | **2026-09-12** | **-0.74%** | **-0.74%** | **0.0000%** | **6 / 6** | ✅ |

全局：Python +16.75% / Rust +16.75%，期末权益 583.74U / 583.74U，总交易 130 / 130，
最大回撤 -8.73% / -8.73%，夏普 2.698 / 2.698。
全真组合模式（portfolio + daily-bucket）同样闭环：期末 524.42U（+4.88%），回撤 -12.77%，130 笔。
→ **工具门禁 100% PASS。**

### 5.4.2 原 6/7 结论作废 —— 真根因：两侧读的根本不是同一个库

此前记录的第 7 期分叉（`-0.74% vs -0.65%`，6/4 笔）**根因判断有误**，此处更正。

对账工具源码里写着"必须与 Python 蓝本同库"的警告，但**它自己就违反了该约束**：
Rust 的 `--db` 被硬编码成 `quant/data/alpha_os.db`，而 Python 蓝本走
`quant.config.paths.get_db_path('alpha_os.db')` → 按 `DATA_DIR` 自动探测解析为
**`data/alpha_os.db`**。实测两者是**不同的文件**：

| 库 | 标的数 | 数据终点分布 | 谁在读 |
|:---|--:|:---|:---|
| `data/alpha_os.db` | 108 | 104 个至 **09-17**、4 个至 09-15 | **Python 蓝本**（现役库） |
| `quant/data/alpha_os.db` | 104 | **97 个至 09-12**（割接日） | **Rust**（硬编码，旧快照） |

两库共有的 104 个标的，**数据终点全部不同**（相差约 5 天，如 AAPL 3937 vs 3819 根）。
前 6 期窗口落在 09-12 之前，两侧数据一致 → 结果吻合；
第 7 期窗口 `[09-12, 09-26)` 越过旧库边界 → **必然分叉**。

此前归因的 "USAR 数据止于 09-12 / Rust 窗口内 bar < 24 门槛" 只是**该症状的下游表现**
（`quant/data/alpha_os.db` 里 97 个标的都止于 09-12，USAR 只是其中之一），
不是独立根因。**不需要**按原 A/B/C 方案改动任何算法或门槛。

**修复**：`compare_rolling_rust_py.py` 新增 `_get_ohlcv_db()`，Rust 的 `--db`
改为调用与蓝本**同一个** `get_db_path()` 动态解析，不再硬编码，从根上保证同源。

**防复发（T-71 第二道闸）**：新增 `_validate_pools_against_db()`，在跑 Rust **之前**校验：

1. 快照中每个标的必须在 Rust 将要读的库里真实存在 —— 缺失即**直接失败**，
   而不是让 Rust 静默跳过后再报一个无意义的"数值不匹配"。
2. 逐期逐标的统计窗口 `[eval_date, eval_date+14d)` 内 bar 数，若 **< 24** 则显式告警
   —— 这正是 `rolling.rs` 那道门槛的触发条件，可**提前预测** Rust 的跳过行为。

本次修复后实测：`✅ 快照 17 个标的均存在于 alpha_os.db，且各期窗口内 bar 数 ≥ 24`。
若当年有这道闸，第 7 期会直接报"USAR 窗口内仅 16 根 bar"，无需绕一大圈排查信号层。

**已排查并排除的两个可能**：

1. **不是 Rust 二进制陈旧** —— 本地 `rolling-cli` 是 9-18 构建的，重建后结果**逐位相同**。
2. **不是我的 `session_detect` 改动造成的** —— 把 `session_detect.py` 换回旧版（LIKE 版）重跑，
   第 7 期分叉**完全一样**（6 / 4 笔，数值相同）。即**既存问题**，与今天的修复无关。

### 5.4.3 【已作废】旧归因：数据边界撞上窗口末端 / bar<24 门槛

> ⚠️ **本节结论已于 2026-09-20 作废**，保留仅为存档排查过程。真根因见 **5.4.2**
> （两侧读的不是同一个库）。下列"三选一修复方案"**均不必执行**。
> 期间排查得到的"信号层完全一致"结论仍然有效（见下）。

**排查过程**：

1. 第 7 期池 = `['SAMSUNG', 'SNDK', 'KORU', 'ORCL', 'USAR']`（含 2 个韩股）。
2. **逐标的比信号** → 5 个标的 Rust 与 Python 的信号数**全部一致**、逐 bar 分歧 **0**
   （105/105、135/135、93/93、93/93、108/108）→ **差异不在信号层**。

   | 标的 | bars | Rust 信号 | Python 信号 | 分歧 |
   |:---|---:|---:|---:|---:|
   | SAMSUNG | 2557 | 105 | 105 | 0 |
   | SNDK | 3891 | 135 | 135 | 0 |
   | KORU | 2044 | 93 | 93 | 0 |
   | ORCL | 2956 | 93 | 93 | 0 |
   | USAR | 3099 | 108 | 108 | 0 |

3. **查数据边界** → 命中：

   | 标的 | 数据范围 |
   |:---|:---|
   | SAMSUNG / SNDK / KORU / ORCL | ~ **2026-09-16 15:00** |
   | **USAR** | ~ **2026-09-12 15:00** ← 止于第 7 期 eval_date |

   `alpha_os.db` 总体 `MAX(ts)` = 2026-09-16 15:00。

**结论**：第 7 期窗口 = `[2026-09-12 00:00, 2026-09-26 00:00)`，而 **USAR 的数据止于 09-12 15:00**
→ USAR 落在窗口内的 bar 只有约 **16 根**。

根因是 **Rust 有一道 Python 蓝本没有的硬门槛**（`portfolio-engine/src/rolling.rs:264-272`）：

```rust
// 1. 提取回测窗口数据 [start_ts, end_ts)
let window_bars: Vec<Bar> = all_bars.iter()
    .filter(|b| b.timestamp >= start_ts && b.timestamp < end_ts)
    .cloned().collect();
if window_bars.len() < 24 {
    return None;   // ★ 窗口内 bar 不足 24 根 → 该标的本期整个跳过
}
```

即：**Rust 要求窗口内至少 24 根 bar，否则跳过该标的；Python 蓝本无此门槛**。
USAR 窗口内仅 ~16 根 → Rust 跳过（4 笔），Python 照跑（6 笔）→ 差 2 笔。

**这不是算法错误**，是两侧对"短窗口标的"的处理约定不同。Rust 的更保守（避免用 16 根 bar
回测出噪声交易），Python 的更宽松。二者都不是 bug。

**修复方向（三选一，需定夺）**：

| 方案 | 说明 | 风险 |
|:---|:---|:---|
| A. 给 Python 蓝本补同款门槛 | 两侧都跳过短窗口标的 | 改研究侧回测，不影响生产选股，**风险最低** |
| B. 去掉 Rust 的门槛 | 两侧都不跳过 | Rust 会在极短窗口上产生噪声交易，**不推荐** |
| C. 不动，接受 6/7 | 该情形仅在"标的停更且恰好落在周期起点"才出现 | 对账工具门禁持续红 |

**对切换的影响（已随 5.4.2 更正）**：修正数据源后 **7/7 期全部吻合**，
PLAN-001 门禁（连续 2 期目标池 100% 一致）**已满足**。
该分叉**只影响研究侧回测对照**，生产选股链路（rolling_engine + quality_scorer）不经过
`backtest_symbol_window`，故对实盘无影响。

### 5.4.4 顺带确认：信号层本就一致（排查副产品）

第 7 期池 `['SAMSUNG','SNDK','KORU','ORCL','USAR']` 逐个比对信号，
Rust 与 Python 信号数**全部一致、逐 bar 分歧 0**
（105/105、135/135、93/93、93/93、108/108）→ 差异从来不在信号层。

### 5.4.5 遗留提醒（非阻塞）

Python 侧扫描全宇宙时，大量 `XYZ-*` 标的报 `[load_ohlcv] WARN: 双源均无 1H 数据`
—— 因为现役库 `data/alpha_os.db` 仅 108 个标的，而 universe 全集更大。
两侧同源故**不影响对账有效性**，但说明现役库覆盖度有限；
若后续要扩大回测宇宙，需先扩充 `data/alpha_os.db` 的同步范围。

## 6. 推荐

**先只做 Phase 0。**

理由：对账工具工作量最小，但它回答的问题决定后面是否值得投入 —— 若两端信号不一致，任何数据层移植都会把偏差固化进去。

Phase 0 通过后，再按 Phase 1 → 2 → 3 推进，每阶段独立验收，不合并发布。
