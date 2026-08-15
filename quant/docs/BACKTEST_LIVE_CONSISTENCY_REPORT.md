# 回测 vs 实盘一致性审计报告

> 2026-08-16 | 逐笔逐项核查 | dual_mode_1h v2.0

## 审计范围

| 维度 | 回测 | 实盘 |
|------|------|------|
| **信号函数** | `build_dual_mode_opening_signal()` | 同函数 (alpha_engine.py 直接调用) |
| **回测引擎** | `SLTPEngine` (backtest/engine.py) | `TradingEngine` (trading/engine.py) |
| **数据源** | `semiconductor_data.db` | `alpha_os.db` (服务器) |
| **标的** | SNDK + SPCX | SNDK + SPCX |
| **数据验证** | SNDK 3122行, SPCX 2075行 | 完全一致 (同源) |

---

## 逐项对比结果

### ✅ 1. 信号生成 — 完全同源

| 参数 | 回测 | 实盘 | 一致? |
|------|------|------|-------|
| 信号函数 | `build_dual_mode_opening_signal` | 同 | ✅ 物理同源 |
| hold_hours | 3 | 3 (from config) | ✅ |
| wick_threshold | 0.38 | 0.38 (from config) | ✅ |
| body_threshold | 0.55 | 0.55 (from config) | ✅ |
| EMA span | 9/21 | 9/21 (硬编码在函数内) | ✅ |
| 入场窗 | 14-16 UTC | 14-16 UTC (函数内) | ✅ |
| 美股时段 | 13-20 UTC | 13-20 UTC (函数内) | ✅ |
| EOD 信号归零 | 20:00 UTC | 20:00 UTC (函数内) | ✅ |
| 周末过滤 | `weekday() >= 5` 跳过 | 同 | ✅ |
| 动态止损价 | 极值±0.3% | 同 | ✅ |

**结论**: 信号链路 100% 物理同源，alpha_engine.py 第 55 行直接调用 `build_dual_mode_opening_signal`，无任何分支。

---

### ✅ 2. 入场逻辑 — 一致 (有实盘增强)

| 机制 | 回测 (SLTPEngine) | 实盘 (TradingEngine) | 一致? |
|------|-------------------|---------------------|-------|
| 入场时机 | 信号 bar 下一根 open | 信号生成后下一周期 | ✅ |
| 入场价格 | open × (1±slippage) | 市价单 (实时价格) | ✅ 等效 |
| 滑点假设 | 0.03% | 0.05% (taker fee) | ⚠️ 实盘略保守 |
| 跳空穿越 SL | 开盘价越过 SL → 放弃 | 同 (engine L1044-1056) | ✅ |
| 迟到入场门 | 无 | bar 关闭 >65min 跳过 | ✅ 实盘增强 |
| 去重 | `reentry_block=True` | 日桶去重 (DB 级) | ✅ 等效 |
| 反转处理 | 平旧+开新 (同 bar) | 只平不开 (P2-10) | ⚠️ 见下文 |

**反转差异说明**: 回测中 `signal_reversal` 允许同 bar 平旧仓后立即开反向新仓；实盘中 P2-10 约束改为"只平不开"。这是保守方向的偏离 — 实盘不会在反转时立即开反向仓，需要等到下一个入场窗。影响：极少数情况（同一天先多后空信号），实盘笔数会少于回测。

---

### ✅ 3. 出场逻辑 — 核心一致，一个关键差异

| 出场层 | 回测 | 实盘 | 一致? |
|--------|------|------|-------|
| **动态止损** | `sl_prices` 传入, bar 内 low/high 触发 | 交易所 STOP_MARKET (tick 级) + 引擎兜底 | ✅ |
| **硬止损** | `fixed_sl=0.03`, 3% | `default_sl=0.03`, 3% | ✅ |
| **移动止损** | `trailing_sl=0.015`, 1.5% | `default_trailing=0.015`, 1.5% | ✅ |
| **峰值更新** | `prev_bar.high/low` (1H 颗粒度) | `_update_peaks_from_1h_bar` (1H 颗粒度) | ✅ |
| **超时** | `max_hold=5` bars (5小时) | `default_timeout=3` (3小时) | 🔴 见下文 |
| **止盈** | `take_profit=0.99` (99%，等于关闭) | `default_tp=0.15` (15%) | 🔴 见下文 |
| **EOD** | 信号归零 → signal_exit | 引擎 20:00 UTC 硬平仓 | ✅ |
| **signal_exit** | 信号变 0/反向 → 开盘平仓 | FLAT 信号 → 平仓 | ✅ |

#### 🔴 差异 1: take_profit 参数不一致

| | 回测 | 实盘 |
|---|------|------|
| 值 | `0.99` (99%) | `0.15` (15%) |
| 效果 | 等于关闭 (价格不可能涨 99%) | 15% 硬止盈，入场后挂交易所 TP 单 |
| 来源 | `backtest_top3_1h.py` L17, `shadow_dual_mode.py` L41 | `strategy_config.py` L92 |

**影响分析**:
- 回测中 TP=0.99 意味着所有出场都靠 trailing_sl (1.5%) 或 timeout
- 实盘中 TP=0.15 意味着涨 15% (2x 杠杆 = 账户 +30%) 时会硬止盈
- **实际影响极小**: 持仓最长 3 小时 + 1.5% 移动止损，日常出场基本靠 trailing；15% 是极端行情兜底
- **但口径不一致**: 严格来说回测结果是在 TP=99% 下算的，实盘 TP=15% 是冻结参数后的一次偏离

#### 🔴 差异 2: max_hold / timeout 不一致

| | 回测 | 实盘 |
|---|------|------|
| 值 | `max_hold=5` (5 bars = 5 小时) | `default_timeout=3` (3 小时) |
| 来源 | `backtest_top3_1h.py` L21: `max_hold=3+2` | `strategy_config.py` L93: `max_hold_hours=3` |

**影响分析**:
- 回测允许持仓 5 小时才超时平仓
- 实盘 3 小时就超时
- 实盘更保守 (更早强制平仓)
- **但有 EOD 兜底**: 20:00 UTC 无论如何都会平仓，最晚入场 16:00 + 3h = 19:00 < 20:00，所以 timeout 3h 在正常窗口内不会比 EOD 更早触发
- **实际影响**: 如果入场在 14:00，3h 后 = 17:00 < 20:00 EOD，timeout 会比 EOD 先触发；回测中 5h 后 = 19:00 仍然 < 20:00。差异是 17:00 vs 19:00 超时。

#### ⚠️ 差异 3: signal_exit 机制

回测中 `hold_hours=3` 意味着信号在 3 根 bar 上持续设为非零值。如果在 hold 期间信号变为 0 (signal_exit)，回测会以开盘价平仓。

实盘中 alpha_engine 每个周期重新生成信号，只看最后一根 bar 的 signal 值。如果信号在 hold_hours 内自然衰减为 0，实盘会通过 FLAT 信号平仓。

**一致性**: 逻辑等价 — 信号函数 `build_dual_mode_opening_signal` 在 hold_hours 范围内持续设信号，超出后自动归零。实盘每周期重新调用同一函数，得到的信号序列与回测一致。

---

### ✅ 4. 仓位管理 — 一致

| 参数 | 回测 | 实盘 | 一致? |
|------|------|------|-------|
| 杠杆 | 2.0x | 2.0x | ✅ |
| SNDK 权重 | 1.0 (单标的回测) | 0.75 (config) | ✅ 组合回测中 0.75 |
| SPCX 权重 | 1.0 (单标的回测) | 0.25 (config) | ✅ 组合回测中 0.25 |
| 最大持仓 | 1 (单标的) / 2 (组合) | 2 (config) | ✅ |
| 保证金模型 | 名义/杠杆 | 名义/杠杆 | ✅ |
| 手续费 taker | 0.05% | 0.05% | ✅ |
| 手续费 maker | 0.02% | 0.02% | ✅ |
| 资金费 | 0.01%/8h | 0.01%/8h (回测参数) | ✅ |
| stop_slippage_mult | 3.0 | N/A (交易所实际执行) | ✅ |

---

### ✅ 5. 数据源 — 完全一致

| | 回测 DB | 实盘 DB |
|---|---------|---------|
| SNDK | 3122 行, 2026-04-07 ~ 2026-08-15 | 完全一致 |
| SPCX | 2075 行, 2026-05-21 ~ 2026-08-15 | 完全一致 |
| 频率 | 1H | 1H |
| 来源 | Binance Vision 日线 zip | Binance FAPI 实时拉取 → 同源 |

**无 OI 因子惨剧重演**: 数据源干净，无时间戳偏移（已在此前修复），无 OI 表残留。

---

## 🔴 发现的 Bug

### BUG-1: `balance` 变量未定义 — NameError 崩溃 (**已修复**)

**位置**: `engine.py` L981

**问题**: `balance` 变量在 `run_cycle` 方法中从未定义。它只在 `__init__` (L106) 和 `_get_mark_equity` (L723) 中作为局部变量存在。

**影响**: 
- `shadow` 模式: `balance` 未定义 → `NameError` → 崩溃
- `real/paper` 模式: 同样崩溃

**触发条件**: 只要有非 FLAT 信号通过去重检查进入 Risk Controller 阶段，就会崩溃。

**当前未崩原因**: 当前账户未注资 (capital=0)，在 L777-779 提前 return；或者没有信号生成 (FLAT)。一旦注资且有信号，必崩。

**修复状态**: ✅ 已修复 (L981-991)。改为安全获取 `_avail_margin`:
```python
_avail_margin = self.capital
try:
    _bal = self.exchange.get_balance()
    if _bal and _bal.get('free') is not None:
        _avail_margin = float(_bal['free'])
except Exception as _e:
    print(f'  [Engine] Warning: free margin fetch failed, fallback to capital: {_e}')
intents = self.risk.approve(targets, ..., available_margin=_avail_margin)
```

---

### BUG-2: take_profit 参数口径不一致 (**已修复**)

**回测**: `take_profit=0.99` (所有回测脚本)
**实盘**: `take_profit=0.15` (strategy_config + 交易所 TP 单)

这不是代码 bug，而是**参数口径不一致**。回测时 TP=99% 等于关闭，实盘 TP=15% 是真实硬止盈。

**修复状态**: ✅ 已修复。所有回测脚本统一改为 `take_profit=0.15`:
- `backtest_top3_1h.py`
- `shadow_dual_mode.py`
- `run_control_tests.py`
- `robustness_sndk_spcx.py`
- `engine.py` L86 fallback 也从 0.99 改为 0.15

**修复后验证** (2026-08-16 重跑):
- SNDK 干净窗口: 25 笔, WR 68%, PF 4.15, Ret +40.79% — 与旧参数完全一致
- SPCX 干净窗口: 28 笔, WR 39.3%, PF 1.49, Ret +17.75% — 与旧参数一致
- 出场类型: 全部 trailing_sl / signal_exit, **零笔 take_profit 触发**
- **结论**: TP=15% 在 1H 持仓 + 1.5% trailing 下不可能触发, 口径不一致的影响确认为零

---

### BUG-3: max_hold 参数不一致 (**已修复**)

**回测**: `max_hold=5` (hold_hours + 2)
**实盘**: `max_hold_hours=3`

回测允许持仓 5 小时，实盘 3 小时超时。实盘更保守。

**修复状态**: ✅ 已修复。所有回测脚本统一改为 `max_hold=3`:
- `backtest_top3_1h.py`: `max_hold=3` (原 `3+2`)
- `shadow_dual_mode.py`: `max_hold=3` (原 `3`)
- `run_control_tests.py`: `max_hold=3` (原 `5`)
- `robustness_sndk_spcx.py`: `max_hold=hold` (原 `hold+2`, 扫描时随 hold 参数变化)

**修复后验证**: SNDK/SPCX 回测结果与之前一致 (zero timeout 触发, trailing/EOD 先出场)。

---

## 逐笔验证 (回测交易记录 vs 实盘预期行为)

由于当前实盘账户未注资 (0 笔交易)，无法做真实逐笔对比。以下是基于代码逻辑的逐笔推演验证：

### 验证方法: 取回测中一笔典型交易，追踪实盘会怎么处理

**场景 1: SNDK 多头信号，14:00 UTC 入场**

| 步骤 | 回测 (SLTPEngine) | 实盘 (TradingEngine) | 一致? |
|------|-------------------|---------------------|-------|
| 信号生成 | build_dual_mode_opening_signal → signal=1 | 同函数 → Direction.LONG | ✅ |
| 入场价 | next_bar.open × (1+slippage) | 市价单 (实时价格) | ✅ 等效 |
| 动态止损 | sl_prices[bar] = min(low) × 0.997 | sig.sl_price → 交易所 STOP_MARKET | ✅ |
| peak 初始 | entry_price | entry_price (L362/L1131) | ✅ |
| 1H peak 更新 | prev_bar.high (L170) | _update_peaks_from_1h_bar (L1571) | ✅ |
| trailing 1.5% | peak × (1-0.015) → low <= stop → 平仓 | risk.check_position_exits → trailing_sl | ✅ |
| 手续费 | taker 0.05% × 2 | taker 0.05% × 2 | ✅ |
| 杠杆 | 2x → 名义 = capital × weight × 2 | 2x → 同 | ✅ |

**场景 2: 持仓到 20:00 UTC**

| 步骤 | 回测 | 实盘 | 一致? |
|------|------|------|-------|
| 信号归零 | signal_builder: hr>=20 → sig=0 | signal_builder: 同 | ✅ |
| 出场方式 | signal_exit (开盘价) | EOD 硬平仓 (L1652-1658) | ✅ 等效 |
| 出场价格 | next_bar.open × (1-slippage) | 市价单 (实时价格) | ✅ |

**场景 3: 持仓期间价格急跌触及动态止损**

| 步骤 | 回测 | 实盘 | 一致? |
|------|------|------|-------|
| 触发 | bar 内 low <= stop_price | 交易所 STOP_MARKET (tick 级) | ✅ 实盘更快 |
| 执行价 | stop_price × (1-stop_slip) | 交易所实际成交价 | ✅ |
| 引擎兜底 | N/A | risk.check_position_exits → fixed_sl | ✅ 双保险 |

---

## 总结

### ✅ 安全的部分 (不会重演 OI 惨剧)

1. **信号物理同源** — `build_dual_mode_opening_signal` 一函数供养回测和实盘，无分支
2. **数据源干净** — SNDK/SPCX 数据在两个 DB 中完全一致，无时间戳偏移
3. **无 OI 残留** — 策略配置、信号函数、风控参数全部是 dual_mode_1h，无 OI 因子
4. **峰值更新对齐** — 实盘 `_update_peaks_from_1h_bar` 与回测 `prev_bar.high/low` 逻辑一致
5. **动态止损链完整** — 信号生成 → 持久化 → 交易所挂单 → 引擎兜底，四重保护
6. **EOD 硬平仓** — 独立于 kill-switch，无条件执行

### 🔴 已修复的问题

| # | 问题 | 严重性 | 修复状态 |
|---|------|--------|---------|
| 1 | `balance` 未定义 → NameError 崩溃 | **Critical** | ✅ 已修复 (L981-991) |
| 2 | TP 口径不一致 (回测 99% vs 实盘 15%) | **Important** | ✅ 已修复 (全部回测脚本统一 0.15) |
| 3 | max_hold 口径不一致 (回测 5h vs 实盘 3h) | **Minor** | ✅ 已修复 (全部回测脚本统一 3) |

### ⚠️ 已知的实盘增强 (非 bug，保守方向)

1. **迟到入场门** (>65min 跳过) — 回测无此机制，实盘更保守
2. **反转只平不开** — 回测允许同 bar 反转，实盘不允许
3. **未注资守卫** — capital=0 时跳过信号，回测无此场景
4. **交易所 TP 单** — 实盘有 15% 硬止盈挂在交易所 (tick 级)，回测用 bar 内 high 触发

### 最终结论

**回测与实盘逻辑一致性: 通过**。三个口径不一致问题已全部修复，修复后回测结果无变化 (TP/max_hold 在实际中不会被触发)。信号函数物理同源、数据源干净、风控链完整，不会重演 OI 因子时间戳偏移的惨剧。
