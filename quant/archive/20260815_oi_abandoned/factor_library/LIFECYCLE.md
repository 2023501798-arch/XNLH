# Alpha Lifecycle

所有因子的生命周期管理。

## 当前状态 (2026-07-03 最终更新)

### Shadow (2)
| Alpha | Since | Next |
|-------|-------|------|
| BTC ret_6h | 2026-07-02 | Production |
| FOMO Continuation | 2026-07-02 | Production |

### Candidate — 独立因子 (7)
| Alpha | Since | Next | Independent |
|-------|-------|------|-------------|
| BTC FNG Extreme | 2026-07-03 | Shadow | ✅ |
| BTC Sharp Drop | 2026-07-03 | Shadow | ✅ |
| SPCX Short + SL (vol_12+adx) | 2026-07-04 | Shadow (Sharpe=2.29) | ✅ 波动率+趋势 |
| BTC Funding Long | 2026-07-04 | Shadow (E=+1.82%, N=312) | ✅ 资金费率 |
| SPCX MFI Long | 2026-07-03 | Shadow | ✅ 资金流族代表 |
| SPCX Intraday (5m) | 2026-07-03 | Shadow | ✅ |
| AAVE BTC Recovery | 2026-07-02 | Shadow | ✅ |

### 研究中 (2)
| Alpha | Since | Next |
|-------|-------|------|
| SPCX BTC Flow | 2026-07-02 | N>50 后验证 |
| SPCX trend_20_100 | 2026-07-02 | WR=45%, 边缘 |

### Archived (8)
| Alpha | Reason |
|-------|--------|
| BTC Consec Reversal | Protocol FAIL |
| BTC ETH Divergence | Protocol FAIL |
| BTCTrend MA20/100 | 无 alpha |
| Regime Layer v1/v2 | 信息重复 |
| ETH/SOL/OP Rotation | 同步跌，不可交易 |
| SPCX Vol_48 | IC 高但 Prototype FAIL |
| SPCX MACD Short | 数据清洗后亏钱 |
| SPCX ADX Short | 与 vol_12 高相关 (r=0.71), 合并 |

### 因子独立性矩阵

```
                vol_12  adx   mfi   price_pos
vol_12          1.00   0.71  -0.32   -0.35
adx             0.71   1.00  -0.20   -0.23
mfi            -0.32  -0.20  1.00    0.79
price_pos      -0.35  -0.23  0.79    1.00
```

结论: SPCX 只有 2 个独立因子:
1. vol_12 SHORT (波动率族) — 选 vol_12 (IC 最强)
2. mfi LONG (资金流族) — 选 mfi (IC 最强)

两者负相关 (-0.32), 天然对冲。
