# backtest/ — 回测引擎模块

## 职责
策略回测验证: SLTPEngine 回测引擎, 组合级回测, Walk-Forward 验证。

## 入口文件
- `backtest_cli.py` — 标准回测 CLI
- `engine.py` — SLTPEngine 回测引擎
- `portfolio_engine.py` — 组合级回测 (三标的共享保证金)

## 依赖
- `trading/signal_builder.py` — 信号生成 (物理同源, 唯一入口)
- `data/alpha_os.db` — OI + OHLCV 数据

## 关键文件
| 文件 | 作用 |
|------|------|
| `engine.py` | SLTPEngine (fee/slippage/funding, v1.2 方法论) |
| `portfolio_engine.py` | 组合回测 (权重+扫尾仓+kill switch) |
| `backtest_cli.py` | 标准复利回测 CLI |

## 禁止事项
- 不复制 `signal_builder.py` 的逻辑到回测代码中
- 不使用 v1.1 口径的参数 (必须用 v1.2)
- 单币回测不得外推为组合绩效 (用 `portfolio_engine.py`)
