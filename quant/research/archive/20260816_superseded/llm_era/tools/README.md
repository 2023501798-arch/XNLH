# Research Tools

## Market Behavior Analysis

### behavioral_patterns.py
基础行为模式分析
- 时段效应 (Hour-of-Day)
- 星期效应 (Day-of-Week)
- 交易时段 (Asia/Europe/US)
- 恐惧/贪婪模式
- 成交量模式

### behavioral_deep.py
深度行为模式分析
- 动量 vs 均值回归
- 波动率聚类
- 日内波动模式
- 跨资产领先关系
- 市场状态转换

### behavioral_comprehensive.py
综合行为模式分析
- 均值回归深度研究
- 最佳交易时段
- 波动率时机
- 量价背离
- 星期+小时组合

### time_based_strategy.py
时间策略研究
- 每小时收益分析
- 最佳入场/出场组合
- 按星期/月份分析

## Factor Validation

### validate_oi_factor.py
OI因子验证 (v1)
- IC计算
- 分位收益
- Walk-Forward

### validate_oi_factor_v2.py
OI因子验证 (v2)
- 改进的IC计算
- 更多统计检验

### validate_oi_final.py
OI因子最终验证
- 完整5-Gate验证

### validate_factors.py
通用因子验证工具

## Backtest

### ob_5min_backtest.py
5分钟信号回测
- 5min vs Hourly对比

### ob_5min_backtest_v2.py
5分钟信号回测 (修正版)
- 正确的数据对齐

### ob_5min_backtest_v3.py
5分钟信号回测 (无前视偏差)
- Next-bar entry

## Data Analysis

### analyze_ws_trades.py
WebSocket交易分析

### check_depth.py
深度数据检查

### check_orderbook.py
订单簿检查

### compare_imb.py
不平衡比较

## Legacy (Archive)

### alpha_factory_v4.py
Alpha工厂 v4 (旧版)

### alpha_engine.py
Alpha引擎 (旧版)

### experiment_manager.py
实验管理器 (旧版)

### factory_adapter.py
工厂适配器 (旧版)
