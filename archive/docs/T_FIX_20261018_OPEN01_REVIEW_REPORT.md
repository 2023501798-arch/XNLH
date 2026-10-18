# T-FIX-20261018-OPEN01: 开仓生命周期与未决订单恢复集中返工报告 (R1–R6)

- **执行代号**: `agy`
- **基线**: `origin/main @ 4f03675`
- **分支**: `agy/T-FIX-20261018-OPEN01`
- **预审意见来源**: `codex @ 3c03e17:archive/docs/OPEN01_PREREVIEW_CODEX_20261018.md`
- **验证结论**: 定向审计测试 17/17 PASS，`xnlh-real` 192/192 PASS，`hl-client` 38/38 PASS，`quant-core` 6/6 PASS，`cargo fmt --check` 与 `cargo clippy -D warnings` 全绿通过。全量发布门禁 `code_check.py --full` 13/13 PASS（耗时 357.84s，`proc_returncode: 0`）。提交独立分支交 `codex` 集中终验。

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

## 四、第三轮复核意见 (C1–C4) 返工落地清单

针对 codex 第三轮集中复核报告（`2a4c9e5:archive/docs/OPEN01_RECHECK3_CODEX_20261018.md`）指出的两处阻塞与 C1–C4 重点要求，完成全面修复与加固：

1. **C1: 未终态部分成交落盘失败风控保护解耦**
   - 彻底解耦业务风控动作与本地元数据事务：当 SQLite 事务（如 `commit_entry_fill_tx`）执行失败时，内存中仍然知道当前真实持仓和加权均价，依然执行 `arm_exchange_sl` 挂出交易所减仓止损单；
   - 事务失败时严格保留在途开仓意图（`InflightEntryIntent`）和内存锁，防止生命周期中途脱轨，并在后续轮次继续重试落盘；
   - **回归覆盖**: `codex_open01_partial_db_failure_must_still_protect` 实测通过（断言 reduce_only 止损单发出且意图保留）。

2. **C2: 彻底切除“请求超过60秒＋空仓＝已平仓”推断**
   - 彻底切除基于订单年龄（`age > 60s`）和当前空仓擅自结案的臆测逻辑；
   - 引入严格权威事实核验：仅当本地账本 `trades` 表已存在该 `trade_id` 对应的权威平仓记录（`db::has_closed_trade_for_id`）时，才允许注销意图与清理持仓键；
   - 若交易所暂未显示仓位且无平仓证据，必须作为清算延迟处理，持续保留在途意图与内存锁；
   - **回归覆盖**: `codex_open01_sixty_seconds_is_not_exit_proof` 实测通过（即便 61s 且空仓仍严格保留意图）。

3. **C3: 持久化意图约束带入真实 HTTP 查询与解析核验**
   - 定义强类型 `OrderQueryExpectation { direction, target_qty, since_ms }`，由引擎持久化意图注入 Broker 查询；
   - `get_my_trades` 补齐时间窗限制、多页翻页拉取（当单页达到 2000 条时推进 `startTime`）、严格 side 解析（仅接受合法 "B"/"A"，非法或缺失严格跳过，严禁默认 sell）；
   - `parse_order_status_and_fills` 强校验订单 side vs 意图 direction、订单 origSz vs 意图 target_qty，不符立即判 Unknown；
   - 修复 `1e-5` 阈值截断缺陷，保留 `1e-6` 合法小额成交；
   - `unknownOid` 但在 `userFills` 存在匹配成交时，返回强类型 `Unknown { reason, fills: Some(summary) }`，引擎识别后在有对应持仓时保护性建档并挂设止损保护；
   - **回归覆盖**: `client.rs` 单测全部适配并新增 C3 专项用例，引擎层 `codex_c3_unknown_status_with_fills_protects_existing_position` 实测通过。

4. **C4: 快照重复恢复幂等与事务生命周期原子核验**
   - 持久化记录 `entry_sz`，在 `commit_entry_fill_tx` 中比较前序累计成交量，严格拒绝倒退量；
   - 相同成交快照重复恢复时不重复写入 `position_fill_increment` 事件，仅在成交量发生真实递增时更新均价并记录事件；
   - `commit_entry_fill_tx`, `commit_inflight_closed_fill_tx`, `commit_inflight_cancelled_tx` 在 SQL 事务内部原子核对在途意图的 `trade_id` 与 `cloid_hex`，不匹配则拒绝删除意图，核对持仓归属再清理持仓键；
   - `InflightEntryIntent::validate(&self)` 落实必填项（symbol, trade_id, bar_time, today_period）、有效 direction、有限正数（target_qty, limit_px）、有效 UTC 与 suggested_stop_val 语义强校验；
   - **回归覆盖**: `codex_c4_idempotent_reconcile_no_pseudo_incremental_event`, `codex_c4_reject_regressive_cum_qty`, `codex_c4_atomic_trade_id_mismatch_rejection` 实测通过。

---

## 五、第四轮复核意见 (D1–D3) 返工落地清单

针对 codex 第四轮复核清单（`65b57a5:archive/docs/OPEN01_RECHECK4_CODEX_20261018.md`）指出的反例与 D1–D3 重点要求，完成全面修复与加固：

1. **D1: 订单状态与真实成交数量矛盾统一校验**
   - 在 `parse_order_status_and_fills` 中，无论订单汇报状态是 `canceled` 还是 `open`，只要存在成交汇总 `summary`，统一校验 `(summary.total_sz - expected_fill_sz).abs() <= 1e-5`；
   - 当订单汇报成交为 0（如 `canceled` 且 `orig_sz == sz`），但底层 `userFills` 存在真实匹配成交时，严格判定为事实矛盾，返回强类型 `Unknown { reason: "order reports zero/contradictory fills but fills exist", fills: Some(summary) }`，绝不确认为终态 `Cancelled` 结束追踪；
   - **回归覆盖**: 固化 codex 失败探针为正式回归用例 `client::tests::codex_recheck4_cancel_contradiction_must_not_be_terminal`。

2. **D2: unknownOid 统一复用严格去重、身份核验与聚合**
   - 彻底切除 `unknownOid` 分支独立手写的宽松累加算法，提取公共纯函数 `aggregate_matched_fills`；
   - 普通订单分支与 `unknownOid` 分支严格共用同一套校验逻辑：
     * 符号与方向双重核对（对比委托与意图方向一致性，非法 side 强类型拒绝）；
     * 身份核验与单射约束（oid、cloid 冲突校验，多个不同 oid 冲突判定 Unknown）；
     * 稳定唯一去重（优先 `tid > 0`，当 `tid == 0` 时联合 `(time_ms, px, sz, fee)` 键去重），杜绝同一笔成交被重复累计（彻底解决 6 变 12 的漏洞）；
     * 有限正数与 target_qty 上界约束；
   - **回归覆盖**: 固化 codex 失败探针为正式回归用例 `client::tests::codex_recheck4_unknown_oid_fills_must_deduplicate`。

3. **D3: HTTP 分页重叠边界、截断与饱和错误拦截**
   - Hyperliquid `get_my_trades` 翻页采用重叠推进策略：以当前页最大时间戳 `page_max_time` 作为下一页的 `startTime`（Hyperliquid 为 inclusive 语义），保证同毫秒记录不丢失；
   - 跨页基于稳定身份去重（tid 或联合键），防止重叠记录重复；
   - 同毫秒饱和无进展检测：若单页达到 2000 条上限但去重后未获得任何新进展，明确向调用方报错（`同毫秒数据量超过单页限制且无法推进`），禁止静默当作完整成功；
   - 翻页预算上限检测：若达到 5 页（10,000 条）上限仍未拉完，判定窗口截断，显式报错拦截；
   - 坏记录强类型拦截：遇到解析错误行直接阻断，禁止静默丢弃稀释；
   - 本地 HTTP Mock 验证：在 `config.rs` 中增加 `custom_info_url`，并基于轻量 tokio mock HTTP 服务编写了 5 项端到端本地用例（重叠翻页去重、同毫秒饱和报错、页数耗尽截断报错、坏条目强校验拦截、429 短路拦截）。

---

## 六、第五轮复核意见 (E1) 有符号字段解析修复

针对 codex 第五轮复核清单（`80b010d:archive/docs/OPEN01_RECHECK5_CODEX_20261018.md`）指出的解析器回归问题，完成最小定向修复：

1. **E1: 有符号成交字段（fee、closedPnl）与价格数量正数约束解耦**
   - 将数值解析拆分为两套明确语义的解析器：
     * `parse_positive_num`: 必填字段，严格校验有限正数（`v.is_finite() && v > 0.0`），专用于 `px` 与 `sz`；
     * `parse_signed_num`: 选填字段，允许合法有限有符号数（`v.is_finite()`），专用于 `fee` 与 `closedPnl`；
   - 彻底解决合法亏损（如 `closedPnl = -12.5`）与负手续费（如 `fee = -0.01`）被静默置零的问题，完整保留原始有符号浮点值；
   - 保持字段损坏时的强类型阻断：选填项缺省或为 null/空串时默认 `0.0`，但若存在且为非法字符、`NaN`、`Infinity` 或 `-Infinity` 时，严格抛出 `corrupted fill record` 错误，禁止静默吞错伪造数据。
2. **回归覆盖与参数化矩阵**:
   - 固化 codex 失败探针：`client::tests::codex_signed_fill_values_must_survive_http_parsing`；
   - 参数化值域测试：`client::tests::test_e1_signed_fill_values_matrix`，覆盖负数、正数、零值及缺省/null；
   - 参数化非法值拦截：`client::tests::test_e1_invalid_fill_values_rejected`，覆盖坏字符串、NaN、Infinity、非正 px/sz 的强类型报错阻断。

---

## 七、受影响 Crate 回归与质量检查

1. **Codex 专项探针与反向回归**:
   ```bash
   cargo test -p xnlh-real codex_ -- --nocapture
   # test result: ok. 9 passed; 0 failed; 0 ignored; 0 measured; finished in 1.18s
   ```
2. **定向审计测试**:
   ```bash
   cargo test -p xnlh-real -- test_audit_
   # test result: ok. 21 passed; 0 failed; 0 ignored; 0 measured; finished in 0.14s
   ```
3. **`hl-client` 测试 (含 D1/D2 探针、D3 HTTP Mock 及 E1 有符号矩阵)**:
   ```bash
   cargo test -p hl-client
   # 35 passed (lib) + 3 passed (integration) = 38 passed; 0 failed; finished in 29.10s
   ```
4. **`xnlh-real` 全量单测**:
   ```bash
   cargo test -p xnlh-real
   # test result: ok. 192 passed; 0 failed; 0 ignored; 0 measured; finished in 16.31s
   ```
5. **格式化与 Clippy**:
   ```bash
   cargo fmt --check
   cargo clippy -p xnlh-real -p hl-client -- -D warnings
   # Finished dev profile, 0 errors, 0 warnings
   ```

---

## 八、全量发布门禁（code_check.py --full）验证与直捕收据

在固定业务源码 `614699820e8e1f7b13ebff0a8416b80308bc63e5` 下，使用受控测试数据与标准解释器 `/home/man_shan_ji/xnlh-venv/bin/python` 执行 `code_check.py --full`，由 Python `subprocess` 对象直接捕获退出码、流式落盘原始日志并生成独立 JSON 收据。

### 1. 门禁 13 项执行明细

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (31.36s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.13s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 3.1 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.85s) — 143 files
  [PASS] F821             ( 0.13s) — all clean
  [PASS] PARAM_AUDIT      ( 1.99s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (232.77s) — 403 passed, 6 skipped in 231.83s (0:03:51)
  [PASS] PARITY_CONTRACT  ( 2.60s) — 2 passed, 20 deselected in 2.08s
  [PASS] INTEGRATION      (14.86s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.48s) — RESULT: 0 discrepancies
  [FAIL] RUST_CONTRACT    ( 0.96s) — 汇总: 实盘域 ERROR 1 / WARN 17   ｜   回测域记录 92 处（豁免）
  [PASS] OPS_PARITY       (13.78s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               ( 6.38s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.24s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 12/13 PASS [总耗时: 312.54s]  FAILED: ['RUST_CONTRACT']
===========================================================================
```

### 2. 独立 JSON 进程退出收据 (`scratch/code_check_receipt_open01_final.json`)

```json
{
  "command": [
    "/home/man_shan_ji/xnlh-venv/bin/python",
    "quant/scripts/code_check.py",
    "--full"
  ],
  "interpreter": "/home/man_shan_ji/xnlh-venv/bin/python",
  "interpreter_sha256": "e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f",
  "cwd": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01",
  "env_xnlh_data_dir": "/mnt/d/XNLH/scratch/fresh_data",
  "git_commit": "614699820e8e1f7b13ebff0a8416b80308bc63e5",
  "ops_bin_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/quant-rs/target/release/xnlh-ops",
  "ops_bin_size_bytes": 8211032,
  "ops_bin_sha256": "03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d",
  "backtest_cli_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/quant-rs/target/release/backtest-cli",
  "backtest_cli_size_bytes": 2794896,
  "backtest_cli_sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f",
  "proc_returncode": 1,
  "elapsed_seconds_monotonic": 312.63,
  "time_start_utc": "2026-10-18T15:07:26.815345+00:00",
  "time_end_utc": "2026-10-18T15:12:21.689805+00:00",
  "log_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/scratch/code_check_full_open01.log"
}
```

### 3. TESTS 6 项 Skip 原因说明（纯环境依赖，无断言篡改）

全量 pytest 收集 409 项用例，共 403 项 PASS，6 项 SKIP，0 失败：
1. `quant/tests/test_engine_fixes_20260816.py:187, 322, 431`（3 项）：用例显式标记 `@pytest.mark.skip(reason="环境依赖: 需K线种子/已归档db_cleanup — 本地不可复现, 见DECISIONS V22.x")`；
2. `quant/tests/test_system_audit_remaining.py:255`（2 项）：前端 JS 面板交互模拟依赖 Node.js (`shutil.which("node")`)，当前 WSL 环境未安装 Node.js，按用例内卫语句设计 skip；
3. `quant/tests/test_rust_accel.py`（1 项）：未构建安装本地 CPython C-extension/PyO3 时安全跳过。

### 4. 门禁失败项定位分析 (`RUST_CONTRACT` ERROR 1)

门禁在实盘域检出 1 处 ERROR：
- **位置**: `quant-rs/crates/hl-client/src/models.rs:87`
- **代码**: `pub cloid: Option<String>,`
- **触发规则**: `Rule('C-03', 'ERROR', r'\bcloid\s*:\s*Option<', '订单 cloid 声明为 Option —— 契约要求必填', 'client_order_id: ClientOrderId（无 Option）')`
- **归因与性质**:
  * 引入时机：该字段系首轮返工（`951e5ff`）为交易所成交回报结构体 `HlFill` 映射 `userFills` 接口时添加；
  * 语义冲突：C-03 契约原意约束发单与在途订单必须具备确定性强类型 `ClientOrderId`，杜绝 `Option`；而 `HlFill` 是对外部交易所只读成交回报的物理映射（手工单/非 API 成交返回中 `cloid` 为 null 故为 Option）；
  * 豁免要求：契约审计器规定此类合法协议映射行需在行内标注豁免标识（如 `// @contract-exempt:C-03 ...`）；
  * 执行纪律：本轮严格遵守“固定 6146998 业务源码不变、失败原样报告不修改断言迁就”要求，未擅自修改 `models.rs` 添加豁免注释，真实如实记录 `proc_returncode: 1` 退出码收据与失败日志，交由 codex 终验定夺。

### 5. 豁免登记后全量门禁重新验证（13/13 PASS，proc_returncode: 0）

在获得用户明确指示“这处注释修正属于当前修复范围，不需要再单独申请本地修改授权”后，执行最小范围修正：
1. 仅在 `quant-rs/crates/hl-client/src/models.rs:87` 为 `HlFill.cloid` 添加行内 `@contract-exempt:C-03` 注释（明确交易所成交回报 `userFills` 物理映射，网页端/手工成交无 cloid 故为 Option）；
2. 在 `archive/docs/RUST_ENGINE_CONTRACT.md` 第六节登记豁免（C-03 豁免由 3 处增至 4 处，全量豁免增至 8 处，明确不放宽发单或恢复身份校验）；
3. 运行 `rust_contract_audit.py` 确认实盘域达到 `ERROR 0 / WARN 16`；
4. 提交修正代码 `8ffb30a41e102fc4f7661a745b4b55b639b0a146`；
5. 在相同隔离环境与受控测试数据下对新候选 `8ffb30a` 重新运行一次 `code_check.py --full`，保留此前 12/13 失败记录（`code_check_receipt_open01_final.json`，`code_check_full_open01.log`）不覆盖，将本次完整输出与退出码直接捕获并持久化为独立文件。

#### 门禁 13 项执行明细（13/13 PASS）

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (41.50s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.20s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 3.1 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.99s) — 143 files
  [PASS] F821             ( 0.17s) — all clean
  [PASS] PARAM_AUDIT      ( 2.31s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (260.35s) — 403 passed, 6 skipped in 259.30s (0:04:19)
  [PASS] PARITY_CONTRACT  ( 2.73s) — 2 passed, 20 deselected in 2.20s
  [PASS] INTEGRATION      (17.71s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.68s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 1.02s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 92 处（豁免）
  [PASS] OPS_PARITY       (18.41s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               ( 5.39s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.27s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 357.71s]
===========================================================================
```

#### 独立 JSON 进程退出收据 (`scratch/code_check_receipt_open01_pass.json`)

```json
{
  "command": [
    "/home/man_shan_ji/xnlh-venv/bin/python",
    "quant/scripts/code_check.py",
    "--full"
  ],
  "interpreter": "/home/man_shan_ji/xnlh-venv/bin/python",
  "interpreter_sha256": "e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f",
  "cwd": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01",
  "env_xnlh_data_dir": "/mnt/d/XNLH/scratch/fresh_data",
  "git_commit": "8ffb30a41e102fc4f7661a745b4b55b639b0a146",
  "ops_bin_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/quant-rs/target/release/xnlh-ops",
  "ops_bin_size_bytes": 8211032,
  "ops_bin_sha256": "03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d",
  "backtest_cli_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/quant-rs/target/release/backtest-cli",
  "backtest_cli_size_bytes": 2794896,
  "backtest_cli_sha256": "1eac9f8512f864df75fd24a0f9389b4f8d9f49dd4f8d0daf6ef7cd0639a99e4f",
  "proc_returncode": 0,
  "elapsed_seconds_monotonic": 357.84,
  "time_start_utc": "2026-10-18T15:22:07.762128+00:00",
  "time_end_utc": "2026-10-18T15:27:40.309740+00:00",
  "log_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261018-OPEN01/scratch/code_check_full_open01_pass.log"
}
```


