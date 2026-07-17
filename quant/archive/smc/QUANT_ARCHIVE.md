# SMC 量化交易系统 - 完整归档

## 项目概述

**时间：** 2026-06-24 ~ 2026-06-26（4天）
**目标：** 基于 SMC（Smart Money Concepts）的 BTC 4H 量化交易系统
**结果：** 系统完成但策略验证失败，停止实盘

---

## 技术架构

### 目录结构
```
D:\XNLH\quant\
├── run.py                  # 主程序
├── config.py               # 配置参数
├── logger.py               # 日志
├── notifier.py             # Telegram 通知
├── position_monitor.py     # 持仓监控
├── system_monitor.py       # 系统监控
├── audit_logger.py         # 审计日志
├── backtest_smc.py         # 回测脚本（用户版）
├── engine/
│   ├── smc_engine.py       # SMC 引擎
│   ├── signal_manager.py   # 信号管理
│   └── risk_manager.py     # 风控管理
├── trader/
│   ├── base_trader.py      # 交易接口基类
│   ├── okx_trader.py       # OKX 交易
│   ├── binance_trader.py   # 币安交易（备用）
│   ├── order_manager.py    # 订单管理
│   └── trade_executor.py   # 交易执行
├── data/
│   └── database.py         # DuckDB 数据库
└── dashboard/
    ├── api.py              # FastAPI 后端
    └── index.html          # 面板前端
```

### 核心参数
```python
# 策略参数
symbol = 'BTC-USDT-SWAP'
bar = '4H'
position_size = 0.5        # 50% 仓位
leverage = 4.0             # 4x 杠杆
exposure = 2.0             # 200% 暴露
stop_loss = 0.02           # 2% 止损
trailing_stop = 0.03       # 3% 移动止损
take_profit = 0.04         # 4% 止盈
ema_fast = 50              # 快速 EMA
ema_slow = 200             # 慢速 EMA

# 风控参数
max_drawdown = 0.25        # 最大回撤 25%
consecutive_loss_limit = 5 # 最大连败 5 次
```

---

## SMC 策略逻辑

### 信号生成
1. **BOS（Break of Structure）** - 趋势突破
2. **Order Block** - 机构买卖区
3. **FVG（Fair Value Gap）** - 价格缺口
4. **EMA 过滤** - 50 + 200 双均线确认趋势

### 入场条件
- 做多：价格 > 50EMA 且 > 200EMA + 看涨 BOS + 看涨 OB/FVG
- 做空：价格 < 50EMA 且 < 200EMA + 看跌 BOS + 看跌 OB/FVG

### 出场条件
- 固定止损：入场价 × (1 ± 2%)
- 移动止损：3% 回撤
- 止盈：4%
- **不靠信号反转出场**

---

## 回测结果

### 用户修正版回测（正确）
```
数据：2025-12-26 ~ 2026-06-24（1081 根 4H K线）
总收益：72.57%
最大回撤：-35.41%
胜率：42.6%
交易次数：108
Sharpe：3.04
```

### 我的错误回测（错误）
```
数据：6个月
总收益：103.83%（错误，参数不一致）
最大回撤：-19.95%（错误）
```

### 全量回测（错误逻辑）
```
数据：2019-2026
总收益：-99.99%（账户清零）
原因：forward-fill 导致仓位一直持有
```

---

## 关键教训

### 1. 回测必须和实盘一致
- 参数必须完全相同
- 信号逻辑必须模拟实盘
- 不能用 forward-fill 一直持仓

### 2. 止损逻辑
- 固定止损 vs 结构止损
- 结构止损更合理（OB/FVG 位置）
- 但实现更复杂

### 3. 仓位计算
```
保证金 = 可用余额 × 50%
名义价值 = 保证金 × 4x
合约张数 = 名义价值 ÷ (价格 × 合约面值)
单笔风险 = 名义价值 × 2% = 保证金 × 8%
```

### 4. 移动止损
- 激活价用入场价，不是止损价
- 做多：激活价 = 入场价 × (1 + 1%)
- 做空：激活价 = 入场价 × (1 - 1%)

### 5. 信号频率
- 无冷却期：信号多，交易频繁
- 有冷却期（15根K线）：信号少，交易少
- 实盘和回测要一致

### 6. OKX API 限制
- 每个仓位只能有 1 个 TP/SL 单
- 使用 OCO（One-Cancels-Other）订单类型
- 需要代理访问（中国）

---

## 系统功能

### 已完成
- ✅ SMC 引擎（BOS/OB/FVG 检测）
- ✅ 信号管理（EMA 过滤）
- ✅ 风控管理（仓位/回撤/连败）
- ✅ OKX 交易接口
- ✅ 订单管理（重试/确认）
- ✅ Telegram 通知
- ✅ 持仓监控
- ✅ 系统监控
- ✅ 审计日志
- ✅ Dashboard 面板
- ✅ 数据库（DuckDB）

### 未完成
- ❌ 策略验证失败
- ❌ 实盘未稳定运行
- ❌ 币安接口未测试

---

## 经验总结

### 技术方面
1. 回测引擎要和实盘逻辑完全一致
2. 信号只用于入场，出场靠止损止盈
3. 止损要合理，不能太近也不能太远
4. 杠杆放大收益也放大风险
5. 仓位计算要用可用余额，不是总权益

### 策略方面
1. SMC 策略有逻辑基础，但不是万能
2. 趋势行情赚钱，震荡行情亏钱
3. 胜率 40-60% 是正常范围
4. 盈亏比比胜率更重要
5. 没有永远赚钱的策略

### 心态方面
1. 不要手动干预系统
2. 止损了不要后悔
3. 浮亏不要慌
4. 严格执行计划
5. 接受亏损是交易的一部分

---

## 文件清单

### 核心代码
- `run.py` - 主程序
- `config.py` - 配置
- `engine/smc_engine.py` - SMC 引擎
- `engine/signal_manager.py` - 信号管理
- `engine/risk_manager.py` - 风控
- `trader/okx_trader.py` - OKX 交易
- `trader/order_manager.py` - 订单管理

### 回测相关
- `backtest_smc.py` - 正确的回测脚本（用户版）
- `engine_sltp.py` - 标准回测引擎

### 配置文件
- `config.py` - 策略参数
- `.env` - 环境变量（API 密钥）

### 文档
- `QUANT_ARCHIVE.md` - 本文档
- `LESSONS_LEARNED.md` - 经验教训

---

## 后续建议

如果未来重新尝试量化：

1. **先回测验证** - 不要直接上实盘
2. **小仓位测试** - 先用最小仓位验证
3. **手动监控** - 前几天每笔交易都看着
4. **参数优化** - 用网格搜索或贝叶斯优化
5. **多市场验证** - 不同时间段、不同品种
6. **风险管理** - 单笔风险控制在 2% 以内

---

**归档时间：** 2026-06-26
**状态：** 已停止实盘，代码保留
