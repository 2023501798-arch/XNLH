# T-FIX-20261019-MONITOR-01-03: 巡检与告警失效三项单批修复实施报告 (含 R1–R3 预审返工)

> **工单编号**: T-FIX-20261019-MONITOR-01-03
> **执行人**: agy
> **基线分支**: `origin/main@bca404a` (独立分支 `agy/T-FIX-20261019-MONITOR-01-03` 与独立 worktree)
> **主审工单**: `archive/docs/MONITOR_FIX_WORK_ORDER_CODEX_20261019.md` (Commit: `f04e9c0`)
> **集中预审**: `archive/docs/MONITOR_01_03_PREREVIEW_CODEX_20261019.md` (Commit: `f090d06`)
> **集中复核**: `archive/docs/MONITOR_01_03_RECHECK_CODEX_20261019.md` (Commit: `1c9727c`)
> **最终业务候选**: `ec90225801e72fa8be75f5d6867e9d3a001e99b8`
> **受测产物**: `quant-rs/target/release/xnlh-ops`
> **产物大小**: `8,240,696` 字节
> **产物 SHA256**: `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`
> **门禁结果**: `code_check.py --full` 13/13 PASS (proc_returncode: 0, 耗时 207.32s)
> **纪律边界**: 本批仅修改 `heartbeat.rs` 与同 crate 单测；不拆模块、不改公共库、不改交易引擎与风控；不改连续判定阈值与现役陈旧阈值；全量门禁 13/13 通过；不合入 `main`、不操作生产。

---

## 一、改动清单与实现说明

本次修改严格限定在 `quant-rs/bins/xnlh-ops/src/heartbeat.rs`，落实 MON01–MON03 基础修复及 codex 集中预审 R1–R3 返工点：

### 1. MON01：业务检查失败传播非零退出码
- **改动位置**: `heartbeat.rs` (`run_heartbeat`)
- **实现逻辑**:
  `run_heartbeat` 接收 `run_heartbeat_internal` 返回的 `problems: Vec<String>`。当 `!problems.is_empty()` 时，保留所有 stdout 诊断打印（`[FAIL n]`）及状态正常落盘后，通过 `anyhow::bail!("heartbeat check failed ({} problems): {}", ...)` 向上抛出错误。
- **退出码传播**:
  `main.rs` 中 `Commands::Heartbeat` 接收并返回 `Result<()>`，操作系统直接捕获数字退出码 1；全绿时返回 `Ok(())`（退出码 0）。

### 2. MON02：bar/equity/Gate 三类时间源未来时间戳显式校验
- **改动位置**: `heartbeat.rs` (`check_signals`)
- **实现逻辑**:
  三类时间源统一在计算 `age_minutes` 后先判定 `age < 0.0`：
  - **Bar**: 若 `age < 0.0`，推入 `{sym}: bar timestamp in future ({:.1}min ahead)`；
  - **Equity**: 若 `age < 0.0`，推入 `engine equity timestamp in future ({:.1}min ahead)`；
  - **Breadth Gate**: 若 `age < 0.0`，推入 `breadth_gate_state asof in future ({:.1}h ahead)`。
- **阈值契约保留**:
  严格沿用现役正向陈旧阈值（Bar 150m、Equity 10m、Gate 36h），等于 `now` 正常放行，非法格式报错。

### 3. MON03 & R1：异常状态路径与符号链接严格分型拦截
- **改动位置**: `load_state`、`save_state_with_renamer` 与 `run_heartbeat_internal`
- **实现逻辑 (R1 返工闭环)**:
  - **元数据严格分型**: 使用 `std::fs::symlink_metadata` 检查目录项本身（不跟随符号链接）。仅当返回错误且 `kind == io::ErrorKind::NotFound` 时，才判定为真正的首次冷启动并返回 `Ok(HeartbeatState::default())`；其他 IO 错误明确返回 `Err`。
  - **异常符号链接拦截**: 若目录项是符号链接，通过 `std::fs::canonicalize` 解析目标。若为循环链接（`os error 40` / `ELOOP`）或悬空链接（`NotFound`），明确返回 `Err("状态文件为异常符号链接（悬空或循环）...")`；若目标不是普通文件（如指向目录）也返回 `Err`。
  - **合法符号链接支持**: 若符号链接指向真实普通文件，`load_state` 读取真实目标；`save_state` 解析其 `canonicalize` 目标并在目标所在目录创建临时文件原子重命名替换目标，**符号链接本身保持不变（不被 unlink 或覆盖为普通文件）**。
  - **损坏现场保护**: `run_heartbeat_internal` 仅当状态文件为普通文件时复制 `.corrupt.<ts>.json` 备份；若是异常符号链接则保持原链接现场不予修改或覆写，直接返回 `Err`。连续多次运行依然报错退出码 1，原件保持，绝不被误判为首次冷启动，也绝不覆写为健康状态。

### 4. R2 & R3：测试自身隔离与失败路径回归
- **R2 测试安全隔离**:
  - 彻底移除直接在测试进程中调用 `run_heartbeat` 的脆弱用例，避免其扫描 `/opt/xnlh/.env`、`.env` 或继承全局环境变量导致意外向外发真实 Telegram。
  - 新增 `test_run_heartbeat_internal_mock_sender`：内部逻辑测试全部使用纯假 sender（`|_| async { false }`），零外部网络与环境变量依赖。
  - 新增 `test_cli_heartbeat_exit_codes_and_symlinks`：正式 CLI 黑盒测试使用独立的私有子进程、私有 CWD 与临时数据目录，显式传递 `TELEGRAM_BOT_TOKEN=""` 与 `TELEGRAM_CHAT_ID=""`，不在并行 Rust 测试进程里调用 `set_var`/`set_current_dir`。
- **R3 原子写失败回归**:
  - `save_state` 提炼为 `save_state_with_renamer`，默认传入 `std::fs::rename`。
  - 新增 `test_atomic_save_state_failures_and_cleanup`：
    1. 注入 rename 失败：验证返回 `Err`、旧状态文件完整保留（`fail_count: 77` 未被提前清空或截断）、临时文件被精确清理无遗留；
    2. 目录只读权限失败：在只读目录（`0o555`）下尝试写状态文件，验证返回 `Err`、旧状态保留；
    3. 路径为目录：验证直接报错，目录未被破坏。

---

## 二、先红后绿 (Red-to-Green) 验证记录

### 1. 先红 (RED) 阶段：旧实现与 R1 符号链接漏判反例收据
在旧候选实现上运行 codex 边界探针，循环链接与悬空链接被 `Path::exists()` 错误折叠为不存在，并在随后写入时将符号链接替换为普通健康 JSON：
```json
{
  "loop": {
    "returncode": 0,
    "is_symlink_after": false,
    "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 10:51:30"
  },
  "dangling": {
    "returncode": 0,
    "is_symlink_after": false,
    "stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 10:51:30"
  }
}
```

### 2. 后绿 (GREEN) 阶段：新实现单元与 CLI 回归套件全部通过
实施 R1–R3 返工后，运行 `cargo test --manifest-path quant-rs/Cargo.toml -p xnlh-ops --bin xnlh-ops`，86 项测试 100% 全部通过（耗时 1.52s）：
```text
running 86 tests
...
test heartbeat::tests::test_future_and_boundary_timestamps_per_source ... ok
test heartbeat::tests::test_corrupt_state_handling_and_backup ... ok
test heartbeat::tests::test_atomic_save_state_failures_and_cleanup ... ok
test heartbeat::tests::test_run_heartbeat_internal_mock_sender ... ok
test heartbeat::tests::test_cli_heartbeat_exit_codes_and_symlinks ... ok
test heartbeat::tests::test_pool_symbols_fallback ... ok
test heartbeat::tests::test_alert_threshold_and_cooldown ... ok
test heartbeat::tests::test_double_signal_evaluation ... ok
test heartbeat::tests::test_daily_ping_and_fail_reset ... ok

test result: ok. 86 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 1.52s
```

---

## 三、真实 Release 二进制离线黑盒实测收据

在私有临时目录下，针对新编译的 release 二进制（SHA256: `16dc92b6bb629d82db6f9f39828cf6a0092f9da1746f2f7173a25cfa9b2d6680`），设置私有 CWD、显式空 Telegram 环境变量，实测四大核心场景并连续两次运行：

```json
{
  "binary": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03/quant-rs/target/release/xnlh-ops",
  "sha256": "16dc92b6bb629d82db6f9f39828cf6a0092f9da1746f2f7173a25cfa9b2d6680",
  "cases": {
    "loop": {
      "run1_code": 1,
      "run1_stdout": "",
      "run1_is_symlink": true,
      "run2_code": 1,
      "run2_stdout": "",
      "run2_is_symlink": true,
      "state_file_content": null
    },
    "dangling": {
      "run1_code": 1,
      "run1_stdout": "",
      "run1_is_symlink": true,
      "run2_code": 1,
      "run2_stdout": "",
      "run2_is_symlink": true,
      "state_file_content": null
    },
    "valid_symlink": {
      "run1_code": 0,
      "run1_stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:00:08",
      "run1_is_symlink": true,
      "run2_code": 0,
      "run2_stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:00:08",
      "run2_is_symlink": true,
      "state_file_content": "{\"fail_count\":0,\"last_alert\":0.0,\"last_ok\":1792407608.0,\"last_daily_ping\":null}"
    },
    "healthy_normal": {
      "run1_code": 0,
      "run1_stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:00:09",
      "run1_is_symlink": false,
      "run2_code": 0,
      "run2_stdout": "[heartbeat] 监控池 (pool_symbols): [\"CRWV\"]\n[WARN] telegram not configured, alert skipped\n[OK] 2026-10-19 11:00:09",
      "run2_is_symlink": false,
      "state_file_content": "{\"fail_count\":0,\"last_alert\":0.0,\"last_ok\":1792407609.0,\"last_daily_ping\":null}"
    }
  }
}
```

### 收据逐项核验结果:
1. **循环链接 (`loop`)**:
   - 第 1 次运行：退出码 1，无 `[OK]`，`is_symlink` 为 true；
   - 第 2 次运行：退出码 1，无 `[OK]`，`is_symlink` 为 true；
   - 原件符号链接身份完好保持，未被替换为普通文件。
2. **悬空链接 (`dangling`)**:
   - 第 1 次运行：退出码 1，无 `[OK]`，`is_symlink` 为 true；
   - 第 2 次运行：退出码 1，无 `[OK]`，`is_symlink` 为 true；
   - 原件符号链接身份完好保持，未被替换为普通文件。
3. **合法符号链接 (`valid_symlink`)**:
   - 连续两次运行退出码均为 0，stdout 输出 `[OK]`；
   - 符号链接身份保持不变（`is_symlink` 为 true）；
   - 符号链接指向的真实目标文件内容被原子更新（`fail_count: 0`, `last_ok` 更新）。
4. **普通健康文件 (`healthy_normal`)**:
   - 连续两次运行退出码均为 0，stdout 输出 `[OK]`，状态文件更新正常。

---

## 四、格式化与静态检查验证

- **`cargo fmt --manifest-path quant-rs/Cargo.toml --all -- --check`**: `100% PASS`（0 diff）；
- **`cargo clippy --manifest-path quant-rs/Cargo.toml -p xnlh-ops --bin xnlh-ops --all-targets -- -D warnings`**: `Finished dev profile, 0 warnings`。

---

## 五、预审返工结论

- codex 预审提出的 R1 (符号链接与异常路径分型)、R2 (测试自身环境隔离)、R3 (原子保存失败路径回归) 全部一次性改透闭环；
- 定向测试扩展为 86 项全绿；真实 release 二进制（SHA256: `16dc92b6...`）黑盒验证确凿通过。

---

## 六、集中复核响应（备份失败诊断与全量门禁推进）

1. **备份失败明确诊断与错误上下文附加**:
   - 在 `quant-rs/bins/xnlh-ops/src/heartbeat.rs` 中，当损坏状态文件为普通文件且备份 `std::fs::copy(state_file, &corrupt_bak)` 失败时，明确输出 `[FAIL] 备份损坏状态文件现场失败 ({} -> {}): ...` 并将该诊断注入错误上下文 `e.context(diag)`；
   - 增加定向单测断言（`test_corrupt_state_handling_and_backup` 子用例 8）：在 Unix `0o555` 只读目录下损坏状态文件触发备份失败，强断言返回 `Err` 且错误链包含 `"备份损坏状态文件现场失败"`。
2. **文档行尾空白清理**:
   - 全面清理报告及看板文档中的行尾空白，执行 `git diff --check origin/main` 确认 100% 干净、零告警。
3. **最新 release 二进制产物**:
   - 路径：`quant-rs/target/release/xnlh-ops`
   - SHA256: `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`
   - 字节大小: 8,240,696 字节
   - 定向单测：86/86 PASS；`cargo fmt` 与 `cargo clippy --all-targets -- -D warnings` 零告警通过。

---

## 七、全量发布门禁验证（13/13 PASS，数字退出码 0）

在固定业务候选 `ec90225801e72fa8be75f5d6867e9d3a001e99b8` 后，在独立 worktree (`/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03`) 运行全量发布门禁 `python quant/scripts/code_check.py --full`：

### 1. 门禁 13 项完整输出明细（13/13 PASS）

```text
===========================================================================
  XNLH Code Check — 全量发布门禁 (13/13 完整验证)
===========================================================================
  [PASS] BLIND            (41.15s) — Total Return:        +14.55% | U-1 guard ON
  [PASS] DATA             ( 3.28s) — 核心 [('SNDK', 4584), ('SPCX', 3537)], universe 175 标的, hyperliquid_1h 212 标的 (最新 4.0 天前), 格式统一无重复
  [PASS] SYNTAX           ( 0.98s) — 144 files
  [PASS] F821             ( 0.10s) — all clean
  [PASS] PARAM_AUDIT      ( 1.85s) — 🎉 审计全部通过: 52/52 项参数 100% 吻合！实盘与回测无断链。
  [PASS] TESTS            (124.75s) — 419 passed, 11 skipped in 123.83s (0:02:03)
  [PASS] PARITY_CONTRACT  ( 2.31s) — 2 passed, 20 deselected in 1.82s
  [PASS] INTEGRATION      (12.12s) — RESULT: 6 PASS / 0 FAIL
  [PASS] RUST_PARITY      ( 3.06s) — RESULT: 0 discrepancies
  [PASS] RUST_CONTRACT    ( 0.83s) — 汇总: 实盘域 ERROR 0 / WARN 16   ｜   回测域记录 99 处（豁免）
  [PASS] OPS_PARITY       (11.86s) — 🎉 [PASS] ALL OPS PARITY CHECKS PASSED (100% Match)
  [PASS] GO               ( 4.83s) — 静态同源 / vet / test / build 全通 (Go 1.22 确定性可复现构建)
  [PASS] DOCS_AUDIT       ( 0.21s) — README/依赖清单/环境模板 100% 同源无过时残留
===========================================================================
  RESULT: 13/13 PASS [总耗时: 207.32s]
===========================================================================
```

### 2. 独立结构化数字退出码收据 (`scratch/code_check_receipt_monitor_01_03_final.json`)

```json
{
  "command": [
    "/home/man_shan_ji/xnlh-venv/bin/python",
    "quant/scripts/code_check.py",
    "--full"
  ],
  "interpreter": "/home/man_shan_ji/xnlh-venv/bin/python",
  "interpreter_sha256": "e50d468e8b0adfb05733f5b87b3cff34829c4a8c1aea50c865aa8bdfe4bb150f",
  "cwd": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03",
  "env_xnlh_data_dir": "/mnt/d/XNLH/scratch/fresh_data",
  "git_commit": "ec90225801e72fa8be75f5d6867e9d3a001e99b8",
  "ops_bin_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03/quant-rs/target/release/xnlh-ops",
  "ops_bin_size_bytes": 8240696,
  "ops_bin_sha256": "d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062",
  "backtest_cli_path": "/mnt/d/XNLH-wt/agy-T-FIX-20261019-MONITOR-01-03/quant-rs/target/release/backtest-cli",
  "backtest_cli_size_bytes": 2793136,
  "backtest_cli_sha256": "9e8bc87ea21fc440332c4318fa9d1d7a1e63b781c4b06c8a128149dba9abe778",
  "proc_returncode": 0,
  "elapsed_seconds_monotonic": 207.44,
  "time_start_utc": "2026-10-19T11:44:38.707054+00:00",
  "time_end_utc": "2026-10-19T11:48:06.147030+00:00",
  "log_path": "/mnt/d/XNLH/scratch/code_check_full_monitor_01_03_final.log",
  "log_sha256": "2ff6b360cd05dea97ffc1bf3876d41b010ab0fac9fc8320ff39962a8e0339c3b"
}
```

### 3. 旧失败记录与测试跳过范围声明

1. **旧失败收据完好保留**:
   - `scratch/code_check_receipt_monitor_01_03_fail.json` (proc_returncode: 1, 记录因新 worktree 初始未挂载 `universe.db` 导致的 DATA 检查退出码 1 及报错现场)；
   - `scratch/code_check_full_monitor_01_03_fail.log` 完整留存未覆盖。
2. **测试跳过 (skipped / deselected) 范围声明**:
   - `TESTS`: 419 passed, 11 skipped（11 项跳过系需外部生产凭据或已标记 skip 的既有用例）；
   - `PARITY_CONTRACT`: 2 passed, 20 deselected（20 项 deselected 系按关键字过滤出针对性契约比对）；
   - 绝未为通过门禁调整既有业务逻辑、陈旧阈值或放宽任何断言。

---

## 八、交付结论

- 业务候选 SHA 固定为 `ec90225801e72fa8be75f5d6867e9d3a001e99b8`；
- 全量发布门禁 13/13 PASS，数字退出码 `0`，完整原始日志与结构化收据落盘；
- 交付 codex 终验；不合入 `main`、不操作生产。
