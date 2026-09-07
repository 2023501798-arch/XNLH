# XNLH 即插即用量化因子开发指南 (Pluggable Factor Guide)

> **核心设计哲学**: 策略逻辑 (Alpha) 具有生命周期与时效性，但**执行基础设施 (Execution Infrastructure)** 是永恒的。
> 在 XNLH 系统中，更换或新增策略因子**严禁触碰交易引擎、订单状态机、风控层或数据库底座**。
> 开发者只需编写纯计算函数，装上即可生效，拔下即可下线。

---

## 一、 极简开发 3 步走

### 第一步：创建因子文件
在 `quant/trading/factors/` 目录下新建 Python 文件，如 `my_alpha.py`。
直接复制 [`quant/trading/factors/template_factor.py`](file:///d:/XNLH/quant/trading/factors/template_factor.py) 作为起点。

### 第二步：继承 `BaseFactor` 并注册
使用 `@FactorRegistry.register` 类装饰器，实现 `compute_signal` 纯函数：

```python
from trading.factor_base import BaseFactor, FactorRegistry
from trading.models import AlphaSignal, Direction

@FactorRegistry.register
class MyAlphaFactor(BaseFactor):
    @property
    def name(self) -> str:
        return "my_alpha"  # 全局唯一标识符

    @property
    def min_history_bars(self) -> int:
        return 48          # 最少需要的历史 1H K 线根数

    def compute_signal(self, symbol, ohlcv_df, params=None) -> Optional[AlphaSignal]:
        # 1. 读取 ohlcv_df 计算你的技术指标或模型特征
        # 2. 产生 Direction.LONG / Direction.SHORT / Direction.FLAT
        # 3. 返回 AlphaSignal 对象 (包含方向、置信度、动态止损价 sl_price 等)
        ...
```

### 第三步：在 `__init__.py` 中引入
在 [`quant/trading/factors/__init__.py`](file:///d:/XNLH/quant/trading/factors/__init__.py) 中加入一行：
```python
from trading.factors.my_alpha import MyAlphaFactor
FactorRegistry.register(MyAlphaFactor())
```

---

## 二、 如何激活新因子？

### 方式 A：无缝接入实盘/模拟盘 (`AlphaEngine`)
在环境变量或启动配置中，只需修改因子名称：
```bash
# 环境变量指定
export TRADING_FACTOR="my_alpha"
python quant/run_real.py
```
或者在代码中实例化：
```python
from trading.alpha_engine import AlphaEngine
engine = AlphaEngine(factor_name="my_alpha", factor_params={"my_param": 10})
```

### 方式 B：监控看板自动适配 (`Dashboard`)
监控看板的 `/api/overview` 与 `/api/engine_config` 会通过 `FactorRegistry.get(...)` 自动读取该因子的元数据、当前生效信号与参数展示，**前端无需任何手工修改**。

---

## 三、 你“免费”继承的 85% 交易基础设施

编写因子时，你**完全无需实现**以下任何功能，底层基础设施会自动为你托管：

| 基础设施模块 | 托管功能 |
| :--- | :--- |
| **`OrderManager`** | 幂等 Cloid 追踪、丢包终态反查、部分成交撮合与手续费分摊 |
| **`RiskManager`** | 账户最大回撤熔断 (Drawdown)、单日亏损硬停机 (DailyLoss)、杠杆限制 |
| **`Execution`** | Hyperliquid L1 市价激进滑点单、逐仓隔离、统一账户资金兜底 |
| **`ConditionOrders`** | 自动向交易所提交 Mark Price 条件止损单 (SL Trigger Market) |
| **`StatePersistence`** | 关键交易状态立即持久化至 SQLite WAL，崩溃瞬间恢复 |
| **`DailyReport`** | 每日 00:00 UTC 自动产出 PnL 归因报表与 Telegram 告警推送 |

---

## 四、 铁律与约束

1. **纯计算原则 (Pure Function)**: `compute_signal` 严禁发起任何外部网络请求、写入数据库或修改全局状态。
2. **防未来函数 (Look-Ahead Guard)**: 必须剔除当前小时正在走的未闭合 K 线，只在闭合的 Bar 上做决策。
3. **UTC 时间统一**: 信号的时间戳 `timestamp` 统一为 UTC 时间，且为该 Bar 收线时刻。
