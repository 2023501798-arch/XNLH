# 系统优化计划

## 服务器优化

### P0: pump_monitor内存过高 (169MB)
- 原因：每分钟加载394个币的50条K线
- 方案：只加载有信号的币，或用本地SQLite缓存

### P0: orderbook间隔错误
- 当前：--interval 1（实际~10秒因API延迟）
- 方案：改为 --interval 10（明确意图）

### P1: 日志轮转
- 当前：日志文件不轮转，会持续增长
- 方案：配置logrotate或systemd日志管理

### P1: Dashboard性能
- 当前：每次请求都查所有服务状态
- 方案：加缓存，减少API调用

### P2: 数据库清理
- orderbook.db旧数据（6月稀疏数据）可以清理
- 节省空间，提高查询速度

## 本地优化

### P1: DuckDB锁问题
- 原因：多个进程同时访问同一DuckDB文件
- 方案：sync脚本用完即关，不保持连接

### P1: 清理旧文件
- research/下有20+个scan_*.py和protocol_*.py
- 移入archive

### P2: Feature Store优化
- 232MB的features.db，51币×59特征
- 可以压缩或分表

## Dashboard优化

### P1: 实时信号展示
- 当前：只显示服务状态
- 方案：显示最新盘口信号、拉盘信号、OB Monitor信号

### P2: 信号历史
- 记录所有信号的历史，可回溯查看
