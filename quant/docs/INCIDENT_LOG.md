# XNLH 系统故障复盘与运维台账 (Incident Log & Changelog)

---

## [INC-20260725-01] ZEC 信号开仓失败与 Exchange 自动重试修复

- **发生时间**: 2026-07-25 02:00:11 (UTC 18:00:11)
- **关联标的**: ZEC
- **严重程度**: 🟡 中（信号生成成功但建仓遗漏）
- **影响范围**: 仅影响当时段 ZEC 空单建立

### 1. 现象说明
在 2026-07-25 02:00 调仓节点，`alpha_engine.py` 成功输出了 ZEC 的 `SHORT` 信号（`score = -0.0182`, `confidence = 0.979`），风控引擎 `risk.py` 审批通过了 0.366 仓位权重。然而实盘盘面未开出 ZEC 空单。

### 2. 根因排查 (Root Cause)
通过提取服务器 `trading_log.db` 未截断日志分析得出：
- 在 18:00:19 提交市价单时，CCXT `create_market_order` 因瞬时网络波动或币安 API 响应异常未立即返回 `status == 'closed'`。
- 旧版 `ExchangeAdapter.submit_order` 未包含任何重试逻辑，出现异常或非闭合状态时立即标记为 `ORDER FAILED`。
- `engine.py` 捕获到失败后，将该时段的 `processed_signals` 标记为 `executed=-1, execution_result='failed'`，导致随后每 10 秒的轮询循环跳过该信号，空单永久遗漏。

### 3. 修复方案 (Fix & Verification)
1. **重试机制**: 在 `trading/exchange.py` 的 `submit_order(order, max_retries=3)` 中引入 3 次重试机制（每次间隔 1 秒）。
2. **防重复逻辑**: 重试时为每次尝试附带基于动态时间戳的 `clientOrderId`，防止币安侧重复扣款挂单。
3. **单元测试**: 编写 `trading/test_exchange_retry.py` 模拟 CCXT 网络超时、非 closed 状态及平仓场景（6/6 测试全部 PASSED）。
4. **服务部署**: 代码已同步至新加坡服务器，`xnlh-real.service` 已完成无缝重启验证。

---

## [INC-20260725-02] HYPE 震荡洗盘出场现象分析

- **发生时间**: 2026-07-24 12:00 ~ 2026-07-25 06:00
- **关联标的**: HYPE
- **现象特征**: 24 小时内连打两次出场（做空被反弹平仓、做多被回踩触发移动止损）。

### 1. 现象说明
用户反馈 HYPE 连续出现回撤损耗（做空被反弹扫平、做多被向下插针触发 4% 移动止损）。

### 2. 根因分析 (Market Regime Analysis)
- HYPE 在近 24 小时属于典型的 **“极端窄幅震荡洗盘行情 (Choppy Regime)”**。
- 07-24 20:00 出现做空信号建空，随后 07-25 02:00 持仓量急拉 +1.3% 触发反转平空开多；
- 开多后清晨盘面迅速向下砸针 4.0%，刚好触及系统的 **4% 动态移动止损 (Trailing SL)** 被自动高位止损平仓。

### 3. 策略应对结论
这是趋势跟踪策略（Trend-Following System）在横盘无趋势电锯期必须付出的“防守保护费”。4% Trailing SL 成功封死了更深瀑布的风险；待横盘突破走单边行情后，系统的 5% 满额止盈将迅速覆盖此类微幅损耗。
