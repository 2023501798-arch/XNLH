# XNLH 系统故障复盘与运维台账 (Incident Log)

> 记录每个 bug 的现象、根因和修复方案

---

## [INC-20260804-01] V14: P1-F 去重锁时序问题

- **发生时间**: 2026-08-04
- **严重程度**: 🔴 高 (下单失败时锁死本周期)
- **影响范围**: 信号去重锁在下单前保存, 若下单失败则本周期无法重试

### 根因
`engine.py` 中 `last_signal_hour_{SYMBOL}` 在下单前就写入 `shadow_state`, 若 CCXT 下单失败返回错误, 该周期已被锁定, 10 秒后下一次轮询因去重锁存在而跳过, 导致信号永久遗漏。

### 修复
将 `last_signal_hour` 保存移到下单成功后, 仅在确认成交后才锁定周期。

---

## [INC-20260804-02] V14: P1-C check_exits 异常未隔离

- **发生时间**: 2026-08-04
- **严重程度**: 🔴 高 (TP/SL 无人监控)
- **影响范围**: run_cycle() 中 check_exits() 若抛异常, 整个 run_cycle 失败, TP/SL 在该周期不被检查

### 根因
`check_exits()` 与信号处理逻辑在同一个 try/except 中, 信号处理异常会导致 check_exits 也不执行。

### 修复
为 `check_exits()` 添加独立的 try/except, 确保即使 run_cycle 其他部分失败, TP/SL 仍然被监控。

---

## [INC-20260803-01] OI 数据单位 Bug

- **发生时间**: 2026-08-03 发现 (自 7/12 起存在)
- **严重程度**: 🔴 严重 (因子完全失效)
- **影响范围**: 7/12 至 8/3 期间 oi_value 存了代币数量而非 USDT 价值

### 根因
`live_data.py` 中 Binance API 返回的 `openInterestAmount` (代币数量) 和 `openInterestValue` (USDT 价值) 字段映射错误, 导致 oi_value 列存储了代币数量。ZEC 的 oi/oi_value 甚至互换。

### 修复
修正字段映射, 增加 `oi_val<=0` 校验, SQL 修复历史数据。

---

## [INC-20260803-02] P0-CRITICAL: 信号去重拦平仓

- **发生时间**: 2026-08-03
- **严重程度**: 🔴 严重 (BTC 多单在 FLAT 信号下不平仓)
- **影响范围**: alpha_engine.py 去重锁返回 None, 拦截 FLAT 平仓信号

### 根因
`alpha_engine.py` 中的去重逻辑在检测到同一周期已开仓后返回 `None`, 但 FLAT 信号也被拦截, 导致持仓无法平仓。

### 修复
- `alpha_engine.py` 永远返回真实信号 (LONG/SHORT/FLAT), 不做去重
- 去重逻辑移到 `engine.py` 的开仓环节
- FLAT 信号不被去重, 反转信号豁免去重

---

## V12 修复摘要 (2026-08-03)

| # | Bug | 影响 |
|---|-----|------|
| V12-1 | API 失败语义: get_positions 返回 {} 而非 None | 引擎无法判断是 API 失败还是真的无持仓 |
| V12-2 | 熔断可靠性: kill_switch 自动复位被绕过 | 冷却期形同虚设 |
| V12-3 | peak_equity 覆盖: 重启时 max() 覆盖已恢复值 | 峰值权益丢失 |
| V12-4 | UTC 统一: datetime.now() 未带 timezone | 时区错配 |
| V12-5 | 配置版本检测: strategy_config 版本不一致 | 回测与实盘参数不匹配 |
| V12-6 | 对账准确性: RECON_ 记录被误计为交易 | 交易统计虚高 |

---

## V13 修复摘要 (2026-08-04)

| # | Bug | 影响 |
|---|-----|------|
| V13-1 | sync_dashboard_state() 双写 DB | 每周期双写 equity/positions/state |
| V13-2 | 乱码注释 (???????) | 中文注释显示为乱码 |

---

## [INC-20260725-01] ZEC 信号开仓失败与 Exchange 自动重试修复

- **发生时间**: 2026-07-25 02:00:11 (UTC 18:00:11)
- **关联标的**: ZEC
- **严重程度**: 🟡 中（信号生成成功但建仓遗漏）

### 1. 现象说明
在 2026-07-25 02:00 调仓节点，`alpha_engine.py` 成功输出了 ZEC 的 `SHORT` 信号，但实盘盘面未开出 ZEC 空单。

### 2. 根因排查
- CCXT `create_market_order` 因瞬时网络波动未返回 `status == 'closed'`
- 旧版 `ExchangeAdapter.submit_order` 无重试逻辑, 立即标记为 `ORDER FAILED`
- 随后每 10 秒轮询跳过该信号, 空单永久遗漏

### 3. 修复方案
1. **重试机制**: `submit_order(order, max_retries=3)` 引入 3 次重试
2. **防重复**: 每次尝试附带基于时间戳的 `clientOrderId`
3. **服务部署**: 已同步至服务器, 无缝重启验证

---

## [INC-20260725-02] HYPE 震荡洗盘出场现象分析

- **发生时间**: 2026-07-24 12:00 ~ 2026-07-25 06:00
- **关联标的**: HYPE
- **现象特征**: 24 小时内连打两次出场

### 分析结论
趋势跟踪策略在横盘无趋势电锯期必须付出的"防守保护费"。4% Trailing SL 成功封死了更深瀑布的风险。
