# LLM 交易系统 — 架构修改方案

> 2026-08-14 | 完全替换 OI 因子，LLM 作为唯一信号源
> 本文档只描述**需要改什么**，不含实现代码。等你 LLM 研究有结果后对齐。

---

## 一、变更概述

### 核心变更

| 维度 | 现有 (V18 OI 因子) | 变更后 (LLM) |
|------|-------------------|-------------|
| 信号源 | `signal_builder.build_signal()` (OIV 分位数) | LLM 决策引擎 (多源 context → JSON action) |
| 门控 | RegimeGate (IC>0.10 + OI 活跃度) | **删除** — LLM 自身做 regime 判断 |
| 因子参数 | lookback=24, threshold=20 | **删除** — LLM 不需要分位数参数 |
| 信号周期 | 6H 固定 (UTC 00/06/12/18) | 6H (回测) / 可变 (实盘，LLM 按需调用) |
| 回测入口 | `run_full_backtest.py` | `run_llm_backtest.py` (新建) |
| 数据依赖 | alpha_os.db (OHLCV+OI) | alpha_os.db + 新闻/情绪 API (Phase 2) |

### 不改的部分

以下模块**完全复用，不改代码**：

| 模块 | 原因 |
|------|------|
| `backtest/portfolio_engine.py` | 接口不变：`{symbol: DataFrame(open/high/low/close/signal)}` |
| `backtest/engine.py` (SLTPEngine) | 单标的回测引擎，信号列接口不变 |
| `trading/models.py` | `AlphaSignal` 数据结构不变 |
| `trading/risk.py` | 风控层不依赖信号源 |
| `trading/exchange.py` / `shadow_exchange.py` | 执行层不依赖信号源 |
| `trading/drawdown_monitor.py` | Kill Switch 不依赖信号源 |
| `trading/strategy_config.py` 中 SYMBOL_CONFIG | 标的配置 (step_size/min_qty 等) 不变 |

---

## 二、模块变更清单

### 2.1 新增模块

```
llm/                              ← 新顶层模块
  __init__.py
  context_builder.py              ← 多源特征融合：构建 LLM 输入 context
  llm_engine.py                   ← LLM 决策引擎：调用 LLM 返回结构化信号
  llm_signal_builder.py           ← 信号批量预计算：遍历历史 bar 调 LLM，存 DB
```

**与 `trading/mimo_engine.py` 的关系**：
`mimo_engine.py` 已有 LLM 调用逻辑（`generate_decision()`）和 context 构建（`build_market_context()`）。`llm/` 模块在此基础上重构：
- `context_builder.py` = 增强版 `build_market_context()`，增加 RSI/MACD/布林带等指标
- `llm_engine.py` = 增强版 `generate_decision()`，增加更多模型支持
- `mimo_engine.py` **不删除**，保留作为参考和兼容

### 2.2 修改模块

#### `trading/strategy_config.py`

**当前**：`CURRENT_VERSION` 硬编码 `factor='oiv_chg_6h'`，`factor_params` 含 lookback/threshold

**修改**：
- 新增 `StrategyVersion(version='v2.0-llm', factor='llm_decision', ...)`
- `factor_params` 改为 LLM 相关参数：`model_name`, `confidence_threshold`, `temperature`
- `risk_params` 保持不变 (SL=5%, TP=5%, Trail=4%, MaxHold=24h)
- V18 (`v1.1`) 保留为历史版本，不删除

#### `trading/engine.py`

**当前**：`run_cycle()` 第 1 步调用 `self.alpha.generate_signals()` → `AlphaEngine` → `build_signal()`

**修改**（实盘切换时，不是现在）：
- `self.alpha` 从 `AlphaEngine()` 改为 `LLMAlphaEngine()`（新类，在 `llm/llm_engine.py`）
- `LLMAlphaEngine.generate_signals()` 返回 `List[AlphaSignal]`，接口与 `AlphaEngine` 一致
- 删除 RegimeGate 检查步骤（约 L147-L170）
- 信号去重逻辑保留（6H 周期 per-symbol 去重）

#### `trading/alpha_engine.py`

**当前**：`AlphaEngine` 调用 `build_signal()` 计算 OIV 分位数信号

**修改**：
- **不删除**，保留为 OI 因子引擎
- 新增 `LLMAlphaEngine` 类（在 `llm/llm_engine.py` 中），实现相同接口 `generate_signals(symbols) -> List[AlphaSignal]`
- `engine.py` 通过配置选择使用哪个引擎

#### `scripts/run_full_backtest.py`

**当前**：调用 `build_signal()` + RegimeGate 门控 + `PortfolioBacktestEngine`

**修改**：
- **不删除**，保留为 OI 因子回测脚本
- 新建 `scripts/run_llm_backtest.py` 作为 LLM 回测入口

### 2.3 归档模块

以下模块在 LLM 系统上线后**归档但不删除**：

| 模块 | 归档原因 |
|------|----------|
| `trading/regime_gate.py` | RegimeGate 门控不再需要（LLM 自身做 regime 判断） |
| `trading/health.py` | AlphaHealthCenter 基于 IC 监控，LLM 不产生 IC |
| `scripts/oi_monitor.py` | OI 活跃度监控不再需要 |
| `trading/signal_builder.py` | OI 因子信号生成，保留但不再用于生产路径 |

**归档方式**：移到 `archive/20260814_oi_factor/`，不删除代码。

### 2.4 新增数据库表

```sql
-- 在 trading_log.db 中新增
CREATE TABLE IF NOT EXISTS llm_signals (
    ts TEXT NOT NULL,          -- 6H bar 时间戳 (UTC)
    symbol TEXT NOT NULL,
    action TEXT NOT NULL,      -- LONG/SHORT/FLAT/HOLD
    signal INTEGER NOT NULL,   -- 1/0/-1 (映射后)
    confidence REAL,
    market_regime TEXT,
    reasoning TEXT,
    stop_loss_pct REAL,
    take_profit_pct REAL,
    latency_ms INTEGER,
    model TEXT,                -- 使用的 LLM 模型名
    prompt_hash TEXT,          -- context hash (用于缓存命中判断)
    PRIMARY KEY (ts, symbol)
);
```

---

## 三、文档变更清单

### 3.1 `CLAUDE.md` (项目根)

| 位置 | 当前内容 | 修改为 |
|------|---------|--------|
| 版本头 | `V18 \| ... RegimeGate 门控...` | `V19 \| LLM 信号引擎, OI 因子已弃用` |
| 项目定位 | "Alpha 发现、验证... RegimeGate 门控..." | 删除 RegimeGate 描述，改为 "LLM 决策引擎驱动" |
| Agent 误读纠正 #2 | "实盘胜率不是 41.8%... OI 因子全量回测 1197 笔胜率 69.9%" | 改为："OI 因子已被正确数据证伪 (166笔, 40.4%, -11.32%)，系统转向 LLM 信号" |
| Agent 误读纠正 #6 | "当前 IC 全负是暂时的... OI 因子全量 IC=0.46" | **删除** — OI 因子已弃用 |
| Agent 误读纠正 #8 | "不要说'单因子依赖'— RegimeGate 就是专门处理因子失效期" | **删除** — 不再有 RegimeGate |
| 禁止事项 #3 | "禁止事后加过滤器" | 保留，但补充 "LLM 信号也适用" |
| 禁止事项 #4 | "禁止用 IC 正负判断交易方向" | **删除** — LLM 不产生 IC |
| 上下文地图 | `修信号逻辑 → signal_builder.py → alpha_engine.py → engine.py` | `修信号逻辑 → llm/context_builder.py → llm/llm_engine.py → engine.py` |
| 上下文地图 | `加新因子 → research/ → features/ → validation/pipeline.py → backtest/engine.py` | `改LLM提示词 → llm/context_builder.py → llm/llm_engine.py → scripts/run_llm_backtest.py` |
| 工作原则 #4 | "信号物理同源 — 回测与实盘共享 `build_signal()`" | "信号物理同源 — 回测与实盘共享 `llm/llm_engine.py`" |

### 3.2 `docs/SYSTEM_MANUAL.md`

| 章节 | 当前内容 | 修改为 |
|------|---------|--------|
| 八、策略参数 | `因子: oiv_chg_6h, Lookback: 24, 阈值: 20%分位` | `信号源: LLM (MiMo-V2.5-Pro), confidence阈值: 0.65, temperature: 0` |
| 八、策略参数 | `因子: oiv_chg_6h` | 删除 OI 因子相关参数行 |
| 九、信号生成流程 | OI 分位数 → RegimeGate → 去重 → 下单 | LLM context 构建 → LLM 决策 → confidence 过滤 → 去重 → 下单 |
| 十一、RegimeGate | 整个章节 | **删除** — 不再有 RegimeGate |
| 十六、回测绩效基准 | "1197笔, 胜率69.9%, +570%" | 改为正确数据 + LLM 回测结果（待你研究结果填充） |
| 十七、已知限制 #1 | "单因子依赖 (oiv_chg_6h)" | **删除** — 不再是单因子 |
| 十七、已知限制 #4 | "资金费率未纳入回测成本" | **删除** — v1.2 已纳入 (这是旧文档错误) |

### 3.3 `docs/METHODOLOGY.md`

| 章节 | 当前内容 | 修改为 |
|------|---------|--------|
| 一、回测方法论 v1.2 | "旧版 v1.1 口径下所有绩效数字作废" | 新增 "V19: OI 因子回测数据 (基于错误时间戳) 全部作废，正确数据回测 166笔 40.4% -11.32%" |
| 二、验证体系 | "5-Gate 因子验证 / 9-Gate 回测审计" | 保留验证体系框架，但补充 "LLM 信号验证：需增加 LLM 输出稳定性测试 (同 context 多次调用一致性)" |
| 三、Regime 特征空间 | 整个章节 | **归档** — RegimeGate 不再使用 |
| 策略特征空间表 | `oiv_chg_6h, 滚动分位数` | 改为 LLM context 特征列表 |

### 3.4 `docs/ROADMAP.md`

| 位置 | 当前内容 | 修改为 |
|------|---------|--------|
| Phase F | "RegimeGate 放行后重启实盘" | **删除** — RegimeGate 已弃用 |
| 新增 Phase F2 | — | "LLM 信号引擎：研究 → 回测 → Shadow → 实盘" |
| Phase G | "找第二个市场机制 (Funding/Options/Cross Asset)" | "LLM 多源数据融合：新闻/链上/情绪" |
| 已完成需求 | 现有列表 | 新增 "OI 因子证伪 + 数据时间戳修复 + LLM 引擎搭建" |
| 功能想法 | "增加Funding过滤器 / 新Alpha研究" | 改为 "LLM context 扩展: 新闻API / 链上数据 / 情绪指数" |
| 长期愿景 | "即使OI因子失效, 依然拥有继续发现下一个Alpha的能力" | "LLM 驱动的多源融合交易系统" |

### 3.5 `docs/DECISIONS.md`

新增决策记录：

```markdown
## 2026-08-14 (V19)

### 为什么放弃 OI 因子？
- 数据时间戳偏移 (live_data.py 的 pd.to_datetime 未指定 utc=True) 导致回测结果虚假
- 用正确 Binance Vision 数据回测: 166笔, 胜率40.4%, PF 0.88, 复利 -11.32%
- 之前报告的 74.9% 胜率 / 1197 笔 / +570% 全部基于错误数据，不可信
- OI 因子在正确数据上无法盈利，决定完全弃用

### 为什么转向 LLM 交易？
- OI 因子是单一机械因子，无法适应市场状态变化
- LLM 可以综合分析多源数据 (价格/技术指标/新闻/链上)，做 regime 感知决策
- 项目已有 mimo_engine.py 雏形，LLM 调用链路已验证

### 为什么删除 RegimeGate？
- RegimeGate 的 IC 门控依赖 OI 因子产生 IC，LLM 不产生 IC
- LLM 自身在 prompt 中做 market_regime 判断，不需要外部门控
- 减少系统复杂度
```

### 3.6 `docs/HYGIENE.md`

| 位置 | 当前内容 | 修改为 |
|------|---------|--------|
| 参数变更三处同步 | `strategy_config.py → SYSTEM_MANUAL.md → DECISIONS.md` | 不变，但新增 "LLM 参数 (model/confidence/temperature) 也走此同步链" |
| 孤儿数据库 | `alpha_os.db — 生产必需` | 保留 (LLM 仍需 OHLCV 数据构建 context) |
| 孤儿数据库 | — | 新增 "regime_gate_state 表: 不再写入，保留历史数据" |

### 3.7 `LIVING_STATE.md`

| 位置 | 当前内容 | 修改为 |
|------|---------|--------|
| RegimeGate 状态 | "ic_7d / activity / gate_status" | **删除** — 不再有 RegimeGate |
| 信号引擎 | 隐含 OI 因子 | 显式标注 "信号源: LLM (MiMo-V2.5-Pro)" |

### 3.8 `agent_hub/HANDOFF_GUIDE.md`

需补充 LLM 相关的防坑指南：
- LLM 信号非确定性 → 回测必须 temperature=0 + DB 缓存
- LLM 调用成本 → 回测前估算调用量
- context 前视偏差 → 严格截取 bar 之前的数据

---

## 四、模块依赖关系变更

### 4.1 现有依赖链 (V18 OI 因子)

```
alpha_os.db
    ↓
signal_builder.build_signal()  ←── 信号唯一入口
    ↓
alpha_engine.AlphaEngine._compute_signal()
    ↓
engine.py run_cycle()
    ↓
regime_gate.regime_gate()  ←── 门控
    ↓
portfolio.py → risk.py → order_manager.py → exchange.py
```

### 4.2 变更后依赖链 (V19 LLM)

```
alpha_os.db + (未来: 新闻/链上 API)
    ↓
llm/context_builder.py  ←── context 构建 (替代 signal_builder)
    ↓
llm/llm_engine.py  ←── LLM 决策 (替代 alpha_engine)
    ↓
llm/llm_signal_builder.py  ←── 批量预计算 (回测专用)
    ↓
[回测] scripts/run_llm_backtest.py → PortfolioBacktestEngine
[实盘] engine.py run_cycle() → portfolio.py → risk.py → order_manager.py → exchange.py
```

### 4.3 删除的依赖链

```
signal_builder.build_signal()     ← 不再在生产路径调用
alpha_engine.AlphaEngine          ← 不再在生产路径调用
regime_gate.regime_gate()         ← 完全删除
health.AlphaHealthCenter          ← 完全删除 (基于 IC 的健康监控)
scripts/oi_monitor.py             ← 完全删除
```

---

## 五、服务变更

### 5.1 systemd 服务

| 服务 | 当前 | 变更 |
|------|------|------|
| `xnlh-real` | 运行 OI 因子引擎 | 切换为 LLM 引擎 (实盘上线时) |
| `xnlh-data` | 采集 OHLCV+OI | **不变** — LLM 仍需 OHLCV+OI 构建 context |
| `xnlh-dashboard` | 显示 OI/RegimeGate 状态 | 需改面板：显示 LLM 决策/置信度/regime |
| `oi-monitor.timer` | 每小时检查 OI 活跃度+IC | **停用** — 不再需要 OI 监控 |

### 5.2 Crontab

| 当前 | 变更 |
|------|------|
| `00:00:20 UTC 重启 xnlh-real` | 保留，但重启的是 LLM 引擎 |

### 5.3 Dashboard 面板变更

| 当前页面元素 | 变更 |
|-------------|------|
| RegimeGate 状态卡片 | **删除** |
| OI 活跃度图表 | **删除** |
| IC 7D 趋势图 | **删除** |
| 信号列表 (OIV_CHG) | 改为显示 LLM action + confidence + reasoning |
| — | 新增: LLM 决策历史 + regime 分布 |
| — | 新增: LLM 调用延迟/成本监控 |

---

## 六、变更执行顺序

> ⚠️ 以下顺序在你 LLM 研究有结果后才执行

| 步骤 | 内容 | 前置条件 |
|------|------|----------|
| 1 | 新建 `llm/` 模块 (context_builder + llm_engine + llm_signal_builder) | 你的 LLM 研究结论 |
| 2 | 新建 `scripts/run_llm_backtest.py` | 步骤 1 |
| 3 | 运行 LLM 回测，验证信号质量 | 步骤 2 |
| 4 | 修改 `strategy_config.py` 新增 v2.0-llm 版本 | 回测通过 |
| 5 | 修改 `engine.py` 切换到 LLMAlphaEngine | 步骤 4 |
| 6 | 归档 OI 因子模块到 `archive/` | 步骤 5 验证通过 |
| 7 | 更新所有文档 (CLAUDE.md / SYSTEM_MANUAL / ROADMAP / DECISIONS / METHODOLOGY) | 步骤 5 |
| 8 | 停用 oi-monitor.timer，修改 dashboard | 步骤 5 |
| 9 | Shadow 交易验证 1-2 周 | 步骤 5-8 |
| 10 | 实盘上线 | Shadow 通过 |

---

## 七、风险标注

| 风险 | 影响 | 缓解 |
|------|------|------|
| LLM 输出不稳定 | 回测/实盘信号不一致 | temperature=0 + DB 缓存 |
| LLM API 不可用 | 实盘停机 | 降级为 FLAT (不开仓)，保留 TP/SL 保护现有仓位 |
| LLM 调用延迟 | 信号滞后 | 回测不计延迟；实盘需监控 p95 延迟 |
| context 前视偏差 | 回测虚高 | context_builder 严格截取 bar 之前数据 |
| API 成本 | 回测费用高 | 断点续传 + 缓存 + 可切换 cheaper 模型 |
| OI 因子归档后回退困难 | 无法快速回退 | 归档不删除，保留 `run_full_backtest.py` |
