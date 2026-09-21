---
doc_id: MOD-003
title: 即插即用量化因子开发指南
type: module
status: active
owner: quant-team
created_utc: 2026-09-07T00:00:00Z
updated_utc: 2026-09-11T06:42:00Z
supersedes: null
related:
  - quant/trading/README.md
---

# XNLH 即插即用量化因子开发指南 (Pluggable Factor Guide)

> **最后核验**: 2026-09-21

> **⚠ 现状（2026-09-21）**: 生产信号执行已由 Rust 承担（`signal-builder::BreakoutFactor`）。
> 本指南的 Python 因子框架**现役用途 = 面板展示 / 研究沙盒 / 同源对账**（`FactorRegistry` 由面板与沙盒引用）。
> 新因子若要进生产，须**移植进 Rust 信号层**并过双引擎同源对账（`compare_rust_py` / `compare_rolling_rust_py`）。

> **核心设计哲学**: 策略逻辑 (Alpha) 具有生命周期与时效性，但**执行基础设施 (Execution Infrastructure)** 是永恒的。
> 在 XNLH 系统中，更换或新增策略因子**严禁触碰交易引擎、订单状态机、风控层或数据库底座**。
> 开发者只需编写纯计算函数，装上即可生效，拔下即可下线。

---

## 一、 极简开发 3 步走

### 第一步：创建因子文件
在 `quant/trading/factors/` 目录下新建 Python 文件，如 `my_alpha.py`。
直接复制 [`quant/trading/factors/template_factor.py`](file:///d:/XNLH/quant/trading/factors/template_factor.py) 作为起点。

### 第二步：继承 `BaseFactor` 并注册
使用 `@FactorRegistry.register` 类装饰器，实现 `compute_signal` 与批量回测 `compute_signals_df` 纯函数：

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

> [!WARNING]
> **生产准入与选股适配前置铁律**:
> 任何新因子严禁在未经准入前直接替换生产 `TRADING_FACTOR`！
> 1. 新因子必须在 `quant/research/` 跑通四道准入门禁；
> 2. 现役选股池是根据 `dual_mode_1h` 的历史收益适配生成的。新因子必须等待 **T-19** 选股评估接口解耦后，生成专属于该因子的标的池，方可真正上线运行。

### 方式 A：无缝接入实盘/模拟盘 (`AlphaEngine`)
完成沙盒验证并具备专属选股池后，在环境变量或启动配置中指定因子名称：
```bash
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
| **`RiskController`** | 账户最大回撤监控、单日亏损硬停机、连亏 6 笔熔断、并发上限 (`max_positions=5`) |
| **`PortfolioManager`**| 全仓 2.0x CROSS 杠杆、等权 20% 保证金切分、5 标的满额并发管理 |
| **`ExitRules`** | Plan C 1.5% 动态保本损、3% 硬止损、3 小时超时出场与 EOD 闭盘强制平仓 |
| **`StatePersistence`** | 关键交易状态立即持久化至 SQLite (`trading_log.db`)，崩溃瞬间恢复 |
| **`DailyReport`** | 每日自动产出 PnL 归因报表与 Telegram 告警实时推送 |

---

## 四、 铁律与约束

1. **纯计算原则 (Pure Function)**: `compute_signal` 严禁发起任何外部网络请求、写入数据库或修改全局状态。
2. **防未来函数 (Look-Ahead Guard)**: 必须剔除当前小时正在走的未闭合 K 线，只在闭合的 Bar 上做决策。
3. **UTC 时间统一**: 信号的时间戳 `timestamp` 统一为 UTC 时间，且为该 Bar 收线时刻。
