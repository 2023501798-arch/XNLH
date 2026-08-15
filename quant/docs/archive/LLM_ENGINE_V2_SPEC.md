# XNLH LLM 交易引擎 V2 — 设计方案与执行准则

> 执行 agent 请通读全文后再动手。本文档是唯一需求来源，与本文冲突的口头指示一律以本文为准。
> 背景：OI 因子已于 2026-08 确认失效（4 标的 IC 同步转负），信号层切换为 LLM 决策引擎（MiMo-V2.5-Pro）。
> 现有基础设施全部保留复用：6H 引擎循环、exchange adapter、risk controller、RegimeGate、Shadow 模式、Dashboard。

---

## 0. 宪法 — 不可违反的 9 条红线

1. **LLM 只出信号，不碰执行。** 仓位大小、止损、熔断、杠杆全部由确定性代码决定。LLM 输出不得直接触发订单。
2. **交易所侧 STOP_MARKET 硬止损永远保留。** LLM Guardian 是软性增强，任何情况下不得替代或撤销交易所条件单。
3. **特征工程在代码层完成。** 严禁把原始 K 线序列直接喂给 LLM。LLM 只看压缩后的结构化状态摘要。
4. **决策记忆必须注入。** 每次调用上下文必须包含最近 5 次决策及其实际盈亏结果，杜绝多空来回打脸。
5. **所有 LLM 调用全量落库。** prompt、response、解析结果、latency、token 数，一次不落。
6. **confidence 只做二值门槛，不乘仓位。** 门槛 0.65，仓位由组合管理器按固定规则分配。
7. **prompt 版本化冻结。** prompt 存文件、记录 hash，禁止根据近期表现回调措辞。修改 = 新版本 = 重新走 shadow 验证。
8. **唯一有效验证是 shadow 实跑。** 任何"历史点位盲测下注""强化训练""自我反思进化"产生的战绩一律无效（LLM 训练数据含历史结果，属数据泄漏）。禁止构建此类闭环。**边界（V1.2）：模型知识截止之后的数据段允许用于一次性能力摸底（见 §6.5），摸底数据段用后即焚——不得用于回调 prompt 或反复重测。**
9. **上线与放弃标准事先写死**（见 §6），到期严格执行，不允许"再调调就好了"。

---

## 1. P0 修复清单（现有 `trading/mimo_engine.py`，必须先做）

| # | 问题 | 位置 | 修复方案 |
|---|------|------|---------|
| 1.1 | **HOLD 被执行成平仓**（严重 bug） | L244 `HOLD -> FLAT` | 引入三态语义：`LONG/SHORT` → 开仓信号；`FLAT` → 平仓信号；`HOLD` → 无操作仅记录。AlphaSignal 层不得将 HOLD 折叠进 FLAT，引擎消费侧对 HOLD 不产生任何 intent |
| 1.2 | Guardian 巡检不落库 | `evaluate_5m_position_guardian` | 新建 `llm_guardian_decisions` 表（schema 见 §4），每次巡检必须写入，含 executed_action |
| 1.3 | 无决策记忆 | `build_market_context` | 从 `llm_decisions` 读回该 symbol 最近 5 条决策 + 实际结果（关联 trades 表的 pnl_pct），注入 context 的 `recent_decisions` 字段 |
| 1.4 | OI 重复喂毒 | L94-114, L152 | 删除 `oi_chg_1h/6h/24h` 输入，改为水平类指标：当前 OI 名义值、OI 占市值比、资金费率水平、资金费率百分位（90 天）。system prompt 删除 "analyze open interest accumulation/liquidation" 措辞，改为 "assess derivatives crowding（拥挤度）" |
| 1.5 | Guardian prompt 预编程激进退出 | L331-347 | 删除 "You must NOT wait for the -3% hard stop loss"。退出激进度在 §5 统计结果出来前，Guardian 只输出诊断，不输出执行指令 |
| 1.6 | temperature=0.2 | L178, L361 | 改为 0 |
| 1.7 | 裸 `sqlite3.connect` | 全文件 | 统一走 `trading.db.get_connection`（WAL + 30s timeout + 上下文管理） |
| 1.8 | 经验记忆无注入路径 | — | `mimo_experience_memory.json` 中的条目作为静态参考文本注入 system prompt 末尾，前缀明确标注 "Historical reference notes (unverified, advisory only)"。禁止描述为"训练成果"或"铁律" |

---

## 2. 引擎 V2 模块划分

```
quant/trading/
├── llm_client.py        # 统一 LLM 调用层（新增）
├── llm_features.py      # 特征摘要构建，纯函数（新增，从 mimo_engine 拆出）
├── mimo_engine.py       # 保留：开仓决策编排（1H 节奏，消费上面两个模块）
├── llm_guardian.py      # 持仓守护巡检（新增，从 mimo_engine 拆出）
└── prompts/             # 版本化 prompt 模板（新增）
    ├── entry_v1.md      # 开仓决策 system prompt
    └── guardian_v1.md   # 守护巡检 system prompt
```

**模块职责：**

- `llm_client.py` — 唯一的 LLM HTTP 出口。职责：超时（45s）、重试（2 次，指数退避）、temperature=0、model 版本锁定并随决策落库、token 计量、单次调用成本计算。其余模块严禁直接 `httpx.post`。
- `llm_features.py` — 纯函数：输入 DataFrame，输出 dict 摘要。无 IO、无 LLM 调用，可单测。这是宪法第 3 条的落点。
- `mimo_engine.py` — 开仓决策编排：取数 → 特征 → 决策记忆 → 调用 → 解析 → 校验 → 落库 → 产出 AlphaSignal。解析失败返回 NO_ACTION（不产生 intent）。
- `llm_guardian.py` — 仅在系统存在持仓时被唤醒，节奏 5 分钟。**唤醒前置检查（V1.1）：美股代币标的处于 `US_CLOSED` 时段 → 跳过本次巡检，写入 `SKIPPED_OFFHOURS` 记录（不调用 API，不计成本）**。输出三档诊断（见 §5）。所有结果落 `llm_guardian_decisions`。
- `prompts/` — prompt 从文件加载，每次调用记录文件 hash 到审计表。代码里不出现 prompt 正文。

---

## 2.5 标的池与时段感知（V1.1 新增）

**背景事实**：标的池含两类资产，数据语义完全不同——
- **纯加密永续**（HYPE/ZEC/ETH/BTC 类）：7×24，交易所 K 线即真实市场
- **美股代币**（SNDK/MU 类）：锚定美股，但交易所上的 K 线/成交量**只反映本所交易者行为**，美股休市时代币基本死水，波动集中在美股盘前盘后。真实价格锚必须另取美股行情

**标的池配置**（`config/symbol_pool.py`，集中管理，每个标的一条）：

```python
SYMBOL_POOL = [
    {"symbol": "HYPE", "type": "CRYPTO_PERP",  "exchange": "binance-usdt-perp", "sessions": "24_7"},
    {"symbol": "ZEC",  "type": "CRYPTO_PERP",  "exchange": "binance-usdt-perp", "sessions": "24_7"},
    {"symbol": "ETH",  "type": "CRYPTO_PERP",  "exchange": "binance-usdt-perp", "sessions": "24_7"},
    # 美股代币：exchange / underlying_ticker 待确认后填写
    {"symbol": "SNDK", "type": "US_STOCK_TOKEN", "exchange": "TBD", "underlying": "SNDK", "sessions": "US_MARKET"},
    {"symbol": "MU",   "type": "US_STOCK_TOKEN", "exchange": "TBD", "underlying": "MU",   "sessions": "US_MARKET"},
]
```

**时段感知（llm_features 职责）**：每次构建上下文时计算当前美东时间，标注 `session` 字段：`US_PREMARKET（04:00-09:30 ET）/ US_REGULAR（09:30-16:00 ET）/ US_POSTMARKET（16:00-20:00 ET）/ US_CLOSED`。纯加密标的恒为 `ALWAYS_OPEN`。**LLM 上下文必须含此字段**，防止把盘后死水误判为"缩量滞涨恶化"。

**美股代币双数据源**：
1. 交易所代币 K 线（本所交易者行为）
2. 真实美股行情（锚，来源：Yahoo Finance yfinance，15min 级延迟可接受）

特征层新增：`underlying_price`（真实股价）、`premium_pct`（代币价折算后相对真实股价的偏离度）、`underlying_chg_pct`（真实美股涨跌幅）。**偏离度是显式特征**——LLM 需要看到代币相对锚的拉伸程度，偏离极端时回归风险上升。

**数据管道要求**：美股行情独立采集任务（拉取 underlying ticker 的实时/延迟报价，频率 ≥15min），落库缓存，行情缺失时特征层降级为仅代币数据并标注 `underlying_data: MISSING`，禁止用代币价格冒充真实股价。

---

## 3. 数据流

```
【开仓线 — 1H 节奏，每标的】
行情/OI/费率 DB ──> llm_features.build_context()
                        │  (+ llm_decisions 最近5条 + trades 盈亏)
                        ▼
                  llm_client.call(prompts/entry_v1.md)
                        │  严格 JSON 解析 + schema 校验
                        ▼
                  AlphaSignal ──> 现有 engine ──> risk.approve ──> 执行
                  (LONG/SHORT/FLAT/HOLD 四态, HOLD 无 intent)

【守护线 — 5 分钟节奏，仅有持仓时】
持仓状态 + 最近 10 根 5m K线 ──> llm_guardian.evaluate()
                        │
                        ▼
        三档诊断 HEALTHY / WARNING / DANGER（V2 起仅为诊断，见 §5）
                        │
                        ▼
        WARNING → 建议动作（记录，不自动执行）
        DANGER  → 平仓建议信号 → 仍走 risk.approve → 人工/引擎确认
```

---

## 4. 数据库 Schema（新增表）

```sql
CREATE TABLE IF NOT EXISTS llm_guardian_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    symbol TEXT NOT NULL,
    position_side TEXT NOT NULL,        -- LONG / SHORT
    entry_price REAL,
    current_price REAL,
    unrealized_pnl_pct REAL,
    action TEXT NOT NULL,               -- HEALTHY / WARNING / DANGER
    confidence REAL,
    diagnosis TEXT,                     -- 模型的微观诊断文本
    suggested_action TEXT,              -- NONE / TIGHTEN_STOP / EXIT
    executed_action TEXT NOT NULL,      -- NONE / STOP_TIGHTENED / EXIT_SUBMITTED / EXIT_REJECTED_BY_RISK
    prompt_tokens INTEGER,
    completion_tokens INTEGER,
    latency_s REAL,
    model_version TEXT,
    prompt_hash TEXT,
    raw_response TEXT,
    created_at TEXT NOT NULL
);
```

`llm_decisions` 表追加列（ALTER TABLE）：`latency_s REAL`、`model_version TEXT`、`prompt_hash TEXT`。

---

## 5. 任务 A：5m 回撤统计（先于一切 Guardian 调优，纯确定性代码）

**目的**：验证"浮亏 -0.5%~-1% 时提前砍仓 vs 持有到规则离场"哪边期望更高。此统计结果决定 Guardian 的退出激进度，在此之前 Guardian 不得输出任何执行性指令。

**输入**：
- `trading_log.db` trades 表：过去全部历史持仓（entry_time、exit_time、entry_price、exit_price、symbol、side、pnl_pct）
- 5m K 线：若本地无 5m 数据，用币安 API 按持仓区间分页抓取（ccxt fetch_ohlcv timeframe='5m'），落库缓存

**方法**：对每笔历史持仓，沿 5m 序列找首次触及 -0.5% / -1.0% / -1.5% / -2.0% 浮亏的时刻 t*，模拟两条路径：
- 路径 A：t* 立即平仓，实现该时刻的实际浮亏
- 路径 B：继续持有至真实离场点，实现真实 pnl

**分层统计（V1.1）**：按标的类型分两组独立出结论——纯加密组（7×24 全量 bar）；美股代币组**只统计美股活跃时段（盘前+盘中+盘后）的 bar，休市死水 bar 剔除**，否则"回撤后恢复率"会被死水污染成虚高。两组结论分开写，不得合并。

输出报告（`data/early_exit_study_{date}.md` + 控制台）：每个阈值下的样本数、路径 A/B 平均收益、差值、差值 t 检验、按标的分组结果。

**判定**：若所有阈值的路径 A 均值都劣于路径 B 且显著（p<0.05），Guardian 的定位收缩为"仅 DANGER 级离场建议"；若存在优势阈值，才允许将该阈值写入 guardian prompt v2 并重走 shadow。

---

## 6.5 能力摸底（Phase 0，V1.2 新增 — 先于一切完善工作）

**目的**：用最小代价回答唯一关键问题——**MiMo-V2.5-Pro 能否读懂行情**。摸底不过关，后续全部工程不做，直接止损。

**MVP 范围（半天可完成）**：
- `llm_features.py`（特征纯函数）+ `llm_client.py`（调用层，temperature=0）+ `prompts/entry_v1.md`
- `mimo_engine.py` 仅修 3 项：1.1 HOLD 四态 bug、1.6 temperature、1.7 get_connection。其余 P0 项与模块拆分**后置到能力通过之后**
- 不需要：Guardian、双账本、随机基线、Dashboard 改造

**前置任务**：查官方文档确认 MiMo-V2.5-Pro 知识截止日期 D0。摸底数据全部取 D0 之后（模型不可能记得的行情）。

**盲测 A — 截止后数据回放**：
- 从 D0 至今的行情中取 ≥80 个 1H 决策点（HYPE/ZEC/ETH 混合，覆盖趋势段/震荡段/事件段）
- 每个决策点只喂截至 t 的特征，取 LONG/SHORT/FLAT 判断
- 用 t+6H 与 t+24H 实际收益评分

**盲测 B — 实时前瞻（与 A 并行）**：
- MVP 挂实时数据，每 1H 对每个标的出判断并落库（llm_decisions 表已具备）
- 24H 滚动对答案，周一即有 ~72 个样本点

**评分维度**：
- 方向准确率：仅统计 LONG/SHORT 判断 vs 实际方向（6H 与 24H 各算一次）
- FLAT 率（和稀泥检测）：模型偷懒全说 FLAT 视为不合格
- confidence 分桶校准：高置信桶准确率应 ≥ 低置信桶

**判定线（写死，n = 有方向判断的样本数）**：

| 结果 | 条件 | 动作 |
|------|------|------|
| 通过 | n≥80 且方向准确率 ≥60%（单尾 p<0.05） | 进入 §1 剩余 P0 + §2 模块拆分 + §5 任务 A |
| 边缘 | 55%~60% | 样本续到 n=160 复判一次（160 时 55% 即显著） |
| 淘汰 | n≥80 且 <55%，或 FLAT 率 >60% | 停止。结论：LLM 无行情判断能力，关闭该方向，仅保留 LLM 做研究辅助 |

**纪律**：摸底数据段用后即焚；任何 prompt 修改后必须换新的数据段重测（宪法第 8 条边界）。

**执行顺序（V1.2 修订）**：
```
Phase 0  MVP 引擎 + 能力摸底（1-2 天）      ← 当前
Phase 1  能力通过后：剩余 P0 修复 + 模块拆分 + 任务 A 统计
Phase 2  Shadow 双账本 + 随机基线（≥6 周）
Phase 3  实盘准入评估（§6 通过线）
```

---

## 6. 任务 B：Shadow 并行验证（含随机基线）

**双账本并行，最少 6 周，期间禁止实盘接入：**

1. **LLM 账本**：Shadow 模式消费 MiMo 信号，完整记录每笔模拟成交
2. **随机基线账本**：同频率、同标的池、同风控参数，方向随机（固定 seed），作为 LLM 信息含量对照。**LLM 账本必须打败随机基线，否则 LLM 没有提供任何信息**

**评估标准（写死，到期执行）：**

| 指标 | 通过线 |
|------|--------|
| 样本量 | LLM 账本 ≥ 40 笔信号 |
| 扣费后期望 | LLM 账本 > 0 |
| 对照 | LLM 账本期望 > 随机基线期望，且差值 95% CI 不含 0 |
| 回撤 | LLM 账本最大回撤 ≤ 账户 15% |

**放弃标准**：6 周或 40 笔后未达通过线 → 冻结该方向，回归"LLM 仅做研究辅助"，不做第三次 prompt 迭代重启（宪法第 9 条）。

---

## 7. 成本预算

- 每次调用成本 = token 数 × 单价，随决策落库
- Dashboard 日报增加：当日/当月 LLM 成本、调用次数、平均 latency
- 硬顶：月 LLM 成本 ≤ 账户净值 1%，超限自动降频（Guardian 从 5m 降到 15m）并告警

---

## 7.5 模型升级阶梯（V1.3 新增）

**原则**：框架是资产，模型是可替换耗材。复利的本体是考试体系 + 框架，模型进步的红利通过"重考晋升"自动捕获，系统代码零改动。`llm_client.py` 多前缀设计使换模型 = 改 `.env` 环境变量；但**任何新模型（含同名模型的新版本，如 v2.5 → v3）必须重走资格赛，禁止直接顶替在役模型**（宪法第 9 条：上线标准事先写死）。

**触发器（满足其一才允许启动升级评估）**：

| # | 触发条件 | 说明 |
|---|---------|------|
| 1 | 财务解锁 | 滚动 90 天累计净利润 ≥ 12 × 当期月度 LLM 成本（"一年模型费已赚回"）且账户净值创新高 |
| 2 | 在役模型退化 | 实盘或 shadow 滚动 4 周方向准确率 < 50%，或显著劣于随机基线 |
| 3 | 供给断供 | API 停服 / 配额耗尽不可恢复 |

**资格赛（预注册重考，与 Phase 0 同纪律）**：
- 复用冻结考卷（热门池 forced-choice + 事件配对考卷），**考卷一字不改**（改考卷 = 给新模型开卷考试）
- 数据段取新模型知识截止 D0' 之后的盲区，且与旧模型已用数据段不重叠
- 通过线不低于在役模型同期成绩：24H 方向准确率 ≥ 58% 且单尾 p<0.05；Guardian 线在用时事件考卷 delta ≥ +8pp 且 NEWS ≥ 60%
- 失败 → 该模型 6 个月内不得重考同一考卷（防刷题）

**并行赛马（≥2 周 shadow 双账本）**：新旧模型同标的池、同风控并行。新模型扣费期望 > 旧模型且差值 95% CI 不含 0 才准切换；平手留任旧模型（举证责任永远在新模型一方）。

**切换与回滚**：
- 切换后 4 周观察期，仓位映射降一档起步
- 观察期内方向准确率 < 50% 或触发风控熔断 → `.env` 切回旧模型；`model_version` 全量落库，切换时间与资格赛报告编号一一对应，可追溯

**成本联动**：升级不改变 §7 月成本硬顶（净值 1%）。预算档位随复利解锁——净利润/月成本 ≥ 12 → 中档价位（输入 ≤ $5/M）；≥ 36 → 旗舰档（输入 ≤ $15/M）；比率回撤则预算同步降档。

---

## 8. 验收清单（验收 agent 将逐项检查）

**代码级：**
- [ ] HOLD 四态语义贯通：单测 mock LLM 返回 HOLD，断言不产生任何下单 intent
- [ ] FLAT 语义：mock 返回 FLAT 且有持仓时，产生平仓信号并经过 risk.approve
- [ ] 单测：llm_features 纯函数，给定固定 DataFrame 输出确定性 dict
- [ ] 单测：JSON 解析失败 → NO_ACTION，不抛异常不重试超过 2 次
- [ ] temperature==0、model 版本号落库、prompt hash 落库
- [ ] 全文件无裸 sqlite3.connect，全部走 get_connection
- [ ] prompt 正文不在 Python 代码字符串里，从 prompts/ 加载
- [ ] OI 输入仅水平指标，无 oi_chg 类字段
- [ ] mimo_engine / llm_guardian 无直接 httpx 调用，全部经 llm_client

**数据级：**
- [ ] llm_guardian_decisions 表存在且 schema 与 §4 一致
- [ ] 任意一次巡检后，表中可查到对应记录（含 executed_action）
- [ ] build_context 产出的 JSON 含 recent_decisions（≥1 条历史时）
- [ ] 美股代币标的：上下文含 session 字段 + underlying_price/premium_pct（V1.1）；行情缺失时正确降级为 `underlying_data: MISSING`
- [ ] 美股代币处于 US_CLOSED 时段：Guardian 写入 SKIPPED_OFFHOURS 且无 LLM API 调用发生（单测 mock 验证）

**任务级：**
- [ ] 任务 A 报告产出：early_exit_study 结论明确（哪个阈值占优 / 全部不占优）
- [ ] Shadow 双账本运行 ≥72h 无异常退出，日报可见两条账本曲线
- [ ] 随机基线 seed 固定且落库可复现
- [ ] 模型升级留痕：每次切换在役模型时，llm_decisions.model_version 无断档，切换日期与对应资格赛报告编号一一对应（§7.5）

---

## 9. 明确禁止事项（执行 agent 不得做）

1. 禁止构建"历史点位盲测下注 → 复盘 → 提炼规则 → 注入下一轮"的训练闭环
2. 禁止根据任何历史回测表现修改 prompt 措辞（宪法第 7、8 条）
3. 禁止让 LLM 输出直接驱动下单、改杠杆、改仓位大小
4. 禁止撤除交易所侧 STOP_MARKET 条件单
5. 禁止把 mimo_experience_memory.json 描述或包装为"训练成果"，它是未验证的参考笔记
6. 禁止在统计（§5）出结论前给 Guardian 任何执行性输出权限
