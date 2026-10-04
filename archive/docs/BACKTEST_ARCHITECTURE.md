---
doc_id: ARC-001
title: XNLH 回测系统架构与无前视防线地图
type: method
status: active
owner: quant-team
created_utc: 2026-08-16T00:00:00Z
updated_utc: 2026-09-21T04:50:00Z
supersedes: null
related:
  - quant/docs/METHODOLOGY.md
---

# BACKTEST_ARCHITECTURE.md — 回测系统架构地图

> 最后更新: 2026-09-11 | 生产级 14 天全自动滚动回测 + Python vs Rust 物理同源双引擎体系  
> 维护纪律: **回测引擎的任何行为改动, 必须先跑 `code_check.py` 7/7 全绿 + `rolling_backtest.py` 基线 (+9.07%) 不漂移**

---

## 一、鸟瞰图 (5 个组件, 一条数据流)

```
                    ┌─────────────────────────────────────────────────┐
                    │  数据层                                          │
                    │  data/hyperliquid_1h.db (HL 全市场 1H K线,       │
                    │                          选股回测数据源 370 标的) │
                    │  data/alpha_os.db      (HIP-2 股票宇宙 + 引擎    │
                    │                          在线实时 K 线写入)      │
                    └──────────────────┬──────────────────────────────┘
                                       │ SQL 读出 DataFrame
                                       ▼
                    ┌─────────────────────────────────────────────────┐
                    │  信号层 (唯一事实源, 回测/实盘物理同源)            │
                    │  trading/signal_builder.py                      │
                    │  build_breakout_opening_signal(sym, df, ...)   │
                    │  → 返回 DataFrame: signal(-1/0/1) + sl_price    │
                    └──────────────────┬──────────────────────────────┘
                                       │ signal Series + sl_prices Series
                                       ▼
        ┌──────────────────────────────┴───────────────────────────────┐
        │                     引擎层 (backtest/ + quant-rs/)           │
        │                                                              │
        │  engine.py :: SLTPEngine          ← Python 单标的撮合引擎    │
        │    .run(df, signal, sl_prices) → (stats, trades, equity)     │
        │                                                              │
        │  quant-rs :: sltp-engine          ← 纯 Rust 撮合超算引擎     │
        │    (通过 PyO3 绑定提供 80x 吞吐加速，与 Python 逐比特同源)   │
        │                                                              │
        │  portfolio_engine.py :: PortfolioBacktestEngine               │
        │    .run({sym: df}) → 多标的组合模拟 (共享保证金+kill switch) │
        │                                                              │
        │  presets.py :: BREAKOUT_V20     ← v2.0 冻结参数唯一事实源   │
        │  (含 Plan C 1.5% 保本锁与 0.2% 缓冲，防震荡慢刀磨损防线)     │
        │                                                              │
        │  engine.py :: walk_forward       ← 滚动 OOS 验证框架         │
        │  engine.py :: check_signal_causality ← 前视探针              │
        └──────────────────────────────┬───────────────────────────────┘
                                       │ stats/trades/equity
                                       ▼
                    ┌─────────────────────────────────────────────────┐
                    │  生产级对账与全宇宙滚动回测                      │
                    │  rolling_backtest.py    ← 14天全自动无前视盲测   │
                    │  compare_trades.py      ← 实盘 vs 回测逐笔对账   │
                    │  compare_rust_py.py     ← Python vs Rust 物理对账│
                    │  code_check.py          ← 全系统 7 道门禁统一核验│
                    └─────────────────────────────────────────────────┘
```

## 二、"改哪查哪"表 (本文档的核心)

| 你想改什么 | 动这个文件 | 改完必须跑什么 |
|-----------|-----------|---------------|
| **信号逻辑** (wick/body/时间窗/模态) | `trading/signal_builder.py` | tests/ 全绿 + `check_signal_causality` PASS + backtest_top3 复核 |
| **出场规则** (SL/TP/trailing/超时) | `backtest/engine.py` Phase A 各节 **+** `trading/risk.py` (两边必须同步!) | tests/ + backtest_top3 数字对比 |
| **成本模型** (费率/滑点/资金费) | `backtest/presets.py` (v2.0 冻结值) | backtest_top3 复核 + shadow 回放 |
| **冻结参数** (0.38/0.55/3h/1.5%...) | `backtest/presets.py` + `trading/strategy_config.py` (回测/实盘两侧) | **108 组扫描 + 交叉验证 + shadow 全流程** (铁律) |
| **加新标的** | `trading/strategy_config.py` SYMBOL_CONFIG + 拉数据 | 先跑预测力审计 (scratch/audit_*.py) |
| **组合模拟** (权重/并发仓/kill switch) | `backtest/portfolio_engine.py` | tests/ + run_full_backtest.py |
| **撮合细节** (同bar出场/跳空/gap惩罚) | `backtest/engine.py` run() 主循环 | tests/ B 系列回归 |
| **统计口径** (Sharpe/MDD/PF) | `backtest/engine.py` `_calc_stats` | tests/ B7 系列 |
| **防前视/验证框架** | `backtest/engine.py` walk_forward + 探针 | tests/test_regime_no_lookahead |

## 三、引擎层接口契约

### SLTPEngine (单标的, 生产级)
```python
from backtest.engine import SLTPEngine
from backtest.presets import BREAKOUT_V20   # v2.0 冻结参数

engine = SLTPEngine(**BREAKOUT_V20)
stats, trades, equity = engine.run(
    df,                          # DataFrame: index=DatetimeIndex(UTC), open/high/low/close
    signal,                      # Series: -1/0/1, 与 df.index 对齐 (信号 bar 上的值)
    sl_prices=None,              # Series: 动态止损绝对价 (可选, breakout 必传)
    pos_weights=None,            # Series: 每仓位权重 (可选)
)
# stats: dict (AnnRet%/MDD%/Sharpe/Trades/WR%/PF/ExitTypes/discrepancy...)
# trades: list[dict] (entry/exit_idx, prices, exit_type, mae/mfe, capital_return)
# equity: pd.Series (逐 bar 盯市权益曲线)
```
**时序契约 (防前视的物理基础)**:
- `new_sig = signal.iloc[i-1]` — bar i 开盘执行的信号来自**上一根已闭合 bar**
- 入场: bar i 的 `open × (1±slippage)`
- trailing peak: 用 `i-1` 的 high/low 更新 (与实盘 1H bar 边界对齐)
- 同 bar SL/TP: 入场 bar 内 low/high 触及即出场 (带 gap 惩罚)

### PortfolioBacktestEngine (多标的组合)
```python
from backtest.portfolio_engine import PortfolioBacktestEngine
eng = PortfolioBacktestEngine(weights={'SNDK': 0.75, 'SPCX': 0.25}, **kwargs)
res = eng.run({'SNDK': df_sndk, 'SPCX': df_spcx'})  # 各 df 含 signal 列
# res: {'stats', 'trades', 'equity', 'kill_switch'}
```
与实盘的一致性: 共享保证金池 / max_positions / kill switch (10% MDD + 5% 日亏 + 冷却) /
STEP_SIZE 取整 — 全部与 trading/order_manager.py + drawdown_monitor.py 语义对齐。

### 验证工具
```python
from backtest.engine import walk_forward, check_signal_causality
check_signal_causality(signal_func, df)      # True=因果 (篡改尾部探针)
results, global_stats = walk_forward(df, signal_func, engine_params)
```

## 四、冻结参数单一事实源 (迭代3 建立)

**改参数只动 `backtest/presets.py` 一处** (回测侧) + `trading/strategy_config.py` (实盘侧)。
历史教训: 同一组参数曾在 4 个文件重复定义, TP 从 0.99→0.15 时只改了 2 处。

```python
# backtest/presets.py
BREAKOUT_V20 = dict(
    fixed_sl=0.03, trailing_sl=0.015, take_profit=0.08,
    pos_size=1.0, leverage=2.0,
    fee_taker=0.0005, fee_maker=0.0002,
    slippage=0.0003, stop_slippage_mult=3.0,
    funding_rate_per_8h=0.0001,
    max_hold=3, bar_hours=1.0, bars_per_year=8760,
    reentry_block=True)
PARAM_HASH = 'mb1h_h3_w38_b55_sl3_ts15_tp8_2x_rb1_sw0_<hash12>'
```

## 五、消费方分类 (改引擎前先看谁会受影响)

| 类别 | 文件 | 状态 |
|------|------|------|
| **v2.0 活跃核心** | backtest_top3_1h / robustness_sndk_spcx / run_control_tests / shadow_breakout / rerun_spcx / compare_1h_2x / run_comprehensive_2x_grid / run_single_symbol / run_standard_sltp | 改引擎必须全绿 |
| **回归测试** | tests/test_backtest_fixes (13项) / test_breakout_unification | 引擎改动的门禁 |
| **5M 时代研究** | backtest_5m_trend / backtest_breakout_5m / granularity_spectrum / run_5m_true_opening | 历史研究, 引擎兼容即可 |
| **OI 时代遗留** | research/alpha_factory/* / funding_alpha/* / tools/validate_oi_* / falsify_oiv | 引用 walk_forward + ic_analysis, 已弃用但保留 |
| **scratch/** | cross_validation / reproducibility_check / window_comparison 等 | gitignored, 不入库 |

## 五点五、陷阱审计结论 (2026-08-16 回炉, tests/test_backtest_traps.py)

12 个隔离微场景逐一验证经典与新型回测陷阱 — **全部确认正确或保守方向, 无陷阱实锤**:

| # | 陷阱 | 引擎行为 | 判定 |
|---|------|---------|------|
| T1 | 前视 (信号滞后) | 下一根 open 入场, 永不追信号 bar 收盘 | ✅ |
| T2 | 同 bar SL/TP 双触 | SL 优先 (保守) | ✅ |
| T3 | 跳空穿越动态 SL | 放弃入场, 不追 | ✅ |
| T4 | 止损劣价成交 | bar 内跳空按 open×止损滑点 (劣价) | ✅ |
| T5 | trailing 回看松动 | stop 锚定历史峰值, 只紧不松 | ✅ |
| T6 | 空头盈亏符号 | 100→90 空 = +10% 毛利 | ✅ |
| T7 | peak 用未闭合 bar | 只用前一闭合 bar (与实盘 bar 边界对齐) | ✅ |
| T8 | 费用不足额 | 零波动往返净损 = 精确双边费+滑点 | ✅ |
| T9 | 盯市账本失真 | 双轨收敛 0.027% (桥接近似, 严于 B5-3 标准) | ✅ |
| T10 | 幻影 MFE | 入场同 bar 出场 mfe=mae=0 | ✅ |
| T11 | 重进刷单 | 同向信号延续仅 1 笔 (reentry_block) | ✅ |
| T12 | 超时漂移 | 恰 max_hold 根出场 | ✅ |

非引擎层的已知风险 (审计记录, 非缺陷): 标的按表现挑选的选择偏差、
单 regime (4-8 月半导体牛)、参数样本内冻结 — 由 shadow 前向 + OOS 门禁覆盖。

**新增实用模块**:
- `research/candidate_screener.py` — 叙事轮动的候选标的招募审计 (PASS/REVIEW/FAIL)
- `scripts/oos_parity.py` — 实盘 vs 回测反事实逐笔对照 + 30 笔预注册门禁

## 六、已知的架构债务 (诚实清单)

1. `SLTPEngine` 是 1100 行大类 — 出场/成本/账本/统计混居。**不动它的理由**: 31 项测试
   守着的行为完全一致, 拆分风险 > 收益。新增能力一律写独立模块 (如 presets.py) 不进引擎。
2. `portfolio_engine.py` 默认参数仍是 OI 时代值 (HYPE/ZEC/ETH, 6H bar) — 参数化设计,
   调用方显式传参, 无实际风险; 改默认值 = 改行为 = 需回归。
3. OI 时代消费方 (alpha_factory 等) 仍 import 引擎 — 引擎保持向后兼容, 不删公共 API。
4. `config/settings.py` 自述"回测参数权威源 = SLTPEngine 构造函数" — 已过时, 权威源
   是 `backtest/presets.py` (v2.0) / 调用方显式传参 (研究性回测)。

## 七、新回测脚本的标准模板

```python
"""<一句话目的>"""
import sys, sqlite3, pandas as pd
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from backtest.engine import SLTPEngine
from backtest.presets import BREAKOUT_V20, PARAM_HASH   # 冻结参数只从这里来
from trading.signal_builder import build_breakout_opening_signal

con = sqlite3.connect('d:/XNLH/data/semiconductor_data.db')
df = pd.read_sql("SELECT ts, open, high, low, close, volume, symbol FROM ohlcv_1h "
                 "WHERE symbol='SNDK' ORDER BY ts", con, params=...)
d = build_breakout_opening_signal('SNDK', df, hold_hours=3).set_index('ts')
engine = SLTPEngine(**BREAKOUT_V20)
stats, trades, eq = engine.run(d, d['signal'], sl_prices=d['sl_price'])
assert stats['discrepancy'] < 0.01, '双轨账本不收敛 = 结果不可信'
```
