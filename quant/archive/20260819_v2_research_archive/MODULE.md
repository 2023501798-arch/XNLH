# research/ — Alpha 因子研究模块

## 职责
Alpha 因子发现、验证、组合优化。不直接参与实盘交易。

## 入口文件
- `research/PROTOCOL.md` — 研究流程规范
- `research/discovery/` — 因子发现工具
- `research/behaviors/` — 市场行为分析

## 依赖
- `features/` — 特征存储与计算
- `backtest/` — 回测验证
- `data/` — 历史数据 (只读)

## 关键目录
| 目录 | 内容 |
|------|------|
| `discovery/` | 因子发现 (cross_section, lead_lag, event, regime) |
| `behaviors/` | 行为分析 (breakout, crash, funding, liquidation, volatility) |
| `feature_store/` | 特征存储 |
| `tools/` | 研究工具 |
| `ideas/` | 研究想法 |

## 禁止事项
- 不修改 `trading/` 下的代码
- 不直接操作 `data/` 中的生产数据库
- 研究结论必须过 5-Gate 验证才能考虑上线
