# Archive Note

归档时间: 2026-07-01
归档原因: SMC 策略退出生产，BTC Trend v1 接管

## 归档内容

### 旧生产系统
- run.py, config.py, logger.py, notifier.py
- position_monitor.py, system_monitor.py, audit_logger.py
- engine/ (smc_engine, signal_manager, risk_manager)
- trader/ (okx_trader, binance_trader, trade_executor, order_manager)
- data/ (database.py, quant.db)
- dashboard/ (api.py, frontend/)

### 研究脚本
- research/strategies/ 全部 16 个文件
- backtest_*.py 全部 8 个文件

### 工具脚本
- check_db.py, check_signals.py, fetch_1min.py, signal_dist.py

## 保留的活跃文件
- engine_sltp.py (标准回测引擎)
- shadow_trader.py (本地影子交易)
- shadow_trader_cloud.py (云端影子交易)
- shadow_config.py (配置)
- risk_report.py (风控报告)
- QUANT_SYSTEM_REPORT.md (审计报告)
