# trading/ — 交易引擎模块

## 职责
实盘 + Shadow 交易引擎: 信号生成、风控、下单、持仓监控、出场管理。

## 入口文件
- `engine.py` — 主循环 (`run_cycle()` 每 5 分钟轮询)
- `run_real.py` — 实盘启动入口 (进程锁 + .env + fapi 数据钩子)

## 依赖
- `data/alpha_os.db` — OHLCV 1H K线
- `data/trading_log.db` — 账本 (equity/signals/shadow_state/strategy_config)
- `dashboard/app.py` — 面板读取交易状态 (只读)

## 关键文件
| 文件 | 作用 |
|------|------|
| `signal_builder.py` | 信号生成唯一入口 (`build_dual_mode_opening_signal()`) |
| `alpha_engine.py` | K线 → 信号调用层 (喂 200 根, EMA 充分收敛) |
| `risk.py` | 风控审批 + 出场判定 (参数从 config 读) |
| `exchange.py` | 实盘交易所适配 (Binance Futures, 杠杆 int 转换) |
| `shadow_exchange.py` | Shadow 模拟交易所 |
| `drawdown_monitor.py` | 回撤监控 + Kill Switch + 连亏熔断 |
| `strategy_config.py` | 策略参数配置 (v2.0 冻结, 唯一事实源) |
| `engine.py` | 主引擎 (信号消费、出场、对账、EOD、peak 管理) |

## 禁止事项
- 不直接调用交易所 API (用 `exchange.py`)
- 不在 `alpha_engine.py` 做去重 (在 `engine.py` 开仓环节做)
- 不拦截 FLAT 平仓信号
- 信号只能出自 `signal_builder.py: build_dual_mode_opening_signal` (回测/实盘物理同源)
