# METHODOLOGY.md — 方法论与设计规范

> 合并自: backtest_methodology_v1.2.md + regime_feature_matrix.md + FEATURE_STORE_DESIGN.md
> 最后更新: 2026-08-07

---

## 一、回测方法论 v1.2 (2026-08-04)

> 旧版 (v1.1) 口径下的所有绩效数字作废, 不得作为实盘决策依据。新结论必须标注 `v1.2`。

### 修复动因

审计发现回测系统与实盘存在多处"看似同源、实际不同参"的分叉, 构成系统性乐观偏差。

### 致命三项 (绩效虚高主因)

| ID | 问题 | 修复 |
|----|------|------|
| B0-1 | `max_hold=24` 被解释为 24 根 6H bar (144h), 实盘为 24 小时 | 新增 `max_hold_hours` 时间单位参数, 自动换算 bar 数 |
| B0-2 | 费率统一 0.02% (Maker), 实盘开仓/止损/超时均为市价 Taker 0.05% | `fee_taker=0.0005 / fee_maker=0.0002` 分腿计费, 按出场类型映射 |
| B0-3 | 永续合约资金费完全缺失 | `funding_rate_per_8h=0.0001` 保守假设, 按 UTC 00/08/16 结算点逐 bar 计提 |

### 方法论修正

| ID | 问题 | 修复 |
|----|------|------|
| B7-1 | 权益只在平仓时刻跳变 → MDD 低估、Sharpe 虚高 | 逐 bar 盯市权益曲线 |
| B5-3 | "双轨账本"两账本用同一算法, discrepancy 恒为 0 | 账本 A=盯市路径, B=交易清算, flat bar 收敛 <0.5% |
| B3-1 | Walk-Forward IS 段仅作 warmup, 无检验力 | IS 网格寻优 → OOS 应用 + IS→OOS 衰减追踪 |
| B3-4 | 无最小交易数门槛 | OOS 合计交易数 >= 100, 否则判"样本不足" |
| B5-1 | WF 窗口 IS=480/OOS=240 过短 | 默认 IS=960/OOS=480; 窗口数 <3 判"无法验证" |
| B7-3 | 基准只有 MA20/60 | Gate8 新增随机入场基准 (60次MC), 策略 Sharpe 须超过 95 分位 |

### 信号与数据治理

| ID | 问题 | 修复 |
|----|------|------|
| B1-1 | 信号三份实现分叉, 分位窗口排除当前 bar | 统一调用 `trading/signal_builder.build_signal`, 窗口含当前 bar |
| B1-2 | walk_forward 把含 OOS 的切片交给 signal_func | 新增 `check_signal_causality()` 前视探针 |
| B8-2 | 硬编码 `D:/XNLH/...` 路径 | 统一走 `db.get_db_path()` / `__file__` 相对推导 |

### 向后兼容

- `SLTPEngine` 旧构造签名 (`fee=`, `max_hold=` bar 单位) 行为完全保留
- 新参数均为关键字可选参数, 默认回退旧行为

---

## 二、验证体系

### 因子验证 (5-Gate)

```
Gate 1: 统计显著性 (IC, 置换检验, ICIR)
Gate 2: 经济意义 (分位收益, PF, 胜率)
Gate 3: 稳健性 (Walk-Forward, 费用敏感性)
Gate 4: 衰减 (IC半衰期)
Gate 5: 独立性 (相关性, 增量IC)
```

### 回测审计 (9-Gate)

```
Gate 1-4: 数据/信号/执行/PnL完整性
Gate 5-6: 随机审计/压力测试
Gate 7-9: 双轨回放/基准/参数稳定性
```

### 铁律 (回测侧)

1. 绩效数字必须标注方法论版本 (`v1.2` 或旧版)
2. 新增因子必须过 `validation/pipeline.py` 全部 5 Gate, OOS 交易数 >= 100
3. `walk_forward(signal_func)` 会自动跑因果性探针
4. 组合级结论必须用 `backtest/portfolio_engine.py` (共享保证金 + 扫尾仓 + kill switch)
5. 守护测试在 `tests/test_backtest_fixes.py` (CI 必跑)

---

## 三、Regime 特征空间设计

> 设计原则: regime_features ∩ strategy_features ≈ ∅

### 策略特征空间

| 特征 | 时间框架 | 用途 |
|------|---------|------|
| oiv_chg_6h | 6H | OI变化率因子 |
| 滚动分位数 | 24根6H | 信号阈值 |

### Regime 特征空间 (正交设计)

#### Trend Structure
- `ma50_slope` / `ma200_slope` / `slope_divergence` / `trend_curvature`
- 正交性: 使用 MA50/200 (非策略用的时间框架), 计算斜率/曲率

#### Volatility State
- `atr_percentile` / `realized_vol_zscore` / `vol_of_vol`
- 正交性: 策略用因子值, regime 用 ATR 百分位判断状态

#### Market Efficiency
- `hurst_proxy` / `autocorr_decay` / `sign_flip_freq`
- 正交性: 纯统计特征, 与价格无关

#### Flow / Participation
- `volume_zscore` / `range_expansion` / `breakout_freq`
- 正交性: 策略不使用成交量数据

### 关键约束

1. 不使用策略已用的特征
2. 优先使用派生特征 (斜率、曲率、百分位、z-score)
3. 优先使用不同时间尺度

---

## 四、Feature Store 设计

### 数据流

```
Raw Data (OHLCV, Orderbook, FR, OI)
    ↓
Feature Pipeline (统一计算)
    ↓
Feature Store (SQLite)
    ↓
Consumers (Strategy, IC Scanner, Alpha Factory, Dashboard)
```

### 存储设计

**表1: feature_values** (核心表)
- ts, symbol, feature, value, timeframe
- 索引: (symbol, feature, ts)

**表2: feature_metadata** (特征定义)
- name, category, description, formula, data_source, lookback

**表3: feature_quality** (特征质量)
- name, ts, ic_mean, ic_std, n_samples, p_value, status

### 特征分类

| 类别 | 特征示例 | 数据源 |
|------|---------|--------|
| Price | ret_3h/6h/12h/24h, vol_3h/6h, dd_6h | OHLCV |
| Trend | ema_dist, ema_slope, rsi, streak | OHLCV |
| Volume | vol_ratio, vol_z, vol_accel | OHLCV |
| Orderbook | imbalance, spread_bps, depth_ratio | 盘口快照 |
| Cross | eth_ret_1h, btc_vs_eth | 跨标的 |
| Regime | trend_regime, vol_regime | 派生 |
