# 开仓请求结果不确定、部分成交及重启恢复离线核查报告

> **工单编号**: `T-AUD-20261018-OPEN-LIFECYCLE`  
> **核查环境**: WSL (Ubuntu-24.04), 独立分支 `agy/T-AUD-20261018-open-lifecycle`, 基于基线 `origin/main@4f03675`  
> **核查人员**: agy  
> **核查日期**: 2026-10-18  
> **核查范围**: 离线源码推演与基于真实生产函数、Broker mock 及私有 SQLite 的定向用例验证；不修改业务代码，不运行全量门禁，不连接生产，不读取生产库与凭据。

---

## 1. 核心核查结论汇总

| 序号 | 核心核查问题 | 判定结论 | 关键机制与影响摘要 |
|---|---|---|---|
| **Q1** | **交易所已接受/成交但请求超时，下一轮是否重复开仓？** | **同进程防重有效；存在死锁与状态丢失两项严重缺陷** | 发单前植入内存 `in_flight_entries` 锁槽，同进程下轮次因 `has_pending_fill` 严格拦截，**不重复开仓**。<br>**缺陷 A**：若交易所**未成交**（IOC 流单）且响应超时，锁槽永不释放，该标的在重启前**永久死锁**无法再开仓；<br>**缺陷 B**：若交易所**实际成交**，超时跳过建仓后处理，`k_sl_pct`、`k_entry_time`、`position_opened` 均未落盘，后续补挂 SL 降级退化为 `FIXED_SL`（3%），丢失更紧结构止损。 |
| **Q2** | **部分成交后，是否按实际成交数量记账和挂保护？** | **限定范围通过** | 对于 IOC 订单，Hyperliquid 返回的 `total_sz` 即为实际成交数量。`evaluate_entries` 取 `actual_fill_sz` 写入 `HlPosition`、`event_log`，并按该数量传入 `arm_exchange_sl`；后续 `ensure_exchange_sls` 亦按 `pos.size.abs()` 挂设。若返回 `Resting` 或未确认终态，代码将其视作 `other` 仅占槽位，不伪造数量。 |
| **Q3** | **请求发送后、响应确认前退出，重启能否找回订单？** | **无法找回订单身份；持仓可找回但存在计时与止损漂移** | 开仓请求发出前**未向 SQLite 登记任何在途订单标记**，`in_flight_entries` 仅存内存。重启后无法得知此前发过该单。<br>若交易所未成交，无持仓影响；若交易所已成交，重启后由 `ensure_exchange_sls` 兜底补挂止损。<br>**缺陷**：因开仓元数据未落盘，补挂退化为 3% 硬止损，`resolve_entry_time` 兜底为重启时间当前值，已持仓时长清零，3h 超时出场被动顺延。 |
| **Q4** | **成交确认后、持仓或止损身份落盘前退出，重启如何恢复？** | **分阶段恢复；STOP-03 机制有效覆盖止损在途窗口** | - 若在影子键（`k_entry_time`、`k_sl_pct`）落盘前崩溃：同 Q3 状态；<br>- 若在影子键落盘后、挂 SL 前崩溃：重启后 `resolve_entry_time` 精确恢复历史开仓时间，`ensure_exchange_sls` 读取 `k_sl_pct` 挂出正确档位止损；<br>- 若在 `arm_exchange_sl` 发送中崩溃：STOP-03 的 `k_sl_inflight` 成功留底，重启由 `reconcile_inflight_sls` 找回并原子转正。 |
| **Q5** | **查询失败、429、降级或旧缓存，是否误判为未成交或空仓？** | **全部严格防御通过** | - `get_positions()` 返回 Err 时，主循环与入场入口通过 `?` 立即中断，绝不将报错视为空仓；<br>- 429 或部分 DEX 失败时，`positions_degraded()` 置 true；`update_cached_positions` 不清空缺失 DEX 标的，`reconcile_external_closes` 跳过，`evaluate_entries` 绝对拦截，`run_once` 空仓收尾守卫拦截。 |

---

## 2. 场景逐项深入分析与验证证据

### 场景 1: 交易所已接受或成交，但请求超时，下一轮是否重复开仓？

#### 2.1 源码实现分析
- **订单发送前锁定**: [`quant-rs/bins/xnlh-real/src/engine.rs#L1546`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1546)
  ```rust
  self.in_flight_entries.insert(sym.to_string());
  let place_res = if !self.dry_run {
      self.broker.place_order(order_intent).await
  } else { ... };
  ```
- **超时异常分支处理**: [`quant-rs/bins/xnlh-real/src/engine.rs#L1658-L1665`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1658-L1665)
  ```rust
  Err(e) => {
      let err_msg = e.to_string();
      let rejected = e.downcast_ref::<hl_client::OrderRejected>().is_some();
      if rejected {
          self.in_flight_entries.remove(sym);
      } else {
          occupied.insert(sym.clone());
      }
      ...
      continue;
  }
  ```
  网络超时、DNS 错误、502/504 等均非 `OrderRejected`，因此 `self.in_flight_entries` 中保留 `sym`。
- **下一轮次锁槽防重**: [`quant-rs/bins/xnlh-real/src/engine.rs#L1355-L1363`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1355-L1363)
  ```rust
  let has_pending_fill = self.in_flight_entries.contains(sym);
  let block_reason = if degraded {
      Some("Positions view degraded (DEX query failed)")
  } else if is_held {
      Some("Already holding position")
  } else if has_pending_fill {
      Some("Pending fill lock active (awaiting confirmation)")
  ...
  ```
- **成交对账释放与持仓拦截**: [`quant-rs/bins/xnlh-real/src/engine.rs#L1836-L1840`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1836-L1840)
  ```rust
  for p in positions {
      if p.size.is_finite() && p.size.abs() > 1e-8 {
          self.in_flight_entries.remove(p.symbol.as_str());
      }
  }
  ```
  一旦交易所持仓查询 `get_positions()` 返回实际持仓，标的移出 `in_flight_entries`，同时 `held_symbols.contains(sym)` 为 true，转由 `Already holding position` 拦截。因此在同进程生命周期内，**绝不重复开仓**。

#### 2.2 确认的缺陷与严重性
1. **缺陷 A（未成交超时死锁槽位）**:
   若开仓请求发往交易所时在传输层超时，且交易所端该 IOC 订单因滑点超出未成交而流单取消，交易所无持仓。由于该错误非 `OrderRejected`，`self.in_flight_entries` 永不释放！
   - **影响面**: 该标的在后续轮次（甚至数小时、数天后）将永久被 `Pending fill lock active (awaiting confirmation)` 拦截，**直至进程重启前永远无法再开仓**。
2. **缺陷 B（成交确认后本地状态断档与止损退化）**:
   若交易所端实际成交，但 HTTP 响应由于网络抖动超时，控制流直接进入 `Err(e)` 分支并 `continue`，跳过了行 1686~1775：
   - `position_opened` 事件未写入 `event_log`；
   - `k_entry_time`、`k_entry_px`、`k_peak`、`k_sl_pct` 未写入 `shadow_state`；
   - 开仓即刻的第一道防线 `arm_exchange_sl` 未执行。
   - **影响面**: 虽然后续循环的 `ensure_exchange_sls` 能在读到持仓后补挂止损，但由于 `k_sl_pct` 未落盘，行 2569 只能退化为硬编码 `FIXED_SL`（3.0%），**使得原本可能要求的 1.2%~2.0% 紧密结构止损失效，放大了潜在亏损敞口**；且 `resolve_entry_time` 退化为当前时刻，扰乱了 3h 超时出场逻辑。

#### 2.3 真实测试验证
- **测试用例**: `test_audit_case1_entry_timeout_and_inflight_lock`
- **执行输入**: 标的 `XYZ-ARM`，模拟 `place_order` 返回 `Err(transport timeout awaiting fill)`。
- **输出断言**:
  - 轮次 1 报错后 `engine.in_flight_entries.contains("XYZ-ARM")` 为 true；
  - 轮次 2 相同信号触发时，下单总请求数保持 1，日志输出 `[Entry] Signal for XYZ-ARM BLOCKED | Reason: Pending fill lock active (awaiting confirmation)`；
  - 注入已成交持仓后，`in_flight_entries` 被释放，轮次 3 拦截原因转为 `Already holding position`；
  - 反向死锁复现：标的 `XYZ-DEAD` 发单超时且未成交，时间向前推进 5 小时后再次评估，依然被 `Pending fill lock active` 拦截；
  - 反向降级复现：超时成交标的缺少 `k_sl_pct` 与 `k_entry_time`，`ensure_exchange_sls` 补挂的止损价严格为 `194.0`（3% 档位），而非结构止损价。

---

### 场景 2: 部分成交后，是否按实际成交数量记账和挂保护？

#### 2.1 源码实现分析
- **订单类型与成交确认**:
  - 入场委托类型为 IOC 限制单：[`quant-rs/bins/xnlh-real/src/engine.rs#L1543`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1543)
    `kind: OrderKind::Limit { tif: OrderTif::Ioc }`
  - Hyperliquid 撮合引擎对 IOC 订单若未能全额成交，只成交能匹配的部分，剩余部分立刻自动取消，返回终态 `Filled` 并附带实际 `total_sz`。
  - 解析实际成交数量：[`quant-rs/bins/xnlh-real/src/engine.rs#L1570-L1631`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1570-L1631)
    ```rust
    OrderOutcome::Filled { avg_px, total_sz, .. } => {
        let fill_size = total_sz.parse::<f64>().ok().filter(|v| v.is_finite() && *v >= 0.0);
        let Some(f_sz) = fill_size else { ... };
        ...
        (f_sz, f_px)
    }
    ```
- **实际数量记账与挂保护**:
  - 持仓大小赋值：`new_position.size = if is_long { actual_fill_sz } else { -actual_fill_sz };`（行 1690）；
  - 落盘事件记录：`db::insert_event(..., "position_opened", ..., json!({ "entry_px": entry_fill_px, "size": actual_fill_sz }))`（行 1749）；
  - 止损挂设数量：`self.arm_exchange_sl(sym, sl_dir, sl_px, actual_fill_sz, now).await;`（行 1770）；
  - 循环后续巡检：`ensure_exchange_sls` 取 `pos.size.abs()` 传入 `arm_exchange_sl`（行 2603）。
- **未决终态防御**:
  若 outcome 为 `Resting` 或 `WaitingForFill`（行 1633），进入 `other` 分支，保留槽位占用 `occupied.insert(sym.clone())`，标记状态为 `PENDING`，**不创建伪造数量的持仓，亦不挂设错误数量的止损单**。

#### 2.2 真实测试验证
- **测试用例**: `test_audit_case2_partial_fill_accounting_and_protection`
- **执行输入**: 标的 `XYZ-ARM`，委托计算名义数量 2.0，模拟交易所部分成交返回 `Filled { oid: 8888, avg_px: "200.5", total_sz: "0.35" }`。
- **输出断言**:
  - `cached_positions` 持仓 `size` 严格为 `0.35`；
  - `event_log` 中 `position_opened` 记录 `{"entry_px":200.5,"size":0.35}`；
  - 交易所侧首笔 SL 订单委托 `quantity` 严格为 `0.35`；
  - 后续价格漂移换防时，`ensure_exchange_sls` 发出的新 SL 委托 `quantity` 亦严格为 `0.35`；
  - 反向用例：模拟返回 `WaitingForFill`，验证未产生持仓记录，未写 `position_opened` 事件。

---

### 场景 3: 请求发送后、响应确认前退出，重启能否找回订单？

#### 2.1 源码实现分析
- **发单前无持久化**:
  [`quant-rs/bins/xnlh-real/src/engine.rs#L1523-L1546`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1523-L1546) 生成 `cloid` 后直接插入内存 `self.in_flight_entries`，未向 SQLite（如 `shadow_state` 或在途表）写入任何关于该开仓意图的记录。
- **崩溃重启后事实**:
  - `in_flight_entries` 丢失，新引擎启动时为空；
  - 引擎对开仓意图没有任何持久化记忆。
- **重启后持仓发现与止损兜底**:
  - 若交易所未成交：无持仓，无负面状态残留；
  - 若交易所已成交：启动后首轮 `broker.get_positions()` 查询将发现该持仓并载入 `cached_positions`；随后的 `ensure_exchange_sls` 会检测到该标的缺少 `sl_cloid`，从而向交易所补挂止损。
- **确认的缺陷（重启状态漂移）**:
  1. **结构止损丢失**: 因崩溃前未持久化 `k_sl_pct`，`ensure_exchange_sls` 兜底回退为 `FIXED_SL`（3.0%），原始信号计算的紧密结构止损丢失；
  2. **持仓计时重置**: `resolve_entry_time` 依次查询 `shadow_state:entry_time` 与 `event_log:position_opened`，因崩溃前两者均未落库，只能回退至**启动时刻当前值**作为开仓时间，已持仓时长归零。若标的原已持仓 2.5 小时，重启后必须重新等待 3 小时才触发超时出场，**导致持仓被动延长至 5.5 小时**；
  3. **去重保护缺失**: 当天 `k_last_signal_hour` 缺失，平仓后若仍在同日可能被重复触发。

#### 2.2 真实测试验证
- **测试用例**: `test_audit_case3_crash_after_send_before_ack`
- **执行输入**: 模拟请求发出后崩溃，SQLite 留空；重启后 `get_positions` 发现持仓（时间过去 150 分钟 = 2.5 小时）。
- **输出断言**:
  - 重启后 `in_flight_entries` 为空；
  - `ensure_exchange_sls` 成功为持仓补挂止损，但补挂价格严格为 `194.0`（3% 档位），证实 `k_sl_pct` 缺失导致结构止损丢失；
  - `resolve_entry_time` 返回开仓时间为 `restart_now`，`held_hours` 返回 `0`，证实持仓时间被重置；
  - `k_last_signal_hour` 为 None，证实去重标记丢失。

---

### 场景 4: 成交确认后、持仓或止损身份落盘前退出，重启如何恢复？

#### 2.1 源码实现分析
在成交确认到止损挂设之间，存在数个独立的分步执行点：
1. 行 1701: `self.update_cached_positions(&[new_position], true)` (内存更新)；
2. 行 1715~1741: 依次写入 `last_sig`、`peak`、`entry_time`、`entry_px` 到 `shadow_state`（4 次独立非事务 SQL）；
3. 行 1743~1750: 写入 `position_opened` 到 `event_log`；
4. 行 1759~1767: 写入 `k_sl_pct` 到 `shadow_state`；
5. 行 1769~1774: 调用 `self.arm_exchange_sl`（网络发单与原子交接）。

- **恢复表现（视崩溃时机而定）**:
  - **若在步骤 2 之前崩溃**: 表现同场景 3；
  - **若在步骤 4 之后、步骤 5 之前崩溃**:
    `entry_time` 与 `k_sl_pct` 均已落盘。重启后 `resolve_entry_time` 从 `k_entry_time` 恢复精确历史开仓时间（计时不重置）；`ensure_exchange_sls` 从 `k_sl_pct` 恢复精确结构止损百分比，挂出正确止损单；
  - **若在步骤 5 执行期间崩溃（网络请求 await 期间退出）**:
    STOP-03 建立的防御机制生效：`arm_exchange_sl` 在网络请求前已写入 `k_sl_inflight`；重启后引擎由 `reconcile_inflight_sls` 对照 `get_open_orders()`，若已在链上则原子转正为 `k_sl_cloid`，若不在链上则安全清理并由 `ensure_exchange_sls` 重新挂设。

#### 2.2 真实测试验证
- **测试用例**: `test_audit_case4_crash_after_fill_before_sl_arming`
- **执行输入**:
  - 子用例 A: 预设 `k_entry_time`（2 小时前）、`k_sl_pct=0.015`（1.5%），模拟在步骤 5 之前退出并重启；
  - 子用例 B: 预设 `k_sl_inflight`，模拟在 `arm_exchange_sl` 中断并重启。
- **输出断言**:
  - 子用例 A: `resolve_entry_time` 准确返回已持仓 2 小时；`ensure_exchange_sls` 补挂止损价精确为 `197.0`（1.5% 档位，非 3% 兜底）；
  - 子用例 B: `reconcile_inflight_sls` 成功在挂单中识别出在途单，并原子提升为 `k_sl_cloid`，在途标记被安全清理。

---

### 场景 5: 查询失败、429、降级或旧缓存，是否把未知状态误判成未成交或空仓？

#### 2.1 源码实现分析
- **网络/HTTP 500 异常传播**:
  - `run_once` [`quant-rs/bins/xnlh-real/src/engine.rs#L340`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L340):
    `let mut positions = self.broker.get_positions().await?;`
  - `evaluate_exits_and_risk` [`quant-rs/bins/xnlh-real/src/engine.rs#L708`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L708):
    `let positions = self.broker.get_positions().await?;`
  查询失败抛出 Err 时，整个周期通过 `?` 立即中断返回，**绝不进入清仓、平仓或开仓逻辑**。
- **429 与部分 DEX 查询失败的降级机制**:
  - `hl-client` 遇到 429 或单 DEX 失败时，将剩余 DEX 标记未决，进入退避并置 `positions_degraded = true`（[`client.rs#L840, L946`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/crates/hl-client/src/client.rs#L840)）；
  - `update_cached_positions`: 当 `degraded == true` 时，**仅合并非空持仓，绝不从缓存中移除缺失标的**（[`engine.rs#L1820-L1835`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1820-L1835)）；
  - `reconcile_external_closes`: 入口硬守卫 `if self.broker.positions_degraded() { return Ok(()); }`，**绝不误判外部平仓，绝不误删影子键与止损单**（[`engine.rs#L2631`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L2631)）；
  - `evaluate_entries`: 入口拦截 `if degraded { Some("Positions view degraded (DEX query failed)") }`，**绝不盲目开新仓**（[`engine.rs#L1357`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1357)）；
  - `run_once`: `if positions.is_empty() && !degraded` 守卫，`degraded` 为 true 时跳过，**绝不误判为空仓并清理止损追踪器**（[`engine.rs#L360`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L360)）。

#### 2.2 真实测试验证
- **测试用例**: `test_audit_case5_query_failure_and_429_degraded_guards`
- **执行输入**: 模拟 `get_positions` 抛错、模拟 429/降级状态下返回空列表、模拟降级下触发开仓信号。
- **输出断言**:
  - 抛错时 `cached_positions` 原持仓完好无损；
  - 降级返回空列表时，`update_cached_positions` 保留旧持仓（`cached_positions.len() == 1`）；
  - 降级下 `reconcile_external_closes` 返回 Ok 且 `k_sl_cloid` 保持完好；
  - 降级下 `evaluate_entries` 被 `Positions view degraded` 拦截，发单数为 0。

---

## 3. 确认为系统缺陷的项目及最小修复方案

在本轮排查中，通过反向测试证实了 **3 处真实存在的执行与恢复缺陷**：

### 缺陷 1: 开仓发单超时未成交导致内存锁槽永久死锁 (P1)
- **现象**: 真实网络超时但交易所未成交（IOC 过期流单）时，标的永久滞留在 `self.in_flight_entries`，进程不重启该标的永远无法再开仓。
- **根因**: [`engine.rs:1660`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1660) 仅在 `rejected == true` 或 `f_sz <= 0.0` 时从 `in_flight_entries` 中 remove。网络超时进入 `Err(e)`，未做超时计时，无过期解封机制。
- **最小修复方案**:
  将 `in_flight_entries: HashSet<String>` 改造为携带发单时刻的时间戳映射 `in_flight_entries: HashMap<String, DateTime<Utc>>`。
  当 `now - insert_time >= 120s`（与缓存延迟及 IOC 预期窗口一致）且经过多次可信持仓查询确认无仓位时，自动过期解封该锁槽。

### 缺陷 2: 开仓发单超时但成交导致元数据全部丢失与止损退化 (P1)
- **现象**: 真实网络超时但交易所实际成交时，行 1686~1775 全部被跳过，导致 `k_sl_pct`、`k_entry_time`、`k_entry_px`、`position_opened` 均未写入。后续 `ensure_exchange_sls` 补挂止损只能退化为硬编码 3%，丢失更紧结构止损；且开仓时间被清零重置。
- **根因**: 建仓元数据落盘与即刻挂 SL 绑定在 `place_order` 的同步 Ok 返回路径中。一旦网络超时，虽然交易所可能已成交，但引擎不再执行元数据补救。
- **最小修复方案**:
  在发单前将意图（标的、方向、`sl_pct`、`bar_time`、`cloid`）登记至 SQLite 临时在途意图表；当主循环或对账发现新持仓且无本地元数据时，优先从该在途意图表中原子提取并恢复 `k_sl_pct` 与 `k_entry_time`，避免退化为 3% 硬止损。

### 缺陷 3: 开仓元数据写入缺乏事务保护 (P2)
- **现象**: [`engine.rs:1715-1741`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/engine.rs#L1715-L1741) 的 4 次 `set_shadow_*` 与 1 次 `insert_event` 各自独立执行，无外部事务。若进程在写入第 2 个键后崩溃，数据库留下残缺状态（如存在 `peak` 但缺少 `entry_time`）。
- **最小修复方案**:
  将建仓成功后的影子键与事件写入收拢进单个 SQLite 事务 `tx = self.conn.transaction()?` 中原子提交，保证状态要么全部存在要么全部不存在。

---

## 4. 离线核查测试执行记录

- **测试文件**: [`quant-rs/bins/xnlh-real/src/open_lifecycle_audit_tests.rs`](file:///d:/XNLH-wt/agy-T-AUD-20261018-open-lifecycle/quant-rs/bins/xnlh-real/src/open_lifecycle_audit_tests.rs)
- **测试命令**: `cargo test -p xnlh-real -- test_audit_case`
- **执行结果**: `5 passed; 0 failed; 0 ignored; 0 measured; finished in 0.09s`
- **全量 xnlh-real 单测回归**: `170 passed; 0 failed; 0 ignored; 0 measured; finished in 16.18s`
- **静态代码与格式检查**: `cargo fmt --check && cargo clippy -- -D warnings` 全部通过（0 warning, 0 error）。

---

## 5. 边界与未验证事项声明

1. **未验证生产交易所真实网络超时**: 本轮验证使用 `AuditMockBroker` 模拟网络超时与挂起，未向真实 Hyperliquid 网络制造超时异常；
2. **未修改业务代码**: 本轮为限定范围只读核查，未对 `evaluate_entries` 或 `hl-client` 业务逻辑进行修改，发现的缺陷已给出明确方案并登记；
3. **未运行全量代码门禁**: 严格遵循规程，本轮纯测试核查未运行耗时的 `code_check.py --full` 全量门禁；
4. **未连接生产服务器**: 未连接 `xnlh-aliyun`，未读取生产数据库与凭据，未执行部署或合入 `main`。
