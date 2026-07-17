# BTCTrendStrategy 策略规格

> 最后更新: 2026-07-01

## 策略参数

| 参数 | 值 | 说明 |
|------|------|------|
| MA_FAST | 20 | 快线周期 |
| MA_SLOW | 100 | 慢线周期 |
| DAILY_MA | 200 | 日线趋势过滤 |
| ATR_PERIOD | 14 | ATR 计算周期 |
| ATR_MULT | 3.0 | ATR 止损倍数 |
| SLOPE_LOOKBACK | 10 | 斜率计算回看 |
| SLOPE_MIN | 0.0 | 最小斜率 |

## 入场规则

做多条件（全部满足）:
1. MA20 上穿 MA100（金叉）
2. 价格 > MA200
3. MA100 斜率 > 0

做空条件（全部满足）:
1. MA20 下穿 MA100（死叉）
2. 价格 < MA200
3. MA100 斜率 > 0

## 出场规则

1. **趋势出场**: 价格穿越 MA100
2. **ATR trailing stop**: 可选（默认关闭）
3. **止损**: ATR × 3.0

## 执行语义

| 阶段 | 时机 | 价格 |
|------|------|------|
| 信号 | bar i 收盘 | — |
| 入场 | bar i+1 | open |
| 止损 | intrabar | low/high |
| 趋势出场 | bar i+1 | close |

## 绩效基准 (Walk-Forward)

| 指标 | 值 |
|------|------|
| Total Return | 390% |
| MDD | -56% |
| Trades | 61 |
| 信号一致性 | 55 信号 0 差异 |

## 已知限制

1. 1-bar execution latency（设计如此，非 bug）
2. 资金费率未模拟
3. Position sizing 固定（待升级为 risk-per-trade）
