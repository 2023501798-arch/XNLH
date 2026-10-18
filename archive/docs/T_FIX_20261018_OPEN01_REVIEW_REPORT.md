# T-FIX-20261018-OPEN01: 开仓生命周期与未决订单恢复集中返工报告 (R1–R6)

- **执行代号**: `agy`
- **基线**: `origin/main @ 4f03675`
- **分支**: `agy/T-FIX-20261018-OPEN01`
- **预审意见来源**: `codex @ 3c03e17:archive/docs/OPEN01_PREREVIEW_CODEX_20261018.md`
- **验证结论**: 定向审计测试 17/17 PASS，`xnlh-real` 182/182 PASS，`hl-client` 20/20 PASS，`quant-core` 6/6 PASS，`cargo fmt --check` 与 `cargo clippy -D warnings` 全绿通过。暂不跑全量门禁，提交独立分支交 `codex` 集中复核。

---

## 一、预审意见 (R1–R6) 集中返工落地清单

针对首轮草稿 (`36ba47d`) 预审指出的 6 组核心缺陷，本轮完成全面重构与加固：

### R1 (P1): 彻底切除“凭 120 秒 + 缺席证据释放未知订单”
- **切除漏洞**: 彻底删除了原代码中“NotFound 且 age >= 120 秒即可删除在途意图与释放锁槽”的逻辑，以及原测试用例中将 130 秒释放视为期望的不合规断言。
- **Fail-Closed 闭环**:
  - `NotFound` / `Unknown` / 接口查询失败时，无限期保留在途意图与内存锁；
  - 节拍仅控制告警限频，绝不臆测撮合终态；
  - 只有获得交易所明确终态或成交事实证据时，才进行原子交接或终态注销。
- **回归覆盖**: 用例 1C (`test_audit_case1_not_found_safety_window_guard`) 验证 130s 乃至更长时间持续 NotFound，在途意图与锁槽均严格保留；随后注入迟到 Filled 正常恢复真实持仓并完成清理。

### R2 (P1): 订单状态与真实成交事实彻底解耦，严禁限价/零值冒充
- **数据源分离**: Hyperliquid 的 `orderStatus` 仅代表委托限价（`limitPx`），真实成交均价与数量必须严格取自 `userFills` 接口。
- **聚合与防稀释解析器 (`parse_order_status_and_fills`)**:
  - 在 `hl-client` 中实现联合查询与纯函数解析，提取 `OrderFillSummary { total_sz, avg_px, last_fill_time_ms, fill_count }`；
  - 校验非负有限数值（严格拒绝 `NaN`、`Inf`、负数、`total_sz > orig_sz`）；
  - 去除重复成交记录，计算真实加权成交均价；
  - 若 `orderStatus` 为 Filled 但无匹配 fills，严格判为 `Unknown`，严禁默认 0 成交。
- **回归覆盖**: 用例 2A (`test_audit_case2_limit_vs_actual_fill_price`) 验证委托限价 202.0 vs 真实成交 199.6 时，`entry_px` 与止损计算严格基于 199.6；用例 2C (`test_audit_case2_open_partial_fill_protected_and_retained`) 验证未终态部分成交保留意图。

### R3 (P1): 历史成交与当前真实敞口分别建模，禁止盲目认领
- **当前敞口核实**:
  - 历史 Filled 仅证明曾经成交，不代表当前仍然持仓；
  - `reconcile_inflight_entries` 结合 `get_positions` 校验真实持仓状态：
    1. **已平仓**: 仅关闭在途生命周期、记录事件，不重新构造持仓覆盖缓存，绝不挂孤儿止损；
    2. **部分减仓**: 仅为剩余真实敞口（`pos.size.abs()`）挂设止损保护，绝不按历史成交总量挂单；
    3. **方向冲突 / 异常仓位**: 若持仓方向与意图相反，发出严重告警并保留在途意图，绝不挂错方向止损。
- **回归覆盖**:
  - 用例 3A (`test_audit_case3_already_closed_no_zombie_pos_or_sl`)
  - 用例 3B (`test_audit_case3_partial_reduction_protects_remaining_exposure`)
  - 用例 3C (`test_audit_case3_conflicting_direction_retains_intent`)

### R4 (P1): 恢复逻辑接入常驻低频出场与风控循环，优先恢复原元数据
- **接入点拓宽**: 将 `reconcile_inflight_entries` 接入 `evaluate_exits_and_risk` 顶部（常驻秒级循环），有界节拍优先于依赖元数据的止损防护逻辑执行。
- **元数据恢复优先**: 非整点启动或首轮循环直接恢复原意图的结构止损（如 2%），防止被默认 3% 兜底与当前时刻 `now` 覆盖。
- **环境隔离**: `dry_run = true` 时严格跳过恢复的外部调用与真实副作用。
- **回归覆盖**: 用例 4C (`test_audit_case4_exits_loop_restores_before_protection_and_dry_run`)

### R5 (P1): 损坏意图与数据库读取失败 Fail-Closed 阻断
- **严格校验**: `list_inflight_entries` 逐行校验 `entry_inflight_{sym}` 的 key-symbol 绑定、有效方向、正有限数量/价格、32位十六进制 cloid、合法 RFC3339 时间。
- **Fail-Closed 闭环**:
  - 损坏行若能定位 symbol，将该 symbol 锁入 `in_flight_entries` 阻止该标的新开仓；
  - 若为无法识别标的的损坏行（如坏 key）或数据库读表错误，标记 `entries_blocked_due_to_db_corruption = true`，全局阻断新开仓；
  - 阻断仅拦截新入场，存量仓位退出与风控保护不受阻。
- **回归覆盖**: 用例 5B (`test_audit_case5_corrupted_intents_fail_closed`)

### R6 (P1): 事务失败原子回滚与 Peak / 时间推进保护
- **显式独占事务**: `commit_entry_fill_tx` 显式 `BEGIN IMMEDIATE`，COMMIT 失败保证回滚，持久化成功后才允许物理清理在途记录与释放内存锁。
- **Peak / 生命周期保护**:
  - 多头取 `max(peak, fill_px)`，空头取 `min(peak, fill_px)`，迟到或重复恢复绝不覆盖回退已有推进的 peak；
  - 已存在的 `entry_time` 与 `entry_px` 不覆盖；
  - 事务失败依然继续调用 `arm_exchange_sl` 挂止损保护真实持仓。
- **回归覆盖**:
  - 用例 4A (`test_audit_case4_transaction_failure_still_arms_sl`)
  - 用例 6B (`test_audit_case6_peak_protection_and_tx_rollback`)

---

## 二、反向用例与定向验证矩阵 (17 组)

所有反向用例集中保存在 `open_lifecycle_audit_tests.rs`：

| 编号 | 测试用例名称 | 对应需求 | 核心断言契约 | 结果 |
|---|---|---|---|---|
| 1A | `test_audit_case1_persistence_failure_zero_placement` | 基础健壮性 | 发单前意图落盘失败：发单数严格为 0 | PASS |
| 1B | `test_audit_case1_timeout_retained_and_terminal_cancel_released` | R1 | 发单超时保留锁；终态 0 成交 Cancelled 确认后释放 | PASS |
| 1C | `test_audit_case1_not_found_safety_window_guard` | R1 | 130s NotFound 严格保留；迟到 Filled 正常恢复并清理 | PASS |
| 2A | `test_audit_case2_limit_vs_actual_fill_price` | R2 | 限价 202 vs 真实成交 199.6：严格按 199.6 落盘与算止损 | PASS |
| 2B | `test_audit_case2_partial_fill_cancelled_protection_and_accounting` | R2 / R3 | 部分成交 0.35 后取消：按 0.35 记账与挂止损 | PASS |
| 2C | `test_audit_case2_open_partial_fill_protected_and_retained` | R2 / R4 | 挂单中部分成交 0.35/1.0：提前保护 0.35，保留在途意图 | PASS |
| 3A | `test_audit_case3_already_closed_no_zombie_pos_or_sl` | R3 | 恢复前已平仓：关闭在途，不重建持仓、不挂孤儿止损 | PASS |
| 3B | `test_audit_case3_partial_reduction_protects_remaining_exposure` | R3 | 恢复前减仓至 0.4：止损保护数量严格为剩余敞口 0.4 | PASS |
| 3C | `test_audit_case3_conflicting_direction_retains_intent` | R3 | 方向冲突 (意图多 vs 持仓空)：保留意图报警，不挂错止损 | PASS |
| 3D | `test_audit_case3_await_interrupted_restart_reconciled` | R3 / R4 | 发单中断重启：完整恢复原发单时间、意图及止损 | PASS |
| 4A | `test_audit_case4_transaction_failure_still_arms_sl` | R6 | 落盘事务失败：止损照常挂设，内存与 SQLite 锁保留 | PASS |
| 4B | `test_audit_case4_idempotent_reconcile_no_duplicate_events` | R6 | 多次恢复幂等：`position_opened` 事件严格记录 1 条 | PASS |
| 4C | `test_audit_case4_exits_loop_restores_before_protection_and_dry_run` | R4 | 常驻出场循环先恢复结构止损 2%；`dry_run` 无副作用 | PASS |
| 5A | `test_audit_case5_run_once_query_failure_and_degraded_safe` | R1 / R5 | 查询失败/降级安全保留锁槽，不误开仓 | PASS |
| 5B | `test_audit_case5_corrupted_intents_fail_closed` | R5 | 坏 JSON/NaN 锁标的；无法识别标的全局阻止新开仓 | PASS |
| 6A | `test_audit_case6_short_entry_and_gate_closed_protection` | 基础空头 | 空头持仓恢复、止损买单挂设、Gate CLOSED 仍受保护 | PASS |
| 6B | `test_audit_case6_peak_protection_and_tx_rollback` | R6 | 推进峰值 220.0 遇迟到恢复 200.0 不回退；事务回滚 | PASS |
| B2 | `test_audit_b2_conflicting_position_attribution_retains_intent_and_params` | B2 | 异生命周期/冲突仓位：绝不覆盖另仓参数，绝不挂错误止损，保留意图 | PASS |
| B3 | `test_audit_b3_incremental_partial_fills_and_first_fill_time_pinned` | B3 | 分批递增成交：更新加权均价与止损，首笔成交时间冻结，peak不回退，记录增量事件 | PASS |
| B4-A | `test_audit_b4_multi_symbol_cache_isolation_no_wipeout` | B4 | 多标的并存：恢复单标的持仓绝不抹除其他标的的既有缓存持仓 | PASS |
| B4-B | `test_audit_b4_clearinghouse_delay_empty_then_open_retained` | B4 | 清算层缓存延迟返回空仓时保留意图不误删，次轮有仓成功恢复 | PASS |

---

## 三、复核意见 (B1–B4) 集中返工落地说明

响应 `codex @ 457c93b:archive/docs/OPEN01_RECHECK_CODEX_20261018.md` 的四项重点要求：

1. **B1: 成交集合完整性与探针固化**
   - 将 codex 3 项独立探针引入为 `hl-client` 正式回归用例；
   - `parse_order_status_and_fills` 严格比对累计数量与 `orig_sz - sz`，数量不足/超额/查询失败均保持 `Unknown`；
   - `unknownOid` 时若存在匹配 cloid 成交，保留 `Unknown` 证据不误判为 `NotFound`；
   - `tid == 0` 时采用 `(time_ms, px, sz, fee)` 联合去重，杜绝缺 tid 记录被误去重。

2. **B2: 订单、成交与持仓归属严格校验**
   - 校验 order side 与 fill side 一致性；
   - 双向单射校验：同 oid 异 cloid、同 cloid 异 oid 严格判定 `Unknown`；
   - 引擎侧核查持仓归属：校验 `k_entry_trade_id` 匹配、持仓量不超成交量，冲突时保留意图报警，绝不把现存另仓参数改成本意图或挂错误保护。

3. **B3: 未终态分批成交增量更新与首笔成交时间冻结**
   - `OrderFillSummary` 增加 `first_fill_time_ms`，引擎开仓持有时间统一锚定首笔成交时间，后续分批成交与多次恢复绝不顺延；
   - 绑定 `trade_id` 增量更新累计加权均价 `entry_px` 与相应止损 `sl_pct`；推进中的 `peak` 绝不回退；
   - 幂等审计：首笔成交记录 `position_opened`，后续增量记录 `position_fill_increment`。

4. **B4: 原子终态与快照隔离**
   - 新增 `commit_inflight_closed_fill_tx` 与 `commit_inflight_cancelled_tx`，去重、审计与清理同事务保证；
   - 实现 `update_single_cached_position`，单标的更新/合并，杜绝替换整个切片抹杀其他标的；
   - `evaluate_exits_and_risk` 采用单轮统一持仓快照，杜绝旧空快照覆盖新恢复持仓。

---

## 四、受影响 Crate 回归与质量检查

1. **定向审计测试**:
   ```bash
   cargo test -p xnlh-real -- test_audit_
   # test result: ok. 21 passed; 0 failed; 0 ignored; 0 measured; finished in 0.15s
   ```
2. **`hl-client` 测试**:
   ```bash
   cargo test -p hl-client
   # 23 passed (lib) + 3 passed (integration) = 26 passed; 0 failed
   ```
3. **`xnlh-real` 全量单测**:
   ```bash
   cargo test -p xnlh-real
   # test result: ok. 186 passed; 0 failed; 0 ignored; 0 measured; finished in 15.08s
   ```
4. **格式化与 Clippy**:
   ```bash
   cargo fmt --check
   cargo clippy -p xnlh-real -p hl-client -- -D warnings
   # Finished dev profile, 0 errors, 0 warnings
   ```

