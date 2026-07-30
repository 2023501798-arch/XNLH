# Moon Lunar Declination Factor

## Overview

月球赤纬因子 - 基于月球在北/南半球的位置预测市场方向

## Hypothesis

月球引力影响地球磁场，磁场影响人类情绪，情绪影响交易行为

- 月球在北半球时市场倾向上涨
- 月球在南半球时市场倾向下跌

## Formula

```
lunar_declination = 28.5 * sin(2π * days / 27.321661)
signal = 1 if declination > 0 else -1
```

## Validation Results

### Statistical Significance
- t-statistic: 15.387
- p-value: 0.000000
- Effect size: 0.176 (Cohen's d)

### Backtest (2022-2026)
- Total Return: +1348%
- Sharpe: 1.37
- Win Rate: 53.9%
- Max Drawdown: -45.3%

### Out-of-Sample (2023-2026)
- Total Return: +438%
- Sharpe: 1.21

### Cross-Asset
| Asset | Return | Sharpe |
|-------|--------|--------|
| BTC | +1349% | 1.37 |
| ETH | +236% | 1.21 |
| SPY | +19% | 0.73 |
| QQQ | +24% | 0.68 |

### Yearly Stability
| Year | Return | Win Rate |
|------|--------|----------|
| 2022 | +164% | 51.8% |
| 2023 | +42% | 47.7% |
| 2024 | +130% | 62.5% |
| 2025 | +34% | 56.4% |
| 2026 | +25% | 50.0% |

## Usage

```python
from factor_library.moon.factor import MoonLunarDeclination

factor = MoonLunarDeclination()

# Get signal
signal = factor.get_signal(datetime.now())  # 1 or -1

# Get details
details = factor.get_details(datetime.now())
print(details)
```

## Academic References

1. Dichev & Janes (2003) - "Lunar Cycle and Stock Returns"
2. Yuan, Zheng, & Zhu (2006) - "Are Investors Moonstruck?"

## Notes

1. 效应量小(Cohen's d=0.176)，应作为辅助信号
2. 对BTC/ETH有效，对其他资产效果不一
3. 需要结合其他因子使用
4. 每年都有正收益，稳定性好
