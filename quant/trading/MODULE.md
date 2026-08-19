# trading/ — 交易引擎模块

## 职责
实盘 (Binance Futures) + Shadow 影子引擎: 信号生成、防接盘过滤、风控、下单、持仓监控、MAE/MFE 追踪、出场收割管理。

## 生产入口文件
- `shadow_pipeline_engine.py` — v3.0 主管线状态机 (SQLite 即时持久化 + MAE/MFE 追踪)
- `run_real.py` — 实盘 / 影子启动入口 (排他进程锁 + UTC 强制校验 + Binance CCXT 适配)

## 依赖与数据源
- `data/alpha_os.db` — OHLCV 1H 实时行情
- `data/trading_log.db` — 账本 (shadow_active_positions / shadow_trade_records / shadow_daily_nav)
- `dashboard/app.py` — 面板实时读取交易状态 (只读)

## 生产核心文件清单 (9 大纯净模块)
| 模块文件 | 职责与功能 |
| :--- | :--- |
| `shadow_pipeline_engine.py` | v3.0 生产级状态机 (3.5% 移动止盈逐秒收割 + 5D 到期退出 + 自动风控熔断) |
| `execution_filter.py` | 防接盘执行器 (`AntiTrapExecutionFilter`: 跳空三阶过滤 + 15M VWAP 确认) |
| `signal_builder.py` | 信号生成唯一事实源 (`build_5d_swing_signal`, 实盘/回测 100% 物理同源) |
| `strategy_config.py` | 策略版本与交易所参数集中配置 (v3.0 冻结, 唯一事实源) |
| `exchange.py` | 币安合约交易所适配器 (CCXT Binance Futures `fapi.binance.com`) |
| `db.py` | 统一 SQLite 数据库 WAL 模式连接池 |
| `models.py` | 交易数据模型与结构体定义 (`Order`, `TradeIntent`, `AlphaSignal` 等) |
| `event_log.py` | 生产级事件溯源日志写入器 |
| `alert.py` | Telegram 交易告警器 (`@XNLH_bot`) |
| `__init__.py` | 包导出与架构定义 |

## 禁止事项
- 不直接在策略层调用原始交易所 API (必须通过 `exchange.py`)
- 不私自魔改信号逻辑 (信号必须来自 `signal_builder.py: build_5d_swing_signal`)
- 不在实盘代码中出现任何非 UTC 时区字段
- 不在持仓变动后延迟写入数据库 (变更下一行必须持久化)
