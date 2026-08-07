# trading/ — 交易引擎模块

## 职责
实盘 + Shadow 交易引擎: 信号生成、风控、下单、持仓监控、出场管理。

## 入口文件
- `engine.py` — 主循环 (`run_cycle()` 每10秒轮询)
- `run_real.py` — 实盘启动入口 (进程锁优先)

## 依赖
- `alpha_os/` — 数据采集与特征计算
- `config/` — 集中配置 (`strategy_config.py` 为参数权威源)
- `dashboard/app.py` — 面板读取交易状态

## 关键文件
| 文件 | 作用 |
|------|------|
| `signal_builder.py` | 信号生成唯一入口 (`build_signal()`) |
| `alpha_engine.py` | 因子计算 + 信号分发 |
| `risk.py` | 风控 (TP/SL/Trail/MaxHold) |
| `exchange.py` | 实盘交易所适配 (Binance) |
| `shadow_exchange.py` | Shadow 模拟交易所 |
| `regime_gate.py` | IC+OI 自动门控 (V16) |
| `drawdown_monitor.py` | 回撤监控 + Kill Switch |
| `strategy_config.py` | 策略参数配置 (权威源) |

## 禁止事项
- 不直接调用交易所 API (用 `exchange.py`)
- 不在 `alpha_engine.py` 做去重 (在 `engine.py` 开仓环节做)
- 不拦截 FLAT 平仓信号
