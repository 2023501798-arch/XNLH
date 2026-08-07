# 回测方法论 v1.2 变更日志 (2026-08-04)

> 本文档记录 2026-08 回测系统审计后的全部修复。**旧版 (v1.1) 口径下的所有绩效数字作废**，
> 不得作为实盘决策依据。新结论必须标注 `v1.2`。

## 一、修复动因

审计发现回测系统与实盘存在多处"看似同源、实际不同参"的分叉，构成系统性乐观偏差，
与历史血坑（OI 字段语义错误导致回测 70.7% vs 实盘 31% 胜率）属同一模式。

## 二、变更清单

### 致命三项（绩效虚高主因）

| ID | 问题 | 修复 | 文件 |
|----|------|------|------|
| B0-1 | `max_hold=24` 被引擎解释为 24 根 6H bar（144h），实盘为 24 小时 | 新增 `max_hold_hours` 时间单位参数，自动换算 bar 数；验证管线统一 `max_hold_hours=24, bar_hours=6` | backtest/engine.py, validation/* |
| B0-2 | 费率统一 0.02%（Maker），实盘开仓/止损/超时均为市价 Taker 0.05% | `fee_taker=0.0005 / fee_maker=0.0002` 分腿计费，按出场类型映射 | backtest/engine.py `_exit_fee()` |
| B0-3 | 永续合约资金费完全缺失 | `funding_rate_per_8h=0.0001` 保守不利假设，按 UTC 00/08/16 结算点逐 bar 计提；后续接入真实历史 funding 数据 | backtest/engine.py `_funding_count()` |

### 方法论修正

| ID | 问题 | 修复 |
|----|------|------|
| B7-1 | 权益只在平仓时刻跳变 → MDD 低估、Sharpe 虚高 | 逐 bar 盯市权益曲线（入场/出场 bar 用真实成交价桥接），所有指标改由盯市曲线计算 |
| B5-3 | "双轨账本"两账本用同一算法重建，discrepancy 恒为 0（同义反复） | 账本 A=盯市路径、账本 B=交易清算，无持仓 bar 上必须收敛（容忍 0.5%），Gate4 据此判定 |
| B3-1 | Walk-Forward 的 IS 段仅作 warmup，对参数过拟合无检验力 | IS 段网格寻优（threshold/lookback/max_hold/trailing，目标 PF，≥10 笔）→ 最优参数应用于 OOS；追踪 IS→OOS Sharpe 衰减 |
| B3-2 | Gate9 参数稳定性 `std(Sharpe)<2.0` 恒过 | 所有扰动组必须 PF>1 且 Sharpe>0 |
| B3-4 | 无最小交易数门槛 | OOS 合计交易数 ≥ 100，否则判"样本不足，不予结论" |
| B3-5 | Monte Carlo 对交易收益独立重抽样，含魔法常数 | Circular block bootstrap（block=28 bars）作用于盯市 bar 收益，输出 Sharpe/MDD 分位数 |
| B5-1 | WF 窗口 IS=480/OOS=240 过短 | pipeline 默认 IS=960/OOS=480；窗口数 <3 判"无法验证"而非降级放行 |
| B7-3 | 基准只有弱鸡 MA20/60 | Gate8 新增随机入场基准（60 次随机信号 MC），策略 Sharpe 须超过其 95 分位 |

### 信号与数据治理

| ID | 问题 | 修复 |
|----|------|------|
| B1-1 | 信号三份实现分叉（signal_builder / run_all / pipeline），且回测分位窗口排除当前 bar 与实盘 rolling 语义不一致 | run_all 直接 `from trading.signal_builder import build_signal`；pipeline `_build_signal` 窗口改为包含当前 bar；新增守护测试 |
| B1-2 | `walk_forward` 把含 OOS 的切片交给 signal_func，邀请前视 | 新增 `check_signal_causality()` 篡改探针，walk_forward 默认自动执行 |
| B1-4 | 数据缺口处 `pct_change()` 跨 >6h 计算污染因子 | 缺口 bar 信号置零并计数上报 Gate1 |
| B8-2 | 硬编码 `D:/XNLH/...` 路径 | 统一走 `trading.db.get_db_path()` / `__file__` 相对推导 |

### 执行真实性

| ID | 问题 | 修复 |
|----|------|------|
| B4-1 | 止损按 5bps 精确成交过于乐观 | `stop_slippage_mult=3.0`，止损腿滑点放大 |
| B4-4 | force_close 不收滑点 | 补收 |

### 组合级

| ID | 问题 | 修复 |
|----|------|------|
| B6-1 | 单币独立回测无法体现三标的共享保证金/扫尾仓/组合暴露 | 新增 `backtest/portfolio_engine.py`：权重分配 + 扫尾仓 + STEP 取整 + 共享现金池 |
| B6-2 | 回测不建模实盘熔断 | 组合引擎内置 kill switch（10% MDD / 5% 日亏 / 12h 冷却） |

### 工程收尾

- `engine_old.py` 移入 `archive/`，`scripts/_compare_old_engine.py` 引用路径同步更新。
- 新增守护测试 `tests/test_backtest_fixes.py`（13 项断言，合成数据，不触碰真实 DB）。
- `agent_hub/HANDOFF_GUIDE.md` 追加"回测七坑"接棒条款。

## 三、向后兼容承诺

- `SLTPEngine` 旧构造签名（`fee=`、`max_hold=` bar 单位）行为完全保留，40+ 依赖脚本无需改动。
- 新参数均为关键字可选参数，默认回退旧行为（`fee_taker/fee_maker` 未指定时退化为统一 `fee`）。

## 四、预期影响

v1.2 口径下，OIV 策略的回测绩效（Sharpe/PF/胜率）将显著低于 v1.1 口径——
这是挤掉虚高的必然结果。请重新运行 `validation/strategy/run_all.py` 与
`validation/run_factor_validation.py` 建立新基线，并把新旧对照存档于本文档附录。

## 五、待办（未在本次落地）

1. 真实历史 funding rate 数据接入（当前为保守常量）。
2. 扩展宇宙稳健性测试（ETH/SOL 等对照币），缓解幸存者偏差。
3. 数据起点进一步前移（依赖数据采集端补齐 HYPE 上市以来全量历史）。
4. 最终留出集（最近 90 天）的一次性验证流程化。
