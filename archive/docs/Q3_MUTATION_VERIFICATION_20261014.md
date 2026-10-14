# Q3 风控边界突变验证报告 (T-VERIFY-20261014-Q3)

- **任务标识**: `T-VERIFY-20261014-Q3`
- **执行 Agent**: `agy`
- **独立验收 Agent**: `codex`
- **基线提交**: `origin/main` @ `2e94b092e3fd754fca334bc4e9878bc4f00e965a`
- **返工分支**: `agy/T-VERIFY-20261014-Q3-rework`
- **执行环境**: WSL (Ubuntu-24.04), `cargo test`；执行报告未记录完整 rustc 版本
- **验收依据与输入**: `codex/T-VERIFY-20261014-Q3-review@1a8cfa0` ([Q3审阅记录](../../archive/docs/Q3_MUTATION_REVIEW_20261014.md))
- **执行日期**: 2026-10-14 (UTC)
- **任务目标**: 证明现有测试能够有效识别故意改坏的风控逻辑（突变验证 / Mutation Testing）。本任务只做验证和证据登记，不修改业务代码，不部署。

---

## 一、验证规程与执行标准

1. **基准测试**: 在纯净基线源码上运行目标定向单测，记录命令、实际运行测试数量、stdout/stderr 与真实退出码（`0`）。
2. **施加最小逻辑突变**: 仅对目标逻辑施加单行最小改动（如边界等号 `>=` 改 `>` 或条件旁路），由 `git diff` 导出真实补丁。
3. **突变测试与杀死确认**: 在同一隔离 worktree 内运行相同命令，捕获目标断言 Panic 现场、精确失败代码行号与真实失败退出码（`101`），确认测试有效杀死突变。排除编译失败、环境错误或 0 tests 误判。
4. **恢复一致与复测**: `git checkout` 恢复源码，比对 SHA256 确认逐字节一致，复测相同测试确认返回 `0`。

---

## 二、五项风控边界突变真实实测记录

### 1. 日损 5% (`DAILY_LOSS_LIMIT = 0.05`)

- **业务逻辑与语义**: 当当日亏损比例达到或超过 5.0% (`daily_loss >= DAILY_LOSS_LIMIT`) 时，触发 `self.trip` 熔断拦截后续开仓。
- **源码位置**: [quant-rs/bins/xnlh-real/src/breaker.rs:469](../../quant-rs/bins/xnlh-real/src/breaker.rs#L469)
- **基线源文件 SHA256**: `7e32023fbebabf6f768c9bfcfd97c1eb04a0fa7049a83745066f6a07d516f992`
- **定向测试**: `breaker::tests::test_daily_loss_limit_reverse_and_boundary`
- **执行命令**: `cd quant-rs && cargo test -p xnlh-real test_daily_loss_limit_reverse_and_boundary`
- **基准测试结果**:
  - 运行数量: 1 test (0 failed; 112 filtered out)
  - 关键输出: `2026-10-14 11:34:57 [Breaker] TRIPPED! Reason: Daily loss limit exceeded (5.00% >= 5.00%)`
  - 退出码: `0`
- **真实 Git Diff**:
  ```diff
  diff --git a/quant-rs/bins/xnlh-real/src/breaker.rs b/quant-rs/bins/xnlh-real/src/breaker.rs
  index 8c555a5..ab0e055 100644
  --- a/quant-rs/bins/xnlh-real/src/breaker.rs
  +++ b/quant-rs/bins/xnlh-real/src/breaker.rs
  @@ -466,7 +466,7 @@ impl BreakerMonitor {

           if self.day_start_equity > 0.0 {
               let daily_loss = (self.day_start_equity - current_equity) / self.day_start_equity;
  -            if daily_loss >= DAILY_LOSS_LIMIT {
  +            if daily_loss > DAILY_LOSS_LIMIT {
                   let reason = format!(
                       "Daily loss limit exceeded ({:.2}% >= {:.2}%)",
                       daily_loss * 100.0,
  ```
- **突变测试结果**:
  - 退出码: `101`
  - 失败日志与断言:
    ```text
    running 1 test
    test breaker::tests::test_daily_loss_limit_reverse_and_boundary ... FAILED

    failures:

    ---- breaker::tests::test_daily_loss_limit_reverse_and_boundary stdout ----

    thread 'breaker::tests::test_daily_loss_limit_reverse_and_boundary' (9573) panicked at bins/xnlh-real/src/breaker.rs:1677:9:
    日损恰好 5.0% 必须拦截交易
    note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

    failures:
        breaker::tests::test_daily_loss_limit_reverse_and_boundary

    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 112 filtered out; finished in 0.03s
    ```
- **恢复与复测**: `git checkout` 恢复，SHA256 恢复为 `7e32023f...`，复测结果 `ok. 1 passed; 0 failed`，退出码 `0`。
- **保护结论**: 突变被目标断言（`breaker.rs:1677`）精确杀死。测试锁定了日损恰好达到 5.0% 的临界点拦截。

---

### 2. 最大回撤 10% (`MAX_DRAWDOWN_LIMIT = 0.10`)

- **业务逻辑与语义**: 当从历史峰值权益回撤达到或超过 10.0% (`dd >= MAX_DRAWDOWN_LIMIT`) 时，触发 `self.trip` 熔断。
- **源码位置**: [quant-rs/bins/xnlh-real/src/breaker.rs:457](../../quant-rs/bins/xnlh-real/src/breaker.rs#L457)
- **基线源文件 SHA256**: `7e32023fbebabf6f768c9bfcfd97c1eb04a0fa7049a83745066f6a07d516f992`
- **定向测试**: `breaker::tests::test_mdd_trip_uses_persisted_peak`
- **执行命令**: `cd quant-rs && cargo test -p xnlh-real test_mdd_trip_uses_persisted_peak`
- **基准测试结果**:
  - 运行数量: 1 test (0 failed; 112 filtered out)
  - 关键输出: `2026-10-14 11:38:32 [Breaker] TRIPPED! Reason: Max drawdown exceeded (10.08% >= 10.00%)`
  - 退出码: `0`
- **真实 Git Diff**:
  ```diff
  diff --git a/quant-rs/bins/xnlh-real/src/breaker.rs b/quant-rs/bins/xnlh-real/src/breaker.rs
  index 8c555a5..e025c72 100644
  --- a/quant-rs/bins/xnlh-real/src/breaker.rs
  +++ b/quant-rs/bins/xnlh-real/src/breaker.rs
  @@ -454,7 +454,7 @@ impl BreakerMonitor {
           }

           let dd = (self.peak_equity - current_equity) / self.peak_equity;
  -        if dd >= MAX_DRAWDOWN_LIMIT {
  +        if false && dd >= MAX_DRAWDOWN_LIMIT {
               let reason = format!(
                   "Max drawdown exceeded ({:.2}% >= {:.2}%)",
                   dd * 100.0,
  ```
- **突变测试结果**:
  - 退出码: `101`
  - 失败日志与断言:
    ```text
    running 1 test
    test breaker::tests::test_mdd_trip_uses_persisted_peak ... FAILED

    failures:

    ---- breaker::tests::test_mdd_trip_uses_persisted_peak stdout ----

    thread 'breaker::tests::test_mdd_trip_uses_persisted_peak' (11706) panicked at bins/xnlh-real/src/breaker.rs:1604:9:
    assertion failed: !m.check_and_update(&conn, 107.9, now, true).unwrap()
    note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

    failures:
        breaker::tests::test_mdd_trip_uses_persisted_peak

    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 112 filtered out; finished in 0.03s
    ```
- **恢复与复测**: `git checkout` 恢复，SHA256 恢复为 `7e32023f...`，复测结果 `ok. 1 passed; 0 failed`，退出码 `0`。
- **保护结论与边界收窄**:
  - 该测试用例设定 `peak_equity = 120.0, current_equity = 107.9`（回撤为 `(120 - 107.9)/120 = 10.08%`），通过旁路熔断条件突变证实了熔断缺失会被 `breaker.rs:1604` 断言杀死；
  - **收窄边界**: 现有用例未测试恰好 10.00% 的等号临界点输入，本次仅证明约 10.08% 回撤下的熔断保护能力，不声称 10.00% 绝对等号边界已被覆盖。

---

### 3. 连续亏损 6 次 (`CONSECUTIVE_LOSS_LIMIT = 6`)

- **业务逻辑与语义**: 当连续亏损笔数达到 6 次 (`consecutive_losses >= CONSECUTIVE_LOSS_LIMIT`) 时，触发 `self.trip` 熔断并持久化停止信号。
- **源码位置**: [quant-rs/bins/xnlh-real/src/breaker.rs:480](../../quant-rs/bins/xnlh-real/src/breaker.rs#L480)
- **基线源文件 SHA256**: `7e32023fbebabf6f768c9bfcfd97c1eb04a0fa7049a83745066f6a07d516f992`
- **定向测试**: `breaker::tests::test_consecutive_trip_and_persistence`
- **执行命令**: `cd quant-rs && cargo test -p xnlh-real test_consecutive_trip_and_persistence`
- **基准测试结果**:
  - 运行数量: 1 test (0 failed; 112 filtered out)
  - 关键输出: `2026-10-14 11:39:29 [Breaker] TRIPPED! Reason: Consecutive loss limit reached (6 >= 6)`
  - 退出码: `0`
- **真实 Git Diff**:
  ```diff
  diff --git a/quant-rs/bins/xnlh-real/src/breaker.rs b/quant-rs/bins/xnlh-real/src/breaker.rs
  index 8c555a5..c5f45d0 100644
  --- a/quant-rs/bins/xnlh-real/src/breaker.rs
  +++ b/quant-rs/bins/xnlh-real/src/breaker.rs
  @@ -477,7 +477,7 @@ impl BreakerMonitor {
               }
           }

  -        if self.consecutive_losses >= CONSECUTIVE_LOSS_LIMIT {
  +        if self.consecutive_losses > CONSECUTIVE_LOSS_LIMIT {
               let reason = format!(
                   "Consecutive loss limit reached ({} >= {})",
                   self.consecutive_losses, CONSECUTIVE_LOSS_LIMIT
  ```
- **突变测试结果**:
  - 退出码: `101`
  - 失败日志与断言:
    ```text
    running 1 test
    test breaker::tests::test_consecutive_trip_and_persistence ... FAILED

    failures:

    ---- breaker::tests::test_consecutive_trip_and_persistence stdout ----

    thread 'breaker::tests::test_consecutive_trip_and_persistence' (12373) panicked at bins/xnlh-real/src/breaker.rs:1576:9:
    6 连亏必须 trip
    note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

    failures:
        breaker::tests::test_consecutive_trip_and_persistence

    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 112 filtered out; finished in 0.03s
    ```
- **恢复与复测**: `git checkout` 恢复，SHA256 恢复为 `7e32023f...`，复测结果 `ok. 1 passed; 0 failed`，退出码 `0`。
- **保护结论**: 突变被目标断言（`breaker.rs:1576`）精确杀死。测试锁定了连续亏损达到恰好 6 笔时的即时熔断。

---

### 4. 单标的仓位上限 20% (`WEIGHT_PER_ASSET = 0.20`)

- **业务逻辑与语义**:
  - **资金权重契约**: 单标的分配资金权重为净值的 20%（`pub const WEIGHT_PER_ASSET: f64 = 0.20;`）；
  - **杠杆与名义敞口**: 实盘杠杆为 2.0x (`LEVERAGE = 2.0`)，单标的名义敞口为净值的 40% (`target_notional = equity * WEIGHT_PER_ASSET * LEVERAGE`)；
  - **并发容量**: 最大标的数为 5 (`MAX_POSITIONS = 5`)，5 仓打满时总保证金占净值 100%，名义总敞口为 200%。严禁将 20% 混同为名义敞口口径。
- **源码位置**: [quant-rs/bins/xnlh-real/src/config.rs:20](../../quant-rs/bins/xnlh-real/src/config.rs#L20)
- **基线源文件 SHA256**: `fde602f65826036dcec7daaef4b84cbadf3f006b284376a66a14d16cb70ee3a1`
- **定向测试**: `engine::tests::test_risk_boundary_weight_per_asset_and_max_positions`
- **执行命令**: `cd quant-rs && cargo test -p xnlh-real test_risk_boundary_weight_per_asset_and_max_positions`
- **基准测试结果**:
  - 运行数量: 1 test (0 failed; 112 filtered out)
  - 退出码: `0`
- **真实 Git Diff**:
  ```diff
  diff --git a/quant-rs/bins/xnlh-real/src/config.rs b/quant-rs/bins/xnlh-real/src/config.rs
  index 4506ae8..2d89c02 100644
  --- a/quant-rs/bins/xnlh-real/src/config.rs
  +++ b/quant-rs/bins/xnlh-real/src/config.rs
  @@ -17,7 +17,7 @@ fn has_valid_db(dir: &Path) -> bool {
   }

   pub const LEVERAGE: f64 = 2.0;
  -pub const WEIGHT_PER_ASSET: f64 = 0.20;
  +pub const WEIGHT_PER_ASSET: f64 = 0.25;
   pub const MAX_POSITIONS: usize = 5;

   // SL/TP Plan C 基线
  ```
- **突变测试结果**:
  - 退出码: `101`
  - 失败日志与断言:
    ```text
    running 1 test
    test engine::tests::test_risk_boundary_weight_per_asset_and_max_positions ... FAILED

    failures:

    ---- engine::tests::test_risk_boundary_weight_per_asset_and_max_positions stdout ----

    thread 'engine::tests::test_risk_boundary_weight_per_asset_and_max_positions' (12985) panicked at bins/xnlh-real/src/engine.rs:4780:9:
    assertion `left == right` failed: 单标的名义权重必须为 0.20
      left: 0.25
     right: 0.2
    note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

    failures:
        engine::tests::test_risk_boundary_weight_per_asset_and_max_positions

    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 112 filtered out; finished in 0.01s
    ```
- **恢复与复测**: `git checkout` 恢复，SHA256 恢复为 `fde602f6...`，复测结果 `ok. 1 passed; 0 failed`，退出码 `0`。
- **保护结论与边界收窄**:
  - 突变被目标断言（`engine.rs:4780`）精确杀死；
  - **收窄边界**: 该测试仅验证了 `WEIGHT_PER_ASSET` 常量契约、测试内的算术推算（$500 净值下 20% 权重 2x 杠杆名义为 $200）以及 mock 仓位向量达到 5 仓时的拦截逻辑；本测试**未调用生产真实下单/开仓网络路径**，不能据此证明真实下单链路中全部仓位拦截逻辑已端到端验收。

---

### 5. 持仓超时 3h (`MAX_HOLD_HOURS = 3`)

- **业务逻辑与语义**: 止盈止损引擎在每次评估出场时，当持仓小时数达到或超过阈值 (`hours_held >= self.config.max_hold`) 且配置了超时时，触发 `ExitKind::Timeout` 平仓信号。
- **源码位置**: [quant-rs/crates/sltp-engine/src/lib.rs:1286](../../quant-rs/crates/sltp-engine/src/lib.rs#L1286)
- **基线源文件 SHA256**: `04deb2477493a6a71162fc848e56089c533d789ceb7bc8b4f41eda4f8768dbe3`
- **定向测试**: `engine::tests::test_max_hold_hours_timeout_exit_boundary`
- **执行命令**: `cd quant-rs && cargo test -p xnlh-real test_max_hold_hours_timeout_exit_boundary`
- **基准测试结果**:
  - 运行数量: 1 test (0 failed; 112 filtered out)
  - 退出码: `0`
- **真实 Git Diff**:
  ```diff
  diff --git a/quant-rs/crates/sltp-engine/src/lib.rs b/quant-rs/crates/sltp-engine/src/lib.rs
  index 5c903db..bef1c6d 100644
  --- a/quant-rs/crates/sltp-engine/src/lib.rs
  +++ b/quant-rs/crates/sltp-engine/src/lib.rs
  @@ -1283,7 +1283,7 @@ impl RustSLTPEngine {
               }

               // 3. Timeout (3 Hours)
  -            if self.config.max_hold > 0 && hours_held >= self.config.max_hold {
  +            if self.config.max_hold > 0 && hours_held > self.config.max_hold {
                   return Ok(Some(ExitSignal {
                       kind: ExitKind::Timeout,
                       price: cur,
  ```
- **突变测试结果**:
  - 退出码: `101`
  - 失败日志与断言:
    ```text
    running 1 test
    test engine::tests::test_max_hold_hours_timeout_exit_boundary ... FAILED

    failures:

    ---- engine::tests::test_max_hold_hours_timeout_exit_boundary stdout ----

    thread 'engine::tests::test_max_hold_hours_timeout_exit_boundary' (14103) panicked at bins/xnlh-real/src/engine.rs:4856:9:
    持仓达到 3 小时必须触发超时平仓
    note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace

    failures:
        engine::tests::test_max_hold_hours_timeout_exit_boundary

    test result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; 112 filtered out; finished in 0.01s
    ```
- **恢复与复测**: `git checkout` 恢复，SHA256 恢复为 `04deb247...`，复测结果 `ok. 1 passed; 0 failed`，退出码 `0`。
- **保护结论与边界收窄**:
  - 突变被目标断言（`engine.rs:4856`）精确杀死；
  - **收窄边界**: 测试实际传入的是整数小时 `hours_held: usize` (1, 2, 3, 4)，未测试浮点小时（无 2.99h 用例）；用例仅测试了多单方向（`pos.direction = 1`，对应 `lib.rs:1286`），空单超时出场分支（`pos.direction = -1`，对应 `lib.rs:1341`）未在本次测试中做突变验证。

---

## 三、总结与覆盖边界收窄说明

### 1. 五项突变杀死对照表

| 序号 | 目标风控边界 | 突变方式 | 杀死该突变的定向单测 | 失败断言代码位置 | 真实退出码 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | 日损 5% | `>=` 突变为 `>` | `breaker::tests::test_daily_loss_limit_reverse_and_boundary` | `breaker.rs:1677` | `101` |
| **2** | 最大回撤 10% | 旁路条件 (`false &&`) | `breaker::tests::test_mdd_trip_uses_persisted_peak` | `breaker.rs:1604` | `101` |
| **3** | 连续亏损 6 次 | `>=` 突变为 `>` | `breaker::tests::test_consecutive_trip_and_persistence` | `breaker.rs:1576` | `101` |
| **4** | 单标的仓位上限 20% | `0.20` 突变为 `0.25` | `engine::tests::test_risk_boundary_weight_per_asset_and_max_positions` | `engine.rs:4780` | `101` |
| **5** | 持仓超时 3h | `>=` 突变为 `>` | `engine::tests::test_max_hold_hours_timeout_exit_boundary` | `engine.rs:4856` | `101` |

### 2. 覆盖边界收窄与声明
1. **测试防御范围**: 本次突变验证严格证明了上述 5 项在被故意改坏时，会被对应的定向单元测试以目标断言 Panic 准确识别并杀死。
2. **非全链路声明**:
   - 20% 仓位验证为常量契约与测试内计算，不代表生产开仓/下单外部交互链路的全部防御；
   - 最大回撤测试为约 10.08%（120 跌至 107.9）的熔断验证，不声称 10.00% 临界等号边界已覆盖；
   - 3h 超时出场测试实际传入整数小时 (1/2/3/4) 且仅针对多单方向，空单超时出场分支本次未施加突变验证。
3. **环境与生产隔离**:
   - 业务源码在所有测试后已恢复逐字节一致，未对生产或业务代码造成任何修改；
   - 本任务纯属本地只读/突变离线测试，未连接生产服务器、未读取生产数据库、未修改线上风控 Gate。


## 四、codex 独立证据审阅（2026-10-14 12:12:17 UTC）

- 对象：agy/T-VERIFY-20261014-Q3-rework@c83ebcec4f7eef0c21f99b210fd73062478fa07a，基线2e94b092e3fd754fca334bc4e9878bc4f00e965a。结论：本次限定五个代表突变的交付审阅通过，文档候选待用户批准合入。
- 独立核对：三个基线源文件SHA与Git字节一致；逐项按报告中的单行改动在内存生成突变文件，计算Git blob SHA1，五组原/突变对象哈希全部与报告index行一致。五个hunk的原始上下文与基线对应，失败行确实落在目标测试断言；源文件最终差分为空。
- 主干内容：分支基于最新main2e94b09，未删除协作接力；DECISIONS字节未改，TASK_BOARD既有协作段保留。git diff --check通过。当前候选补入上轮审阅归档以修复报告链接，并保留原返工依据；旧agy9744f6d不作为通过证据。
- 执行来源与限制：基准/突变/恢复执行结果来自agy本轮报告及用户转交记录，所述实际运行1test、失败101及恢复0与目标用例和变更一致。codex本轮没有重新执行cargo或重新验证运行耗时；此结论不是第二套独立环境运行证明，也不扩展为全部资金/下单路径验收。
- 覆盖边界：20%为常量契约及测试内计算；回撤为约10.08%的旁路突变；3h为整数小时多单分支，空单分支未突变。未增加测试、修改参数或业务源码、访问生产。先结束此单，L3独立环境构建证据为下一张，Q1其后。
- 验收收据：本地scratch/Q3-review/check-c83.json。候选codex/T-VERIFY-20261014-Q3-acceptance仅提交本报告、上轮审阅归档和TASK_BOARD；按文档级检查，不跑全量门禁。相对链接、围栏及差分核对后推送，未合主干。
