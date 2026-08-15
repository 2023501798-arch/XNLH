# Factor: ret_6h (短期均值回归)

## 假设
> 过去 6h 跌得足够多 → 未来存在统计性反弹

## Feature
```python
ret_6h = close.pct_change(6)  # 过去 6 根 4H bar 的累计收益
```

## 验证链

| 测试 | 结果 | 详情 |
|------|------|------|
| IC | ✅ PASS | IC=-0.043, p<0.0001 |
| Yearly Stability | ✅ PASS | 6/7 年同方向 (86%) |
| Information Decay | ✅ PASS | 6h 内有效, 24h 后消失 |
| Random Baseline | ✅ PASS | 远超随机 99.99% CI, perm p=0.0000 |
| Independence | ✅ PASS | 与 vol/ATR/trend 零相关 (r<0.05) |
| Stable Plateau | ✅ PASS | 阈值 -1.0%~-3.4%, 持有 8h~28h 全部一致 |
| Prototype | ✅ PASS | PF=1.29, E=+0.37%/trade, WR=58.9% |
| Walk-Forward | ✅ PASS | 6/9 OOS 窗口正收益 (67%), avg +3.80% |
| Sensitivity | ✅ PASS | 15 组合全部盈利, 无参数尖峰 |

## 最佳参数 (Sensitivity 结果)
- 阈值: ret_6h < -3.0%
- 持有: 20h (5 bars of 4H)
- E(trade): +0.44%
- PF: 1.38
- WR: 57.5%
- 总收益: +75.76% (6yr)
- MDD: -22.29%

## 准入标准
- [x] 统计显著性: p < 0.05
- [x] 稳定性: 跨年份方向一致
- [x] 独立性: 与已有因子不过度相关
- [x] 可交易性: 加成本后仍正期望
- [x] 稳健性: 参数扰动不过度失效
- [ ] Shadow 验证: 待完成

## 状态: Candidate (待 Shadow 验证)

## 日期: 2026-07-02
