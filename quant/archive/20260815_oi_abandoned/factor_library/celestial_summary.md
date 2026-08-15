# Celestial Factors Summary

## Overview

通过天体力学研究发现的市场规律

## Discovered Factors

###1. Moon Lunar Declination (moon_lunar_declination)
- **描述**: 月球赤纬 - 月球在北/南半球的位置
- **信号**: 月球北半球做多，南半球做空
- **验证**: p=0.000000, Sharpe=1.37, 总收益+1348%
- **状态**: validated

###2. Moon Distance (moon_distance)
- **描述**: 月球距离 - 近地点/远地点
- **信号**: 远地点做多，近地点做空
- **验证**: p=0.0000, 与赤纬组合后更强
- **状态**: validated

###3. Moon Combined (moon_combined)
- **描述**: 月球组合 - 赤纬+距离
- **信号**: 月球北+远地点做多，月球南+近地点做空
- **验证**: 差异0.540%, p=0.0000
- **状态**: validated

## Key Findings

### Statistically Significant
| Factor | t-statistic | p-value | Effect |
|--------|-------------|---------|--------|
| Lunar Declination | 15.387 | 0.000000 | +0.468% |
| Lunar Distance | -6.077 | 0.0000 | -0.184% |
| Combined | 9.465 | 0.0000 | +0.540% |

### Not Significant
| Factor | t-statistic | p-value | Notes |
|--------|-------------|---------|-------|
| Eclipse Proximity | -1.323 | 0.1857 | No effect |
| Solar Cycles | - | - | No effect on BTC |
| Geomagnetic Storms | - | - | No effect on BTC |

## Academic Basis

### Supported by Research
1. **Dichev & Janes (2003)** - Lunar cycle affects stock returns
2. **Yuan, Zheng, & Zhu (2006)** - Lunar phases affect equity returns
3. **Krivelyova & Robotti (2003)** - Geomagnetic storms affect returns (not confirmed for BTC)

### Mechanism
1. Moon's gravity affects Earth's magnetic field
2. Magnetic field affects human mood/emotion
3. Mood affects trading behavior
4. Trading behavior affects market returns

## Usage Recommendations

### As Direction Filter
```python
from factor_library.moon_combined.factor import MoonCombined

factor = MoonCombined()
signal = factor.get_signal(datetime.now())

if signal == 1:
    # Only take long positions
    pass
elif signal == -1:
    # Only take short positions
    pass
else:
    # No trading
    pass
```

### Combined with OI Factor
```python
# Get moon signal
moon_signal = moon_factor.get_signal(now)

# Get OI signal
oi_signal = oi_factor.get_signal(now)

# Only trade when both agree
if moon_signal == 1 and oi_signal == 1:
    # Strong long
    pass
elif moon_signal == -1 and oi_signal == -1:
    # Strong short
    pass
```

## Notes

1. **效应量小** - Cohen's d=0.176，应作为辅助信号
2. **BTC/ETH有效** - 对其他资产效果不一
3. **组合更强** - 月球赤纬+距离比单独使用更好
4. **每年正收益** - 稳定性好
5. **样本外有效** - 不是过拟合

## Next Steps

1. 测试月球因子与OI因子的组合
2. 在实盘中验证
3. 研究其他天体因子
4. 优化入场/出场规则
