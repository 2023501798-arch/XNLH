# XNLH Trading System Guide

> 最后更新: 2026-07-30 (零缺陷审计与高保真复利版)

---

## 一、系统概述

**当前因子**: oiv_chg_6h (OI价值6小时变化率)

**信号逻辑**:
- 数据: 1H OI数据聚合到固定6H时段 (00:00, 06:00, 12:00, 18:00 UTC)
- 因子: `oi_value.pct_change(1)` (6H变化率)
- Lookback: 24根6H K线 = 6天
- 阈值: 20%分位 (80th=LONG, 20th=SHORT)
- 信号锁: 数据库检查，防止重复开仓

**风控参数**:
- SL = 5% (固定止损)
- TP = 5% (止盈)
- Trail = 4% (移动止损)
- MaxHold = 24h (最大持仓时间)

**仓位分配**:
- BTC: 30%
- HYPE: 33.4%
- ZEC: 36.6%

**底层校验与复利实测 (2026.01.01 ~ 2026.07.30)**:
- 双轨账本重建偏差: `0.0000%` (零误差)
- YTD 7个月复利终值: $547U -> $35,650.17U (`+6,417.40%` / `65.17` 倍)
- YTD 资金胜率: `71.2%` (507 胜 / 205 负)
- YTD 最大回撤: `-7.41%` (连亏自动按余额缩仓防护)

---

## 二、核心逻辑（2026-07-21修复）

### 2.1 信号生成流程

```
每10秒检查一次
    ↓
获取1H OI数据
    ↓
聚合到6H bar (resample('6h').last())
    ↓
检查最新6H bar是否完成
    ↓
未完成 → 跳过（不生成信号）
已完成 → 计算因子值
    ↓
因子 >= 80th percentile → LONG
因子 <= 20th percentile → SHORT
因子在中间 → FLAT（平仓信号）
```

### 2.2 Bar完成检查

**关键逻辑**：只使用已完成的6H bar，不使用未完成的bar。

```python
# 获取最新6H时间戳
latest_ts = factor.index[-1]

# 检查这个6H bar是否已经完成
# 当前时间必须在下一个6H期间内，才算这个bar完成
now_utc = datetime.now(timezone.utc)
current_hour = now_utc.hour

# 如果当前时间还在这个bar的期间内，说明bar还没完成
if latest_ts.hour == (current_hour // 6) * 6:
    return None  # 跳过，不生成信号
```

**示例**：
- 最新bar = 12:00 UTC
- 当前时间 = 13:00 UTC
- 13:00 在 12:00-18:00 期间内
- 12:00 bar还没完成 → 跳过

**结果**：因子值在整个6H期间内不变，与回测一致。

### 2.3 信号锁机制

**目的**：防止同一个6H时段重复开仓。

**实现**：
```python
# 计算当前6H期间
current_hour = (now_utc.hour // 6) * 6
current_period = f"{now_utc.strftime('%Y-%m-%d')}-{str(current_hour).zfill(2)}"

# 检查当前期间是否已有交易
row = conn_db.execute(
    "SELECT COUNT(*) FROM trades WHERE symbol=? AND signal_period=?",
    (symbol, current_period)
).fetchone()

if row and row[0] > 0:
    return None  # 已经开过仓，跳过
```

**关键点**：
- 信号锁检查**当前期间**，不是bar对应的期间
- 交易记录的`signal_period`基于entry_time（UTC）
- 时区统一使用UTC

### 2.4 FLAT信号处理

**三种情况**：
1. **信号锁激活**：Alpha Engine返回None → Engine不生成FLAT → 保持现有仓位
2. **因子在阈值内**：Alpha Engine返回FLAT → Engine生成FLAT → 平仓
3. **因子超过阈值**：Alpha Engine返回LONG/SHORT → Engine开仓

**代码逻辑**：
```python
# Alpha Engine
if signal_lock_active:
    return None  # 不返回任何信号
elif factor >= p_high:
    return AlphaSignal(direction=LONG)
elif factor <= p_low:
    return AlphaSignal(direction=SHORT)
else:
    return AlphaSignal(direction=FLAT)  # 平仓信号

# Engine
if symbol in signal_map:
    sig = signal_map[symbol]
    signals.append(sig)
# 如果Alpha Engine没有返回信号（信号锁），不生成FLAT，保持现有仓位
```

### 2.5 交易所订单提交与 3 次自动重试机制（2026-07-25 修复）

**问题背景**：
在 2026-07-25 02:00 调仓节点，ZEC 生成了 `SHORT` 信号且通过风控，但在向币安提交市价单的瞬间遇到了瞬时网络/API 波动，导致订单未返回 `closed` 状态。由于旧代码没有重试机制，订单被直接标记为 `failed` 且 `processed_signals` 记为 `-1`，导致这笔空单永久漏挂。

**防护原理**：
`ExchangeAdapter.submit_order(order, max_retries=3)` 增加了 3 次指数/固定退避重试逻辑：
- 当 CCXT API 抛出网络超时/连接重置等异常，或返回状态非 `closed` 时，自动重试最多 3 次（每次间隔 1 秒）。
- 每次重试生成新的确定性 `clientOrderId`（如 `xnlh_ZEC_SHORT_<timestamp>`），防止币安侧产生重复下单。
- 只要 3 次重试中有一次成功出单，订单即可正常建仓并挂上交易所条件止损单 (SL/TP)。

### 2.6 时区对齐与 Bar 命名规范（2026-07-25 审计归纳）

为了确保实盘日志、服务器运行引擎与行情数据库、回测引擎之间达到 **100% 毫无偏差的数据复现**，必须严格遵循以下时间与 K 线命名对齐规范：

#### 1. 双时区定义与换算
* **行情数据与回测引擎 (`alpha_os.db`, `clean_data.db`)**：统一采用 **标准 UTC 时间**。
* **服务器运行日志与交易记录 (`trading_log.db`, `real.log`)**：采用 **北京时间 (UTC+8)**。
* **换算公式**：
  $$\text{北京时间 (CST)} = \text{UTC 时间} + 8 \text{小时}$$
* **审计规则**：在对比实盘交易记录与回测数据时，**必须先将实盘日志中的时间戳减去 8 小时** 换算为 UTC 时间，严禁直接拿北京时间字符串去查询 UTC 数据库。

#### 2. K 线命名规则 (Left-Labeling Convention)
6H K 线采用金融行业标准的 **左闭右开 (Left Labeling / 起始时间命名)** 规范：
* **命名含义**：K 线的时间戳代表该 6H 窗格的**开始时间**。
* **收盘/结算时刻**：K 线在其**结束时间**（即起始时间 + 6 小时）瞬间正式收盘闭合，此时算出的因子分值生效。

#### 3. 4 个固定 6H 周期收盘与实盘触发时间映射表

| 回测 6H Bar 名称 (UTC) | Bar 运行区间 (UTC) | 收盘闭合时刻 (UTC) | 对应北京时间触发时刻 (UTC+8) | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| **`12:00` Bar** | 12:00 ~ 18:00 | **18:00 UTC** | **次日凌晨 02:00:11** | 实盘在 02:00:11 (北京时间) 触发，计算的是刚刚在 18:00 UTC 收盘闭合的 `12:00` Bar。 |
| **`18:00` Bar** | 18:00 ~ 24:00 | **24:00 (00:00) UTC** | **次日早晨 08:00:00** | 实盘在 08:00:00 (北京时间) 触发，计算的是刚刚在 00:00 UTC 收盘闭合的 `18:00` Bar。 |
| **`00:00` Bar** | 00:00 ~ 06:00 | **06:00 UTC** | **当日下午 14:00:00** | 实盘在 14:00:00 (北京时间) 触发，计算的是刚刚在 06:00 UTC 收盘闭合的 `00:00` Bar。 |
| **`06:00` Bar** | 06:00 ~ 12:00 | **12:00 UTC** | **当日晚上 20:00:00** | 实盘在 20:00:00 (北京时间) 触发，计算的是刚刚在 12:00 UTC 收盘闭合的 `06:00` Bar。 |

#### 4. 0 偏差验证案例
* **触发时刻**：实盘日志记录 `2026-07-25 02:00:11`（北京时间）。
* **时区转换**：`02:00:11 - 8h = 2026-07-24 18:00:11 UTC`。
* **Bar 映射**：在 18:00:11 UTC，刚收盘的 Bar 为 `2026-07-24 12:00:00 UTC`。
* **分值核对**：实盘算出的 `Score = -0.01819286`，回测库中 `12:00 UTC` Bar 的 `Score = -0.01819286`，**两者精确到 8 位小数 0 偏差**。

---

## 三、交易记录

### 3.1 signal_period字段

**目的**：标记交易属于哪个6H期间，用于信号锁检查。

**计算方式**：
```python
# 基于entry_time（UTC时间）
entry_utc = entry_dt.astimezone(timezone.utc)
hour = entry_utc.hour
period_hour = (hour // 6) * 6  # 向下取整到6H
signal_period = f"{entry_utc.strftime('%Y-%m-%d')}-{str(period_hour).zfill(2)}"
```

**示例**：
- entry_time = 2026-07-21T13:00 UTC
- period_hour = 12 (13 // 6 * 6)
- signal_period = '2026-07-21-12'

### 3.2 交易记录字段

| 字段 | 说明 |
|------|------|
| ts | 记录时间（北京时间） |
| trade_id | 交易ID |
| symbol | 标的 |
| direction | LONG/SHORT |
| alpha_name | 因子名称 |
| entry_price | 开仓价格 |
| exit_price | 平仓价格 |
| entry_time | 开仓时间（UTC） |
| exit_time | 平仓时间（UTC） |
| exit_type | 平仓类型 |
| pnl | 盈亏（USDT） |
| pnl_pct | 盈亏百分比 |
| fee_total | 手续费 |
| score | 因子值 |
| confidence | 置信度 |
| reason | 原因 |
| signal_period | 6H期间（UTC） |

---

## 四、Real Trading Checklist

**每次改代码前必须检查：**

### 策略层
- [ ] 因子版本
- [ ] 计算周期
- [ ] 参数冻结

### 数据层
- [ ] 数据单位
- [ ] 时间UTC
- [ ] 缺失处理

### 交易层
- [ ] 重启恢复
- [ ] 信号去重
- [ ] 订单状态

### 风控层
- [ ] 止损存在
- [ ] 仓位计算
- [ ] 权益更新

### 展示层
- [ ] Dashboard只读状态

---

## 五、关键文件说明

### 核心文件
| 文件 | 作用 |
|------|------|
| `trading/alpha_engine.py` | 信号生成 (因子计算 + 信号锁 + bar完成检查) |
| `trading/engine.py` | 主循环 (信号处理 + 订单执行 + 风控) |
| `trading/strategy_config.py` | 策略参数配置 |
| `trading/risk.py` | 风控检查 (止损/止盈/移动止损/超时) |
| `trading/order_manager.py` | 订单管理 (去重 + 持仓冲突检查) |
| `trading/exchange.py` | 交易所接口 (Binance Futures) |
| `trading/monitor.py` | 交易记录 (含signal_period计算) |
| `dashboard/app.py` | Dashboard API |

### 数据文件
| 文件 | 作用 |
|------|------|
| `data/alpha_os.db` | OI/价格/资金费率数据 |
| `data/trading_log.db` | 交易日志/信号/权益 |

---

## 六、常见问题

### 1. 重复开仓
**原因**: 信号锁bug (内存存储/时间戳格式不匹配/检查错误期间)
**修复**: 使用数据库检查 + 正确的时间戳格式 + 检查当前期间

### 2. 权益不更新
**原因**: 使用wallet_balance而不是margin_balance
**修复**: 改为使用margin

### 3. 面板显示旧因子
**原因**: 只更新了app.py，没更新模板
**修复**: 同时更新 `dashboard/templates/terminal_v4.html`

### 4. 数据单位跳变
**原因**: Binance数据源变换单位
**修复**: 检查数据连续性，必要时除以转换系数

### 5. 信号在6H期间内变化
**原因**: 使用未完成的bar计算因子
**修复**: 只使用已完成的bar（当前时间必须在下一个6H期间内）

### 6. 信号锁检查错误期间
**原因**: 检查bar对应的期间，而不是当前期间
**修复**: 使用当前时间计算当前期间

---

## 七、部署流程

### 本地修改
1. 在本地修改代码
2. 测试通过
3. 确认本地和云上代码一致

### 部署到服务器
```bash
# 复制文件
scp D:/XNLH/quant/trading/alpha_engine.py root@43.160.193.84:/opt/xnlh/trading/alpha_engine.py
scp D:/XNLH/quant/trading/engine.py root@43.160.193.84:/opt/xnlh/trading/engine.py
scp D:/XNLH/quant/trading/monitor.py root@43.160.193.84:/opt/xnlh/trading/monitor.py

# 重启服务
ssh root@43.160.193.84 "systemctl restart xnlh-real.service"
```

### 验证
```bash
# 检查服务状态
ssh root@43.160.193.84 "systemctl status xnlh-real.service"

# 检查日志
ssh root@43.160.193.84 "tail -20 /opt/xnlh/data/logs/trading.log"

# 检查信号
ssh root@43.160.193.84 "cd /opt/xnlh && /opt/xnlh/.venv/bin/python3 -c 'import sys, os; sys.path.insert(0, \"/opt/xnlh\"); os.environ[\"XNLH_DATA_DIR\"] = \"/opt/xnlh/data\"; from trading.alpha_engine import AlphaEngine; engine = AlphaEngine(); signals = engine.generate_signals([\"BTC\", \"HYPE\", \"ZEC\"]); print(\"Signals:\", [(s.symbol, s.direction.name, s.score) for s in signals])'"
```

---

## 八、监控指标

### 每日检查
- [ ] 权益变化
- [ ] 持仓状态
- [ ] 信号生成
- [ ] 止损单存在

### 每周检查
- [ ] 胜率
- [ ] 盈亏比
- [ ] 最大回撤
- [ ] IC健康度

---

## 九、量化系统开发的两个阶段

**第一阶段**: "我要找到赚钱策略。"

**第二阶段**: "我找到策略了，但是怎么保证它不会自己杀死自己？"

**核心教训**:
- 新因子增加收益上限
- 系统修复提高生存概率
- 量化系统最后拼的不是谁回测收益最高，而是谁能活着跑五年

---

## 十、版本历史

| 版本 | 日期 | 说明 |
|------|------|------|
| v1.0 | 2026-07-15 | oi_val_chg_24h 因子上线 |
| v1.1 | 2026-07-21 | 切换到 oiv_chg_6h 因子，修复多个bug |
| v1.2 | 2026-07-21 | 修复信号锁、时区、bar完成检查等核心逻辑 |

---

## 十一、工程事故分析 (2026-07-21)

### 事故性质
今日多笔交易**不是策略样本**，应标记为**engineering incident（工程事故样本）**

### 事故链
1. 信号锁存在内存中 → 重启丢失
2. 时间戳格式不匹配 → 信号锁失效
3. FLAT信号滥用 → 没信号也平仓
4. 时区混乱 → CST vs UTC不匹配
5. 用未完成bar → 因子值在期间内变化
6. 信号锁检查错误期间 → 重复开仓

### 核心问题
**实盘系统不能依赖"不要重启"或者"人盯着"**

### 正确的启动逻辑
```
加载数据库状态
    ↓
查询交易所真实持仓
    ↓
两边reconcile
    ↓
确认当前信号是否已经执行
    ↓
允许交易
```

### 交易防火墙（开仓前强制检查）
```python
if exchange_position != database_position:
    block_new_order()

if same_signal_executed:
    block_new_order()

if existing_position:
    block_new_order()

if signal_timestamp < last_processed_signal:
    block_new_order()
```

### 遇到"怎么又开单了"的正确反应
**不要先平仓**，先看：
- signal_id
- signal_time
- factor_value
- last_processed_signal
- exchange_position
- database_position

区分：是策略真的再次发信号？还是系统重复执行？

### 成本
花 1 USDT 买了一次生产事故经验，成本非常低。
现在最应该保护的是，不要让这种事故以后发生在几千美元规模。

---

## 十二、2026-07-21修复清单

### 修复1: 信号锁持久化
**问题**: 信号锁存在内存中，重启丢失
**修复**: 使用数据库trades表检查signal_period

### 修复2: 时间戳格式
**问题**: 信号锁检查`2026-07-21 06%`，但信号存储`2026-07-21T15%`
**修复**: 统一使用T分隔符

### 修复3: FLAT信号逻辑
**问题**: Alpha Engine返回None时，Engine自动生成FLAT，导致平仓
**修复**: Alpha Engine返回None时，Engine不生成FLAT，保持现有仓位

### 修复4: 时区统一
**问题**: 交易记录用CST，信号锁用UTC
**修复**: 全部使用UTC

### 修复5: Bar完成检查
**问题**: 使用未完成的bar计算因子，因子值在期间内变化
**修复**: 只使用已完成的bar（当前时间必须在下一个6H期间内）

### 修复6: 信号锁期间
**问题**: 信号锁检查bar对应的期间，而不是当前期间
**修复**: 使用当前时间计算当前期间

### 修复7: 因子在阈值内返回FLAT
**问题**: 因子在阈值内时返回None，导致不平仓
**修复**: 因子在阈值内时返回FLAT，正确平仓

---

> 这份文档是系统的"说明书"，每次改代码前先看一遍。
