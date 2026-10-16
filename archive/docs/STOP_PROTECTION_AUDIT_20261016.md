# 仓位止损保护失效发现、处理与告警链路离线核查报告

> **工单编号**: T-AUD-20261016-stop-protection  
> **核查时点**: 2026-10-16 11:25:00 UTC  
> **基线主干**: `origin/main @ 0d83c21d8b2d1ae2bc15664bc18ca61cead10a65`  
> **候选分支**: `agy/T-AUD-20261016-stop-protection`  
> **核心原则**: 纯离线核查、不改业务代码与策略、不跑全量门禁、不连生产

---

## 一、核查背景与目标

实盘运行中，最严重的隐性风险是“已持有风险敞口，但交易所侧硬止损保护已失效，而系统对此毫无感知或持续被伪造的正常状态蒙蔽”。  
本轮核查系统梳理并实测 Rust 实盘引擎（`xnlh-real`）、客户端模型层（`hl-client`）、Rust 运维工具（`xnlh-ops`）与 Go 运维对账（`quant-go`）四端在“已有仓位但交易所止损保护失效”时的发现、兜底处理、自愈补挂与告警链路，排查盲区并给出最小处置建议。

---

## 二、场景、入口与已有测试对应矩阵（A ~ G）

| 场景编号 | 场景描述 | 关键涉及代码/入口 | 现有单测/覆盖情况 | 事实核查结论与判定 |
|---|---|---|---|---|
| **A** | 正常多/空仓位，有正确保护单 | `engine.rs:2786` (`confirms_owned_stop`)<br>`engine.rs:356` (`evaluate_exits_and_risk`)<br>`engine.rs:734` (`has_exchange_sl`) | `position_protection_tests.rs:723`<br>`engine.rs:4606` | **【正常受控】** 严格校验方向、数量、触发价与 cloid。`live_exchange_sls` 存活，本地市价止损被正确压制（Single Decider 原则），无争抢挂单。 |
| **B** | 保护单缺失、被撤销或已失效 | `engine.rs:356-385`<br>`engine.rs:743-766` (`stop_exit`)<br>`engine.rs:2056` (`needs_arm`) | `engine.rs:4538` (`test_tops43_..._when_chain_sl_missing`) | **【正常识别与兜底】** 查到 orders 缺单时：`live_exchange_sls` 剔除，`sl_repair_required` 插入，激活本地结构止损软兜底；`ensure_exchange_sls` 触发补挂并重试。 |
| **C** | 标的/方向/数量/触发价/reduce-only/订单归属不匹配 | `engine.rs:2786` (`confirms_owned_stop`)<br>`hl-client/models.rs:69` (`is_protective_trigger`) | `position_protection_tests.rs:741-784` (反例矩阵) | **【严密拦截】** 非 reduce-only 或普通限价单在 `is_protective_trigger` 被拦截；方向反向、数量不足、触发价偏离 >0.1%、他人 cloid 均返回 false，无法冒充有效 SL。 |
| **D** | 查询超时、429、返回不完整；区分“未查到”“查询失败”“已确认没有”；旧 alive 缓存 | `engine.rs:388-393` (`Err(e)` 分支)<br>`engine.rs:2056-2061` (`needs_arm`) | **单测遗漏**：现有单测仅 mock `Ok(vec![])`，未测试 `Err` 分支。 | **【确认缺陷 1】**：① `get_open_orders()` 报错时，`live_exchange_sls` 无限期保持上一轮快照（无 TTL），若单已失效会持续压制本地软止损；② 若重启首轮遇 `get_open_orders()` 报错，`needs_arm` 算为 false，**补挂被跳过**。 |
| **E** | 补挂失败、替换失败、旧单撤销失败 | `engine.rs:1868-1953` (`arm_exchange_sl`)<br>`engine.rs:1957-1975` (`cancel_other_sl_orders`)<br>`engine.rs:2081-2098` | `engine.rs:3652` (`test_tfix19`)<br>`engine.rs:4000` (`test_tobs22`) | ① 补挂失败：遵循 E03 先挂后撤原则，保留旧单与软止损，3 次重试后报警；<br>② **【确认缺陷 2】**：旧单撤销失败时，新单已落库覆写 `sl_cloid`，**旧单在本地失联**，成为交易所悬挂残单。 |
| **F** | 部分平仓或仓位数量变化后，保护数量重新核对 | `engine.rs:2811` (`confirms_owned_stop`)<br>`engine.rs:2056-2061` (`needs_arm`) | 仅测试了仓位 1.0 时订单 2.0 判定有效 (`position_protection_tests.rs:764`) | **【确认缺陷 3】**：仓位减小时（如 10 减到 5），`confirms_owned_stop` 因订单 10 >= 持仓 5 仍判有效；`ensure_exchange_sls` 只比对触发价是否漂移，**不比对数量变化**，不会触发换防，交易所止损单数量持续大于实际仓位。 |
| **G** | 告警链路与独立对账识别缺口 | `engine.rs:1927-1950` (`alert`)<br>`quant-go/pkg/ops/reconcile.go:185-230`<br>`quant-rs/bins/xnlh-ops/src/reconcile.rs:325-343` | `reconcile_test.go` | ① 引擎侧：补挂失败有 300s 节流直报及 Degrade 告警；<br>② **【确认缺陷 4】**：Go 端 `RunReconcile` 与 Rust 端 `xnlh-ops reconcile` 仅以 `open_orders` 为循环主体，**缺少从持仓反向断言保护单存在的逻辑**，有持仓缺止损单时无法发现缺口，Rust 端甚至输出 `[PASS] 链上无任何挂单`。 |

---

## 三、逐项调用链核查证据与实测细节

### 场景 A & C：正常匹配与防冒充契约核查
- **代码位置**: `quant-rs/bins/xnlh-real/src/engine.rs:2786-2829` (`confirms_owned_stop`)、`quant-rs/crates/hl-client/src/models.rs:67-72` (`is_protective_trigger`)
- **执行命令与测试结果**:
  ```bash
  cd quant-rs && cargo test --package xnlh-real --bin xnlh-real test_taud01_owned_stop_matrix
  ```
  - **退出码**: 0
  - **断言结果**: `test engine::tests::test_taud01_owned_stop_matrix ... ok (0.01s)`
- **验证事实**:
  1. `is_protective_trigger`: 要求 `self.is_trigger && self.reduce_only` 必须均为 true。普通限价单与非 reduce-only 订单在第一道关卡即被剔除；
  2. 方向与触发词绑定：多头仓位严格绑定 `side == "A"` 且 `trigger_condition` 包含 `"price below "`；空头仓位严格绑定 `side == "B"` 且包含 `"price above "`；
  3. 归属绑定：`order.cloid` 解析出的 hex 与本地数据库中的 `expected_cloid` 必须完全相等，他人手动挂单或未带凭据的限价单无法冒充；
  4. 触发价精度容差：`(px - expected_stop).abs() / expected_stop <= 0.001`，仅允许 0.1% 漂移。

---

### 场景 B：保护单缺失时的本地软止损接管与补挂
- **代码位置**: `quant-rs/bins/xnlh-real/src/engine.rs:356-385, 743-766, 2056-2084`
- **执行命令与测试结果**:
  ```bash
  cd quant-rs && cargo test --package xnlh-real --bin xnlh-real test_tops43_exchange_sl_alive_check_activates_local_stop_when_chain_sl_missing
  ```
  - **退出码**: 0
  - **断言结果**: `test engine::tests::test_tops43_exchange_sl_alive_check_activates_local_stop_when_chain_sl_missing ... ok`
- **运行日志留底**:
  ```text
  [SL-Guard] WARN: Owned SL missing or incompatible for XYZ-ARM. Local soft stop remains active; replacement preserves the old cloid until new protection is accepted.
  [SL-Guard] Exchange-side SL armed for XYZ-ARM: trigger 97.0000 qty 1.0000
  ```
- **验证事实**:
  当 `get_open_orders()` 成功执行但未找到匹配订单时，`live_exchange_sls` 不包含该标的，`has_exchange_sl` 为 false，本地结构止损（`crossed_structural_stop`）立即解除抑制；随后 `ensure_exchange_sls` 检测到 `sl_repair_required`，发起链上止损单重挂。

---

### 场景 D：查询异常时的 alive 缓存盲区与重启盲区（【确认缺陷 1】）
- **代码位置**: `quant-rs/bins/xnlh-real/src/engine.rs:388-393, 2056-2061`
- **源码分析**:
  ```rust
  // engine.rs:388-393
  Err(e) => {
      ts_eprintln!(
          "[SL-Guard] Warning: Failed to query open orders for SL alive verification: {}. Maintaining current alive cache.",
          e
      );
  }
  ```
- **缺陷链条 1 (运行期)**:
  若上一轮成功识别了止损（`live_exchange_sls` 存有该标的），后续若交易所止损被取消，同时网络发生 429 或连续超时进入 `Err(e)`：
  `live_exchange_sls` 依然保留上一轮快照（内存 `HashSet` 无时间戳、无 TTL、无轮数淘汰机制），导致 `has_exchange_sl` 持续为 true，**本地软止损兜底被持续压制，形成完全裸奔**。
- **缺陷链条 2 (重启期)**:
  引擎重启后首轮 `live_exchange_sls` 为空；若首轮 `get_open_orders().await` 发生网络异常进入 `Err(e)`：
  1. `self.sl_repair_required` 未被插入标的；
  2. `ensure_exchange_sls` 读取本地数据库已有键 `stored_cloid` 与 `stored_px`；
  3. 若价格未漂移，`needs_arm` 评估为 `false`；
  4. 结果：**补挂被完全跳过，既未发起链上补挂，也未触发 `SlArmFailed` 降级告警**。

---

### 场景 E：换防旧单撤销失败导致残单失联（【确认缺陷 2】）
- **代码位置**: `quant-rs/bins/xnlh-real/src/engine.rs:1880-1883, 1957-1975`
- **源码分析**:
  ```rust
  // engine.rs:1880-1883
  self.cancel_other_sl_orders(sym, &cloid_hex).await;
  let _ = set_shadow_str(&self.conn, &k_sl_cloid(sym), &cloid_hex);
  let _ = set_shadow_float(&self.conn, &k_sl_px(sym), trigger_px.as_f64());
  ```
- **缺陷链条**:
  在保本升级换防时，新 SL 挂设成功后调用 `cancel_other_sl_orders` 撤销旧单。若此时撤销旧单发生网络抖动或超时报错（仅打印 Warning），数据库中的 `sl_cloid_{sym}` 紧接着被覆写为新单的 `cloid_hex`。  
  **后果**: 旧单的 cloid 在本地数据库中彻底丢失，下一轮引擎只认新单，**旧单成为交易所上的悬挂残单**。若后续行情回撤，旧单若先于新单触发，将引发非预期的提早平仓或双重平仓报错。

---

### 场景 F：部分平仓后保护数量未重对（【确认缺陷 3】）
- **代码位置**: `quant-rs/bins/xnlh-real/src/engine.rs:2811, 2056-2061`
- **源码分析**:
  ```rust
  // engine.rs:2811
  || order.quantity.as_f64() + position.size.abs().max(1.0) * 1e-8 < position.size.abs()
  ```
  `confirms_owned_stop` 仅在订单数量**小于**仓位时返回 false；当订单数量**大于**仓位时（例如持仓从 1.0 手减至 0.5 手，而止损单仍为 1.0 手），依然返回 true。  
  同时 `ensure_exchange_sls`（行 2056）的 `needs_arm` 仅比对触发价漂移：
  ```rust
  (Some(_), Some(p)) => (p - expected).abs() / expected > 0.001
  ```
- **缺陷链条**:
  仓位部分减仓后，止损单数量大于实际持仓；`confirms_owned_stop` 判为有效，`needs_arm` 判为不需要更新，**系统不会发起止损单数量缩减换防**。

---

### 场景 G：独立对账工具无法识别持仓止损缺失（【确认缺陷 4】）
- **代码位置**:
  - Go 对账: `quant-go/pkg/ops/reconcile.go:185-230`
  - Rust 运维对账: `quant-rs/bins/xnlh-ops/src/reconcile.rs:325-343`
- **源码事实**:
  1. Go 端 `reconcile.go`:
     ```go
     for _, o := range onchain.OpenOrders { ... }
     ```
     完全以 `onchain.OpenOrders` 为循环主体。若账户持有仓位，但链上挂单为空（`OpenOrders == []`），循环不执行，不生成任何 ORDER 对账项，最终汇总 `isMatched` 仍为 **true**！
  2. Rust 端 `xnlh-ops/src/reconcile.rs`:
     ```rust
     match client.get_open_orders().await {
         Ok(orders) => {
             if orders.is_empty() {
                 println!("  [PASS] 链上无任何挂单 (全 DEX 已扫)。");
             }
             ...
         }
     }
     ```
     当链上持仓存在但止损挂单为空时，直接打印 `[PASS] 链上无任何挂单`，完全没有反向校验“每个持仓标的是否都有匹配的止损单”。

---

## 四、确认问题汇总与最小修复方案

| 问题编号 | 严重度 | 触发条件 | 影响范围 | 现有测试遗漏原因 | 最小修复方案 | 验收用例设计 |
|---|---|---|---|---|---|---|
| **ISSUE-01** | **高** (资金保护) | 运行期 `get_open_orders` 连续报错/超时，且交易所止损已失效 | 本地软止损持续被压制，仓位无保护裸奔 | 现有单测仅 mock `Ok(vec![])`，从未测试 `Err` 分支下 alive cache 的失效行为 | 为 `live_exchange_sls` 引入心跳时戳或最大保持轮数（如超过 3 轮未成功核对则强制清空降级） | mock `broker.get_open_orders()` 返回 Err，断言 3 轮后 `has_exchange_sl` 降为 false 并激活软止损 |
| **ISSUE-02** | **中** (执行保护) | 引擎重启首轮恰逢 `get_open_orders` 失败，且数据库存有同价旧 `sl_cloid` | 重启后无法自愈补挂，跳过止损武装 | 现有单测在重启首轮默认订单查询成功 | 当 `get_open_orders` 失败时，首轮将所有持仓无条件加入 `sl_repair_required` | 重启首轮注入 Err，断言 `ensure_exchange_sls` 发起补挂尝试 |
| **ISSUE-03** | **低** (残单孤儿) | 换防时新单已成交/被接受，但旧单撤销网络超时 | 旧单成为交易所悬挂残单，本地失去跟踪凭据 | 现有单测 mock 撤单恒成功 | `cancel_other_sl_orders` 失败时将待撤旧 cloid 记录入待清理队列 `pending_sl_cancels` 延迟重试 | mock 撤单失败，断言旧 cloid 保留在重试队列中并在下个周期继续尝试撤销 |
| **ISSUE-04** | **中** (运维盲区) | 线上有持仓但链上止损缺失，运行对账工具 | Go/Rust 对账工具均报告 PASS，运维误以为全系统正常 | 现有对账单测只测了有订单或空仓场景，未测“有仓位但订单为空”的反向用例 | 在对账逻辑中补充反向断言：遍历所有持仓标的，核对是否有对应归属且数量匹配的有效止损单，缺失即报 `MISSING_REMOTE` | mock 持仓 `[ARM: 1.0]` 且 `orders: []`，断言对账输出包含 `[ALERT] 持仓缺失止损单` 且 `is_matched == false` |

---

## 五、核查结论与收尾处置

1. **核心发现定性**:
   - 正常运行且网络通常时，Rust 实盘引擎的 SL-Guard 防线与防冒充契约设计严密（场景 A、B、C 表现稳健）；
   - 但在**网络抖动/429 报错叠加保护失效**、**重启并发故障**以及**独立对账工具**维度，存在 4 项确凿逻辑盲区，足以导致“交易所止损已失效，但系统持续显示正常”。
2. **本轮处置建议**:
   - 本次核查严格遵守纯离线纪律，**未修改任何核心业务代码**；
   - 4 项确认问题已建档，逻辑自洽、证据完备，建议后续按“先修对账发现能力（ISSUE-04），再修引擎 alive 缓存与重启盲区（ISSUE-01/02）”单独排期最小修复；
   - 本单限定核查任务完成，提交 codex 审阅后收尾。
