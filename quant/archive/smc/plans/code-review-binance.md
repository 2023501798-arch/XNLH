# 代码审查 + 币安接口计划

## 一、代码可靠性审查

### 1. OKXTrader
- 超时可配置（当前硬编码）
- 重试指数退避（当前固定间隔）
- 时间定期重同步（当前只启动同步）

### 2. TradeExecutor
- 下单失败回滚
- 订单轮询等成交
- 防重复下单

### 3. SignalManager
- 信号冷却用时间戳（当前用 index）

### 4. RiskManager
- 连败计数持久化

### 5. Database
- 写入加锁
- schema 版本管理

### 6. Notifier
- 发送失败重试
- 消息过长截断

## 二、压力测试

| 场景 | 测试 |
|------|------|
| 连续100个信号 | 冷却期是否生效 |
| 1秒内多次开仓 | 防重复是否生效 |
| API超时10次 | 重试是否正常 |
| 余额不足 | 优雅失败+通知 |
| 连续5次止损 | 连败保护生效 |
| 并发写入数据库 | 不丢数据不锁死 |

## 三、币安接口

### 架构

```
trader/
├── base_trader.py      # 基类（新增）
├── okx_trader.py       # OKX（继承基类）
├── binance_trader.py   # 币安（继承基类）
└── trade_executor.py   # 交易所切换
```

### 基类方法

```python
class BaseTrader:
    def connect(self) -> bool
    def get_balance(self) -> Dict
    def get_position(self, symbol) -> Dict
    def place_order(self, symbol, side, size, price) -> Order
    def cancel_order(self, order_id) -> bool
    def set_stop_loss(self, symbol, side, size, price) -> Dict
    def set_trailing_stop(self, symbol, side, size, callback) -> Dict
```

### 币安 vs OKX

| 功能 | OKX | 币安 |
|------|-----|------|
| 移动止损 | callbackRatio | callbackRate |
| 仓位模式 | 双向/单向 | 双向/单向 |
| API频率 | 10次/2秒 | 1200次/分钟 |
| 返佣 | 无 | 有 |

### config.py 新增

```python
BINANCE_CONFIG = {
    'api_key': '',
    'api_secret': '',
    'testnet': True,
    'proxy': 'http://127.0.0.1:7892',
}

# 交易所选择
EXCHANGE = 'okx'  # 'okx' 或 'binance'
```

## 四、时间安排

| 阶段 | 内容 | 时间 |
|------|------|------|
| 1 | 代码审查+修复 | 2h |
| 2 | 压力测试 | 1h |
| 3 | 币安接口实现 | 2h |
| 4 | 集成测试 | 1h |

总计约 6 小时
