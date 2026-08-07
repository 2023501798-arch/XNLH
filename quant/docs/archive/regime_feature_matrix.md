# Regime Feature Space 设计矩阵 (v2)

> 设计原则: regime_features ∩ strategy_features ≈ ∅

---

## 1. 策略特征空间 (BTCTrendStrategy)

| 特征 | 时间框架 | 用途 |
|------|---------|------|
| MA20 | 4H | 快线信号 |
| MA100 | 4H | 慢线信号 |
| MA200 | 4H | 趋势过滤 |
| MA20/100 交叉 | 4H | 入场信号 |
| ATR14 | 4H | 止损计算 |

**策略信息空间**: 价格均线系统 + 波动率绝对值

---

## 2. Regime 特征空间 (正交设计)

### 2.1 Trend Structure (结构维度)

| 特征 | 计算方式 | 与策略正交性 |
|------|---------|-------------|
| `ma50_slope` | (MA50[i] - MA50[i-20]) / MA50[i-20] | ✅ 不同周期 |
| `ma200_slope` | (MA200[i] - MA200[i-50]) / MA200[i-50] | ✅ 不同周期+回看 |
| `slope_divergence` | ma50_slope - ma200_slope | ✅ 派生特征 |
| `trend_curvature` | d²(MA50)/dt² (二阶导数) | ✅ 曲率，非价格 |

**正交性保证**: 使用 MA50/MA200 (非 MA20/100)，且计算斜率/曲率 (非交叉)

---

### 2.2 Volatility State (波动率维度)

| 特征 | 计算方式 | 与策略正交性 |
|------|---------|-------------|
| `atr_percentile` | ATR 在 252 bar 窗口的百分位 | ✅ 相对位置，非绝对值 |
| `realized_vol_zscore` | (当前 vol - 均值) / 标准化 | ✅ 标准化 |
| `vol_of_vol` | vol 的 20 bar 标准差 | ✅ 二阶特征 |

**正交性保证**: 策略用 ATR 绝对值算止损，regime 用 ATR 百分位判断状态

---

### 2.3 Market Efficiency (效率维度)

| 特征 | 计算方式 | 与策略正交性 |
|------|---------|-------------|
| `hurst_proxy` | R/S 分析简化版 (20 bar) | ✅ 非价格特征 |
| `autocorr_decay` | lag-1 vs lag-5 自相关比 | ✅ 统计特征 |
| `sign_flip_freq` | 收益符号翻转频率 (20 bar) | ✅ 行为特征 |

**正交性保证**: 纯统计特征，与价格均线系统无关

---

### 2.4 Flow / Participation (行为维度)

| 特征 | 计算方式 | 与策略正交性 |
|------|---------|-------------|
| `volume_zscore` | (vol - vol_ma) / vol_std | ✅ 成交量，策略不用 |
| `range_expansion` | 当前 range / rolling mean range | ✅ 区间特征 |
| `breakout_freq` | 突破前高/前低次数 (20 bar) | ✅ 行为特征 |

**正交性保证**: 策略不使用成交量数据

---

## 3. 正交性验证矩阵

```
                    策略特征
                    MA20  MA100  MA200  ATR14
Regime 特征        ─────────────────────────
ma50_slope          ○     ○      △      ○
ma200_slope         ○     ○      △      ○
slope_divergence    ○     ○      ○      ○
trend_curvature     ○     ○      ○      ○
atr_percentile      ○     ○      ○      △
realized_vol_zscore  ○     ○      ○      ○
vol_of_vol          ○     ○      ○      ○
hurst_proxy         ○     ○      ○      ○
autocorr_decay      ○     ○      ○      ○
sign_flip_freq      ○     ○      ○      ○
volume_zscore       ○     ○      ○      ○
range_expansion     ○     ○      ○      ○
breakout_freq       ○     ○      ○      ○

○ = 完全正交 (corr < 0.1)
△ = 弱相关 (0.1 < corr < 0.3)，可接受
× = 强相关 (corr > 0.3)，禁止使用
```

**注意**: `ma200_slope` 与策略的 `MA200` 有弱相关 (△)，因为都基于 MA200。但一个是斜率，一个是价格位置，信息不同。

---

## 4. Regime State 组合逻辑

```python
state = derive_state(trend_score, vol_score, efficiency_score, flow_score)

trend_up:
    trend_score > 0.5
    AND efficiency_score > 0.4 (trending)
    AND vol_score < 0.8 (not extreme)

trend_down:
    trend_score < -0.5
    AND efficiency_score > 0.4
    AND vol_score < 0.8

chop:
    abs(trend_score) < 0.3 (flat)
    OR efficiency_score < 0.3 (mean-reverting)

high_vol:
    vol_score > 0.9 (extreme)
    OR vol_of_vol > threshold
```

---

## 5. 验证标准

| 测试 | 阈值 | 说明 |
|------|------|------|
| 信息独立性 | corr < 0.2 | regime 与策略特征相关性 |
| Regime 分离 | ANOVA p < 0.05 | 不同 regime 收益分布显著不同 |
| 预测价值 | E[r\|A] ≠ E[r\|B] | 条件期望不同 |
| 稳定性 | avg duration > 10 bars | regime 不频繁 flip |
| 领先性 | regime change → price move | 状态变化领先于价格变化 |

---

## 6. 实现优先级

| 阶段 | 内容 | 状态 |
|------|------|------|
| Phase 1 | Trend Structure + Volatility State | 待做 |
| Phase 2 | Market Efficiency | 待做 |
| Phase 3 | Flow / Participation | 待做 |
| Phase 4 | 正交性验证 | 待做 |
| Phase 5 | 接入策略 | 待做 |

---

## 7. 关键约束

1. **不使用 MA20/MA100** — 策略已用
2. **不使用 ATR 绝对值** — 策略已用
3. **不使用价格交叉** — 策略已用
4. **优先使用派生特征** — 斜率、曲率、百分位、z-score
5. **优先使用不同时间尺度** — MA50/200 (非 MA20/100)
