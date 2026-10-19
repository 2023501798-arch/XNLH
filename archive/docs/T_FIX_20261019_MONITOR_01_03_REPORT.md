# T-FIX-20261019-MONITOR-01-03: 巡检与告警失效三项单批修复实施报告

> **工单编号**: T-FIX-20261019-MONITOR-01-03  
> **执行人**: agy  
> **基线分支**: `origin/main@bca404a` (独立分支 `agy/T-FIX-20261019-MONITOR-01-03` 与独立 worktree)  
> **主审工单**: `archive/docs/MONITOR_FIX_WORK_ORDER_CODEX_20261019.md` (Commit: `f04e9c0`)  
> **受测产物**: `quant-rs/target/release/xnlh-ops`  
> **产物大小**: `8,235,448` 字节  
> **产物 SHA256**: `4364f4e98b595c5509a9223c56c7169ed920cdcc28105055026b1c8cd51ea7d5`  
> **纪律边界**: 本批仅修改 `heartbeat.rs` 与同 crate 单测；不拆模块、不改公共库、不改交易引擎与风控；不改连续判定阈值与现役陈旧阈值；不跑全量门禁、不合入 `main`、不操作生产。

---

## 一、改动清单与实现说明

本次改动严格限定在 `quant-rs/bins/xnlh-ops/src/heartbeat.rs`（差分: +541 / -22 行），具体落地点如下：

### 1. MON01：业务检查失败传播非零退出码
- **改动位置**: `heartbeat.rs#L425-L450` (`run_heartbeat`)
- **实现逻辑**:
  `run_heartbeat` 接收 `run_heartbeat_internal` 返回的 `problems: Vec<String>`。
  当 `!problems.is_empty()` 时，在保留所有 stdout 诊断打印（`[FAIL n]`）及状态正常落盘之后，通过 `anyhow::bail!("heartbeat check failed ({} problems): {}", ...)` 向上抛出错误。
- **退出码传播**:
  `main.rs` 中 `Commands::Heartbeat` 接收并返回 `Result<()>`，操作系统直接捕获非零退出码（退出码 1）。当系统无故障时正常返回 `Ok(())`（退出码 0）。

### 2. MON02：bar/equity/Gate 三类时间源未来时间戳统一显式校验
- **改动位置**: `heartbeat.rs#L290-L370` (`check_signals`)
- **实现逻辑**:
  三类时间源统一在计算 `age_minutes` 后先判定 `age < 0.0`：
  - **Bar**: 若 `age < 0.0`，推入 `{sym}: bar timestamp in future ({:.1}min ahead)`；
  - **Equity**: 若 `age < 0.0`，推入 `engine equity timestamp in future ({:.1}min ahead)`；
  - **Breadth Gate**: 若 `age < 0.0`，推入 `breadth_gate_state asof in future ({:.1}h ahead)`。
- **阈值契约保留**:
  严格沿用现役正向陈旧阈值（Bar 150m、Equity 10m、Gate 36h），不自行增加容差；等于 `now` 正常放行，非法格式仍旧报错。

### 3. MON03：损坏状态文件明确失败与安全原子保存
- **改动位置**:
  - `load_state` (`heartbeat.rs#L65-L77`):
    - 首次 NotFound 返回 `Ok(HeartbeatState::default())`；
    - 文件存在但为空（0 字节）、残缺 JSON 或反序列化失败时，返回明确 `Err`，禁止静默折叠为 default。
  - `run_heartbeat_internal` (`heartbeat.rs#L455-L475`):
    - 坏状态处理采用最小失败路径：输出 `[FAIL] 状态文件损坏或不可读` 诊断；
    - 保留原损坏文件原件不予清空或覆盖，并复制一份唯一 `.corrupt.<timestamp>.json` 备份；
    - 直接返回 `Err`，不执行正常 OK 分支、不写健康 `last_ok`/`daily_ping`；
    - 连续第二次运行因原件保留依然报告坏状态，不误判为首次启动。
  - `save_state` (`heartbeat.rs#L79-L135`):
    - 同目录下创建包含 PID 与纳秒 nonce 的临时文件（`.{name}.tmp.{pid}.{nonce}`）；
    - 写完后执行 `sync_all` 刷盘，通过 `std::fs::rename` 原子替换原文件；
    - 失败清理临时文件并返回上下文，原完整状态不被提前清空；成功不留临时残留。

---

## 二、先红后绿 (Red-to-Green) 验证记录

### 1. 先红 (RED) 阶段：旧实现上的反向用例失败收据
在改动业务实现前，针对三项缺陷注入反例探针，运行 `cargo test`，三个测试全部失败：
```text
failures:

---- heartbeat::tests::test_reverse_probe_corrupt_state stdout ----
thread 'heartbeat::tests::test_reverse_probe_corrupt_state' panicked:
assertion `left != right` failed: 坏状态文件绝不能静默折叠为 default 状态 (fail_count=0)
  left: HeartbeatState { fail_count: 0, last_alert: 0.0, last_ok: 0.0, last_daily_ping: None }
 right: HeartbeatState { fail_count: 0, last_alert: 0.0, last_ok: 0.0, last_daily_ping: None }

---- heartbeat::tests::test_reverse_probe_run_heartbeat_exit_propagation stdout ----
[heartbeat] 监控池 (code-default): ["SNDK", "SPCX"]
[FAIL 1] alpha_os.db not found; trading_log.db not found
thread 'heartbeat::tests::test_reverse_probe_run_heartbeat_exit_propagation' panicked:
业务检查失败时 run_heartbeat 必须返回 Err 传播非零退出码, 实际返回: Ok(())

---- heartbeat::tests::test_reverse_probe_future_timestamps stdout ----
thread 'heartbeat::tests::test_reverse_probe_future_timestamps' panicked:
未来 Bar 必须被判定为故障, 实际输出: []

failures:
    heartbeat::tests::test_reverse_probe_corrupt_state
    heartbeat::tests::test_reverse_probe_future_timestamps
    heartbeat::tests::test_reverse_probe_run_heartbeat_exit_propagation

test result: FAILED. 0 passed; 3 failed; 0 ignored; 0 measured; 81 filtered out; finished in 0.12s
```

### 2. 后绿 (GREEN) 阶段：新实现正式单元测试全部通过
实施修复后，完善为 4 组正式回归套件，全量 85 项单测 100% 通过（耗时 1.55s）：
- `test_future_and_boundary_timestamps_per_source`: 逐一覆盖 Bar、Equity、Gate 三类源在“未来(+2h)”、“等于now”、“超期陈旧”及“无法解析”四种状态下的归属诊断，三源新鲜全绿无告警；
- `test_corrupt_state_handling_and_backup`: 覆盖首次缺文件、旧完整格式、残缺 JSON、0 字节、类型错误，实测生成 `.corrupt` 备份、原件保留、连续二次运行仍失败；
- `test_atomic_save_state`: 验证原子写入与无 `.tmp` 遗留；
- `test_run_heartbeat_propagates_business_failure_as_err`: 验证业务失败 Err 传播与全绿 Ok(())。
```text
running 85 tests
...
test heartbeat::tests::test_atomic_save_state ... ok
test heartbeat::tests::test_corrupt_state_handling_and_backup ... ok
test heartbeat::tests::test_pool_symbols_fallback ... ok
test heartbeat::tests::test_alert_threshold_and_cooldown ... ok
test heartbeat::tests::test_double_signal_evaluation ... ok
test heartbeat::tests::test_daily_ping_and_fail_reset ... ok
test heartbeat::tests::test_run_heartbeat_propagates_business_failure_as_err ... ok
test heartbeat::tests::test_future_and_boundary_timestamps_per_source ... ok
...
test result: ok. 85 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.55s
```

---

## 三、真实 Release 二进制离线黑盒实测收据

在完全隔离的私有 CWD 与临时数据目录下，设置 `TELEGRAM_BOT_TOKEN=''` 与 `TELEGRAM_CHAT_ID=''`，调用新构建的 release 二进制执行黑盒验证，原始输出如下：

```json
{
  "pa_exit": 1,
  "pa_stdout": "[heartbeat] 监控池 (code-default): [\"SNDK\", \"SPCX\"]\n[FAIL 1] alpha_os.db not found; trading_log.db not found",
  "st_a": {
    "fail_count": 1,
    "last_alert": 0.0,
    "last_ok": 0.0,
    "last_daily_ping": null
  },
  "pb_exit": 1,
  "pb_stdout": "[heartbeat] 监控池 (pool_symbols): [\"SNDK\", \"SPCX\"]\n[FAIL 1] SNDK: bar timestamp in future (120.0min ahead)",
  "pc1_exit": 1,
  "pc2_exit": 1,
  "pd_exit": 0,
  "pd_stdout": "[heartbeat] 监控池 (pool_symbols): [\"SNDK\", \"SPCX\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 09:48:43",
  "st_d": {
    "fail_count": 0,
    "last_alert": 0.0,
    "last_ok": 1792403323.0,
    "last_daily_ping": null
  }
}
```

### 收据逐项核验结果:
1. **场景 A (缺库)**: `pa_exit: 1`（非零退出），stdout 输出 `[FAIL 1]`，状态文件落盘保存 `fail_count: 1`；
2. **场景 B (未来 Bar)**: `pb_exit: 1`（非零退出），stdout 输出 `[FAIL 1] SNDK: bar timestamp in future (120.0min ahead)`，不包含 `[OK]`；
3. **场景 C (坏状态)**:
   - 运行 1 退出码: `1`，原文件字节未变，生成了 `.corrupt` 备份；
   - 连续运行 2 退出码: `1`，持续报错，未被当作首次启动；
4. **场景 D (全量新鲜健康)**: `pd_exit: 0`（退出码 0），stdout 输出 `[OK]`，状态文件 `fail_count` 重置为 0，`last_ok` 正常更新。

---

## 四、格式化与静态检查验证

- **`cargo fmt --check`**: `100% PASS`（0 diff）；
- **`cargo clippy --all-targets -- -D warnings`**: `Finished dev profile, 0 warnings`。

---

## 五、交付结论

- MON01–03 最小单批修复与定向单测已全部完成并闭环；
- 真实 CLI 产物与源码严格绑定；
- 草稿就绪，交付 codex 预审；预审确认后再跑全量门禁。
