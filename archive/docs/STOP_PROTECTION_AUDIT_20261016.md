# 仓位止损保护失效发现、处理与告警链路离线核查报告（已校准）

> **工单编号**: T-AUD-20261016-stop-protection  
> **核查时点**: 2026-10-16 11:55:00 UTC  
> **正确基线**: `main @ 0d83c21be33a8591292a7a0a063571e31ac0c4a3`  
> **候选分支**: `agy/T-AUD-20261016-stop-protection`  
> **核心原则**: 纯离线核查、不改业务逻辑与策略、补齐真实入口反例、不跑耗时全量门禁、不连生产

---

## 一、核查背景与目标

实盘运行中，最严重的隐性风险是“已持有风险敞口，但交易所侧硬止损保护已失效，而系统对此毫无感知或持续被伪造的正常状态蒙蔽”。  
本轮核查系统梳理并实测 Rust 实盘引擎（`xnlh-real`）、客户端模型层（`hl-client`）、Rust 运维工具（`xnlh-ops`）与 Go 运维对账（`quant-go`）四端在“已有仓位但交易所止损保护失效”时的发现、兜底处理、自愈补挂与告警链路。

经独立审阅与校准：
1. 统一以 **STOP-01**、**STOP-02**、**STOP-03** 为调度项（原 ISSUE 编号作为映射留底）；
2. **撤回场景 F 缺陷定性**（足量 reduce-only 契约正常，非缺陷）；
3. **合并重启场景至查询未知问题**（不建议未知即盲目补挂）；
4. 补齐真实入口隔离反例测试收据与退出码；
5. 不称所有退出保护失效，未查实时生产不推断线上正在裸奔。

---

## 二、场景、入口与已有测试对应矩阵（A ~ G）

| 场景编号 | 调度项 | 场景描述 | 关键涉及代码/入口 | 现有单测/实测入口 | 校准后事实结论与定性 |
|---|---|---|---|---|---|
| **A** | - | 正常多/空仓位，有正确保护单 | `engine.rs:2786` (`confirms_owned_stop`)<br>`engine.rs:356` (`evaluate_exits_and_risk`)<br>`engine.rs:734` (`has_exchange_sl`) | `position_protection_tests.rs:723`<br>`engine.rs:4606` | **【正常受控】** 严格校验方向、数量、触发价与 cloid。`live_exchange_sls` 存活，本地市价止损被正确压制（Single Decider 原则），无争抢挂单。 |
| **B** | - | 保护单明确缺失、被撤销或已失效 | `engine.rs:356-385`<br>`engine.rs:743-766` (`stop_exit`)<br>`engine.rs:2056` (`needs_arm`) | `test_tops43_..._when_chain_sl_missing`<br>`test_stop01_..._recovery` (实测) | **【正常识别与兜底】** 查询成功且确认 orders 为空时：`live_exchange_sls` 剔除，`sl_repair_required` 插入，本地软止损解除抑制并发出平仓单，后续补挂自愈。 |
| **C** | - | 标的/方向/数量/触发价/reduce-only/订单归属不匹配 | `engine.rs:2786` (`confirms_owned_stop`)<br>`hl-client/models.rs:69` (`is_protective_trigger`) | `position_protection_tests.rs:741-784` (反例矩阵) | **【严密拦截】** 非 reduce-only 或普通限价单在 `is_protective_trigger` 被拦截；方向反向、数量不足、触发价偏离 >0.1%、他人 cloid 均返回 false，无法冒充有效 SL。 |
| **D** | **STOP-01** (P1) | 订单查询失败后复用旧 SL 存活缓存，及重启查询失败盲区 | `engine.rs:354-393` (`Err(e)` 分支)<br>`engine.rs:734-766` (`has_exchange_sl`)<br>`engine.rs:2056-2061` (`needs_arm`) | 补齐真实入口单测：<br>`test_stop01_..._recovery`<br>`test_stop01_restart_...` | **【确认状态缺口】**：① 运行期遇查询 Err，旧 alive 缓存未置为未知/失效，价格越过止损时本地软止损被虚假压制（退出单为 0）；② 重启首轮遇查询 Err，由于旧影子键同价判定 `needs_arm=false`，补挂被跳过（但重启初始 alive 为空，破位时软止损可出场）。 |
| **E** | **STOP-03** (P2) | 新单接受后撤旧结果失败/未知，旧单未保留重试 | `engine.rs:1880-1883`<br>`engine.rs:1957-1975` (`cancel_other_sl_orders`) | 静态源码确认<br>`test_tfix19` | **【保留缺口】**：新 SL 挂设成功后撤销旧单若遇超时，本地影子键已覆写为新 cloid，旧编号未保留到重试状态。但撤单超时不等于旧单必然残留，且 reduce-only 保证不会反向开仓。 |
| **F** | - | 部分平仓或仓位变化后保护数量核对 | `engine.rs:2811` (`confirms_owned_stop`)<br>`engine.rs:2056` (`needs_arm`) | `position_protection_tests.rs:764` | **【撤回缺陷定性】**：`confirms_owned_stop` 的足量契约（order.quantity >= position.size）为既有设计且经过断言；reduce-only 超额单在撮合所最多平掉现有仓位，不构成保护失效，不为此修改代码。 |
| **G** | **STOP-02** (P1) | 独立对账缺少持仓→止损的反向检查 | `quant-go/pkg/ops/reconcile.go:185-230`<br>`quant-rs/bins/xnlh-ops/src/reconcile.rs:325-343` | 补齐 Go 真实入口单测：<br>`TestRunReconcile_STOP02_...` | **【确认发现能力缺口】**：两端对账均仅以链上 open_orders 为主体遍历。持仓与权益吻合但链上挂单为空时，Go 端 `is_matched=true`（完全无 ORDER 条目）；Rust 端直接输出 `[PASS] 链上无任何挂单`。 |

---

## 三、真实入口反例实测收据与执行细节

### STOP-01 实测：真实 evaluate_exits_and_risk 入口反例与状态恢复矩阵
- **测试文件**: `quant-rs/bins/xnlh-real/src/position_protection_tests.rs`
- **执行命令**:
  ```bash
  cd quant-rs && cargo test --package xnlh-real --bin xnlh-real test_stop01
  ```
- **实际退出码**: 0
- **测试结果统计**: `running 2 tests ... 2 passed; 0 failed; 0 ignored; finished in 0.08s`
- **原始关键日志收据**:
  ```text
  [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
  [Engine] Initial account equity: $1000.00
  [SL-Guard] Warning: Failed to query open orders for SL alive verification: 429 Too Many Requests: rate limit exceeded. Maintaining current alive cache.
  [SL-Guard] Warning: Failed to query open orders for SL alive verification: 503 Service Unavailable. Maintaining current alive cache.
  [Exit] Triggered exit on XYZ-ARM: StopLoss at $96.0000 (Reason: structural stop (engine-side; no exchange SL))
  [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ..., outcome: Filled { oid: 8888, avg_px: "95.03999999999999", total_sz: "1" } }
  [SL-Guard] Cancelled exchange SL for XYZ-ARM
  [SL-Guard] Warning: Failed to query open orders for SL alive verification: 429 Rate limited. Maintaining current alive cache.
  [Exit] Triggered exit on XYZ-ARM: StopLoss at $104.0000 (Reason: structural stop (engine-side; no exchange SL))
  [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ..., outcome: Filled { oid: 8888, avg_px: "105.04", total_sz: "1" } }
  test engine::tests::test_stop01_restart_query_failure_and_recovery_matrix ... ok
  test engine::tests::test_stop01_evaluate_exits_and_risk_stale_sl_cache_suppression_and_recovery ... ok
  ```
- **已确证的核心事实**:
  1. **多头反例**: 确认有效保护单后，`get_open_orders` 注入 Err(429)；价格跌破止损线（mid=96.0 < 97.0）。实测发出的市价平仓单数量为 **0**，证明旧存活缓存抑制了本地软止损；
  2. **多头恢复**: 查询恢复为空后，旧缓存被移除，本地软止损立即接管并发出退出订单（`symbol: XYZ-ARM`, `is_buy: false`, `kind: Limit { tif: Ioc }`, `quantity: 1.0`, `reduce_only: true`）；
  3. **空头反例**: 空头仓位在突破止损（mid=104.0 > 103.0）遇 Err(429) 时，发出的退出单数量同样为 **0**；恢复为空后发出平空单（`is_buy: true`, `kind: Limit { tif: Ioc }`, `quantity: 1.0`, `reduce_only: true`）；
  4. **重启矩阵**: 重启首轮遇 503 时，`live_exchange_sls` 为空且 `needs_arm == false`，未盲目反复挂单；价格越过止损时由于初始 alive 为空，`has_exchange_sl` 为 false，本地软止损成功发出平仓单出场。

---

### STOP-02 实测：Go 真实对账入口有仓缺止损反例
- **测试文件**: `quant-go/pkg/ops/reconcile_test.go`
- **执行命令**:
  ```bash
  cd quant-go && go test -v -run TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition ./pkg/ops/...
  ```
- **实际退出码**: 0
- **测试结果统计**: `PASS: TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition (0.15s)`
- **原始 JSON 报告输出收据**:
  ```json
  {
    "timestamp": "2026-10-16T11:53:56Z",
    "duration_ms": 0,
    "is_matched": true,
    "items": [
      {
        "category": "EQUITY",
        "symbol": "USDC",
        "status": "MATCH",
        "remote_val": "$789.64",
        "local_val": "$789.64",
        "delta": "+0.00",
        "likely_cause": "链上与本地账本记录高度吻合"
      },
      {
        "category": "POSITION",
        "symbol": "NBIS",
        "status": "MATCH",
        "remote_val": "size=1.2700 (entry=247.7000)",
        "local_val": "size=1.2700 (entry=247.7000)",
        "delta": "0.0",
        "likely_cause": "持仓量与入场价完全同源"
      }
    ]
  }
  ```
- **已确证的核心事实**:
  当本地与链上权益（$789.64）、仓位（NBIS 1.27）完全吻合，但链上挂单为空（`OpenOrders: []`）时：
  对账完全遗漏缺单检查，报告中没有任何 `Category: "ORDER"` 条目，`is_matched` 最终计算为 **true**。

---

### Rust 运维端对账（xnlh-ops）静态证据与离线未执行原因
- **源码位置**: `quant-rs/bins/xnlh-ops/src/reconcile.rs:325-343`
- **静态代码事实**:
  ```rust
  match client.get_open_orders().await {
      Ok(orders) => {
          if orders.is_empty() {
              println!("  [PASS] 链上无任何挂单 (全 DEX 已扫)。");
          }
          let (expected, unexpected) =
              classify_open_orders(&orders, &held_symbols, &engine_sl_cloids);
          ...
  ```
  当链上有持仓（`held_symbols` 非空）而 `orders` 为空时，行 328 直接打印 `[PASS] 链上无任何挂单`，且 `classify_open_orders` 仅根据现有 orders 分类，未反向断言 `held_symbols` 必须在 orders 中拥有对应有效止损单。
- **离线未执行原因**:
  `xnlh-ops reconcile` 强绑定 `HlClient::new(...)`，运行时直接读取 `HL_MASTER_ADDRESS` / `WALLET_ADDRESS` 并发起真实 RPC；离线未配凭据时直接打印 `[INFO] 未配置 HL_MASTER_ADDRESS / WALLET_ADDRESS，跳过链上实时比对` 提前返回，尚未提供 mock client 注入点，故以静态源码作为确定性依据。

---

## 四、影响边界与理性定性

1. **影响限制（不能夸大为“所有退出保护失效”）**:
   - 订单查询失败仅影响 `live_exchange_sls` 相关的结构止损与固定止损抑制逻辑；
   - 保本止损（BreakEven）、跟踪止盈（Trailing）、目标止盈（TakeProfit 8%）、持仓超时（Timeout 3h）及收盘平仓（EndOfDay）各自具有独立的触发逻辑（见 `engine.rs:768-804`），**未被该存活缓存统一关闭**；
   - 但上述退出机制依赖具体行情、持仓时长和时间条件，不能作为结构止损失效时的替代保证。
2. **撤单超时定性（不能断定为“必然产生悬挂残单”）**:
   - 保本升级换防时若撤旧单超时，仅表示未能取得确定性撤单回执；交易所侧可能已执行撤单但回执丢失；
   - 由于全部止损单强制携带 `reduce_only = true`，且升级后的新止损价格更紧，即使旧单未撤销，也不会引发反向开仓。
3. **环境与生产边界**:
   - 本次为纯离线分析与回归单测验证，未连接生产服务器、未读取生产库、未查询实时生产持仓；
   - 不能据此推断线上正在发生裸奔，亦不对线上实时状态作绝对安全背书。

---

## 五、STOP-01 最小修复方案设计

针对“订单查询失败后复用旧 SL 存活缓存”问题，给出最小修复设计规范（本单不实施业务代码修改）：

### 1. 显式三态建模（区分有效、缺失与未知）
将当前二元的 `live_exchange_sls: HashSet<String>` 重塑为携带健康状态的模型：
- **ConfirmedAlive(Timestamp)**: 最近一次 `get_open_orders` 成功且确认匹配有效止损单；
- **ConfirmedMissing**: 最近一次 `get_open_orders` 成功但明确未找到匹配止损单；
- **QueryUnknown(consecutive_errors: u32, last_error_time: Timestamp)**: 最近一次查询报错（网络超时、429、503 等）。

### 2. 本地软止损兜底与压制边界
- **仅在 `ConfirmedAlive` 状态下允许压制本地软止损**；
- 当状态进入 `QueryUnknown` 或 `ConfirmedMissing` 时，单一裁决官（Single Decider）不再压制本地结构止损与固定止损；
- 避免争抢与防重复开平仓：本地软止损平仓单始终强制携带 `reduce_only = true` 与确定性 client_order_id；若交易所此时正好也触发了硬止损，reduce-only 机制会确保先到者平仓、后到者被拒，杜绝双重平仓或反向开仓。

### 3. 自愈补挂与防轰炸机制（解决重启与未知盲区）
- 查询处于 `QueryUnknown` 时，**严禁盲目发起补挂**，防止在网络故障恢复期因盲挂产生多笔重复挂单；
- 仅当明确处于 `ConfirmedMissing`，或者满足明确的档位漂移（保本升级）时，才允许进入 `ensure_exchange_sls` 补挂；
- 重启后首轮若遇到 `QueryUnknown`，保持未知状态并发出警告，等待下一轮订单查询成功拿到真实事实后再做决定。

### 4. 告警链路与恢复判定
- 连续查询失败超过设定阈值（例如连续 2 次，非未经论证的固定轮数）时，向 `degrade` 模块上报 `SlQueryDegraded` 告警；
- 恢复判定必须看到真实的 `Ok(orders)` 查询成功事实，严禁在未恢复前过早宣告正常。

---

## 六、核查结论与收尾

1. **已改动**:
   - 补齐 Rust 真实入口反例测试：`test_stop01_evaluate_exits_and_risk_stale_sl_cache_suppression_and_recovery` 与 `test_stop01_restart_query_failure_and_recovery_matrix`；
   - 补齐 Go 真实对账入口反例测试：`TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition`；
   - 校准本报告所有定性、更正基线完整 SHA、撤回 F 误诊、合并重启场景。
2. **已验证**:
   - 定向运行上述 3 项新增测试，全部通过（退出码 0），完整断言并留存了反例证据。
3. **未做事项**:
   - 严禁修改任何核心业务逻辑、策略或风控参数；
   - 未跑全量门禁；
   - 未连接生产服务器、未读写生产库、未真实下单或发送报警；
   - 未合入 main，未进行部署。

本报告提交 codex 复核。
