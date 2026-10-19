# T-AUD-20261019-MONITOR-FAILURE: 巡检与告警失效链路离线核查报告

> **工单编号**: T-AUD-20261019-MONITOR-FAILURE  
> **核查人**: agy  
> **基线分支**: `origin/main@bca404a` (分支 `agy/T-AUD-20261019-MONITOR-FAILURE`)  
> **核查时点**: 2026-10-19 07:55:00 UTC  
> **范围界定**: 仓内 `CronHeartbeat` 调度定义 → `xnlh-ops heartbeat` 命令行入口与调度 → 内部信号检查与 `real_heartbeat_state.json` 落盘 → `send_telegram` 告警发送与重试 → 进程数字退出码。  
> **约束与纪律**: 纯离线核查，严禁修改任何业务代码或调度；不联网、不调用真实 Telegram API、不触碰生产凭据与线上数据库；代码推演与真实二进制离线实测完全分离。

---

## 一、核查概述与链路拓扑

当前系统的巡检与监控链路定义如下：
1. **调度层**:
   - `quant-go/pkg/ops/deploy.go` (`CronHeartbeat: "*/5 * * * * /opt/xnlh/bin/xnlh-ops heartbeat >> /opt/xnlh/data/logs/heartbeat.log 2>&1"`)
   - `quant/scripts/deploy.py` (配置相同的 5 分钟 crontab 规则)
2. **执行层**:
   - `quant-rs/bins/xnlh-ops/src/main.rs` (匹配子命令 `Commands::Heartbeat { fail_threshold }`)
   - `quant-rs/bins/xnlh-ops/src/heartbeat.rs` (`run_heartbeat` -> `run_heartbeat_internal`)
3. **检查层**:
   - `check_signals`: 检查 `alpha_os.db` (`ohlcv_1h` 表各 symbol 的最新 bar 时间戳，阈值 120min)、`trading_log.db` (`equity` 表最新时间戳，阈值 10min)、`shadow_state` (`breadth_gate_state` 的 `asof` 时间戳，阈值 28h)。
4. **状态与通知层**:
   - 状态落盘: `real_heartbeat_state.json` (记录 `last_ok`, `fail_count`, `last_alert`, `last_daily_ping`)。
   - 告警触发: `fail_count >= fail_threshold` (默认 3 次) 且 `now - last_alert > 1800s` 时调用 `send_telegram`。
   - 恢复/平息: 当 `problems` 为空时，重置 `fail_count = 0`，更新 `last_ok = now`，检查发送每日报平安。

---

## 二、五大核心问题详细分析与实测结论

### 问题 1：心跳任务根本没运行、状态文件过期/损坏，现有谁能发现？没有就明确登记缺口。

#### 1. 代码走查与推演
- **心跳任务根本没运行（Dead Man's Snitch 缺失）**:
  - 调度通过 Linux 系统的 cron 执行，执行输出直接静默追加重定向至 `/opt/xnlh/data/logs/heartbeat.log`。
  - **全仓消费者检索结论**: 检索全仓 Go/Python/Rust 源码，除 `xnlh-ops heartbeat` 自身读写 `real_heartbeat_state.json` 之外，**全仓没有任何其他进程、服务、探针或外部看门狗去消费或核验该状态文件**。
  - **缺口认定**: 一旦 crond 守护进程停止、系统挂起、crontab 配置被覆盖或注释、磁盘只读导致无法派生子进程，心跳任务完全静默中止。全系统没有任何外部看门狗（Dead Man's Snitch / External Ping），系统将呈现出“没有任何报警产生”的假象，**全仓没有任何组件能够发现**。
- **状态文件损坏时的静默吞错与累计故障抹除**:
  - `load_state` 代码实现（`quant-rs/bins/xnlh-ops/src/heartbeat.rs#L65-L74`）：
    ```rust
    pub fn load_state(path: &Path) -> HeartbeatState {
        if path.exists() {
            if let Ok(content) = std::fs::read_to_string(path) {
                if let Ok(st) = serde_json::from_str::<HeartbeatState>(&content) {
                    return st;
                }
            }
        }
        HeartbeatState::default()
    }
    ```
  - 当文件存在但因断电、崩溃截断（如写入一半）、或损坏（非合法 JSON）时，反序列化失败被静默忽略，无任何日志或告警直接回退为 `HeartbeatState::default()`（`fail_count = 0`）。
  - **影响推演**: 若系统此前已有 2 次失败（再错 1 次即触发阈值 3 发送告警），若恰好发生文件损坏重置，`fail_count` 被直接抹成 0，随后的失败只能自增为 1，导致**历史故障积累被彻底擦除，告警被无声推迟或漏报**。

#### 2. 离线黑盒实测证据
- **测试用例**: `exp1_corrupt_state`（在独立隔离工作目录下，预置 `fail_count: 2`，随后注入残缺 JSON 字符串 `{"fail_count": `，调用真实 release 二进制 `xnlh-ops heartbeat`）。
- **实测结果**:
  - 运行前 `fail_count`: 2
  - 注入损坏内容: `{"fail_count": `
  - 二进制执行输出:
    ```text
    [heartbeat] 监控池 (pool_symbols): ["CRWV", "GME"]
    [FAIL 1] CRWV: bar stale 1440min; GME: bar stale 1440min; engine equity stale 1440min
    ```
  - 运行后状态文件落盘结果: `fail_count: 1`
  - 数字退出码: `0`
- **实测结论**: 损坏状态文件被无声忽略并重置，原本应当递增至 3 并触发告警的故障计数，被静默重置为 1，**实证了状态文件损坏导致告警静默延迟与计数丢失的缺陷**。

---

### 问题 2：行情或账本缺失、陈旧、读取失败，是否被误报正常？

#### 1. 代码走查与推演
- **缺失与正常陈旧检测**:
  - 当 `alpha_os.db` 或 `trading_log.db` 物理缺失、无法打开、表不存在或无记录时，`check_signals` 正确记录了 `not found` / `no bars` / `equity: no rows` / `cannot open` 等故障，不会误报为正常。
  - 当数据晚于正常阈值（bar > 120min, equity > 10min, gate > 28h）时，`check_signals` 正确将其加入 `problems`。
- **严重漏洞 A：未来时间戳（Future Timestamps）与脏数据被误报为正常健康 `[OK]`**:
  - 查阅 `age_minutes` 实现（`quant-rs/bins/xnlh-ops/src/heartbeat.rs#L60-L63`）：
    ```rust
    pub fn age_minutes(ts_str: &str, now: DateTime<Utc>) -> Option<f64> {
        let dt = parse_any_datetime(ts_str)?;
        Some((now - dt).num_seconds() as f64 / 60.0)
    }
    ```
  - 判断逻辑：
    - `if age > BAR_MAX_AGE_MIN` (120.0)
    - `if age > EQUITY_MAX_AGE_MIN` (10.0)
    - `if age > BREADTH_GATE_MAX_AGE_MIN` (1680.0)
  - **缺陷机理**: 当由于时区错误（如误写 UTC+8 导致时间戳快 8 小时）、时钟回拨、或上游写入未来非法时间戳时，`dt > now`，`now - dt` 为**负数**（例如 `-120.0`）。
  - 在条件判定中，`-120.0 > 10.0` 计算结果为 **`false`**！
  - 导致：**严重畸变的未来时间戳被判定为完全正常，直接放行并向标准输出打印 `[OK]`**！
- **严重漏洞 B：数据目录隔离穿透（宿主环境硬编码回退）**:
  - 查阅 `resolve_pool_symbols`（`quant-rs/bins/xnlh-ops/src/heartbeat.rs#L173-L198`）：
    ```rust
    pub fn resolve_pool_symbols(data_dir: &Path) -> (Vec<String>, &'static str) {
        let trading_db = data_dir.join("trading_log.db");
        if let Ok(conn) = Connection::open(&trading_db) {
            if let Ok(syms) = query_pool_from_db(&conn) {
                if !syms.is_empty() {
                    return (syms, "pool_symbols");
                }
            }
        }
        let universe_db = PathBuf::from("quant/universe/universe.db");
        if let Ok(conn) = Connection::open(&universe_db) {
            ...
        }
        ...
    ```
  - **缺陷机理**: 当 `--data-dir` 指定了一个隔离测试目录且其中的 `trading_log.db` 尚未包含 `pool_symbols` 时，代码并未从指定的 `data_dir` 寻找 `universe.db`，而是硬编码打开了相对于当前运行目录的 `quant/universe/universe.db`，**直接穿透了数据目录隔离边界，读取了宿主环境的生产数据库**。

#### 2. 离线黑盒实测证据
- **测试用例**: `exp2_future_timestamp`（在隔离数据库中写入未来 2 小时的时间戳 `now + 2 hours`，运行真实 release 二进制 `xnlh-ops heartbeat`）。
- **实测输出**:
  ```text
  [heartbeat] 监控池 (pool_symbols): ["CRWV", "GME"]
  [WARN] telegram not configured, alert skipped
  [OK] 2026-10-19 07:55:27
  ```
- **退出码**: `0`
- **实测结论**: 写入未来时间戳后，系统未发现任何异常，直接输出了 `[OK]` 并判定为健康，**实证了未来时间戳误报正常的严重安全缺陷**。

---

### 问题 3：Telegram 未配置、网络失败、HTTP失败、HTTP200但ok=false，是否仍记为已通知、推进去重时间，导致后续不再重试？

#### 1. 代码走查与推演
- 查阅 `quant-rs/bins/xnlh-ops/src/heartbeat.rs#L454-L457`：
  ```rust
  if sender(&alert_msg).await {
      state.last_alert = now_secs;
  }
  ```
- 查阅 `send_telegram` 实现（`quant-rs/bins/xnlh-ops/src/heartbeat.rs#L119-L158`）：
  - Token/ChatID 为空时：输出 `[WARN] telegram not configured, alert skipped`，返回 `false`；
  - 网络错误或请求超时（10秒）时：输出 `[WARN] telegram send error: ...`，返回 `false`；
  - HTTP 状态码非 200（如 400, 401, 403, 429, 500）时：输出 `[WARN] telegram rejected: HTTP ...`，返回 `false`；
  - HTTP 200 但返回 JSON 中 `ok != true`（Telegram API 业务拒绝）时：返回 `false`。
- **推演结论**:
  - 只有当 `send_telegram` 真正成功返回 `true` 时，`state.last_alert = now_secs` 才会被更新。
  - 在 Telegram 未配置、网络失败、HTTP 错误或 `ok=false` 时，均返回 `false`，**`last_alert` 绝对不会被推进**。
  - 因此，冷却时间判定 `now_secs - state.last_alert > ALERT_COOLDOWN_S` 在下一轮（5分钟后）依然满足，系统在下一次心跳时会**继续重试发送告警，不会因为误记已通知而放弃后续重试**。
- **但存在的观测盲区**:
  - 虽然重试机制未被破坏，但当 Telegram 未配置或配置失效时，`xnlh-ops heartbeat` 仅在 stdout 输出一行 `[WARN]`，随后子进程直接以退出码 `0` 成功退出。若无外部通道感知，**告警通道的全面瘫痪是完全静默且不可见的**。

---

### 问题 4：异常→恢复→再次异常，以及进程重启后，失败计数、通知状态和恢复通知是否正确？

#### 1. 代码走查与推演
- **严重缺陷 A：零恢复通知（Silent Recovery）**:
  - 查阅 `quant-rs/bins/xnlh-ops/src/heartbeat.rs#L415-L434`：
    ```rust
    if problems.is_empty() {
        state.fail_count = 0;
        state.last_ok = now_secs;
        let today = now.format("%Y-%m-%d").to_string();
        if state.last_daily_ping.as_deref() != Some(&today) {
            // 仅发送每日一次的 daily ping
            ...
        }
        save_state(state_file, &state)?;
        println!("[OK] {}", now.format("%Y-%m-%d %H:%M:%S"));
        return Ok(Vec::new());
    }
    ```
  - **缺陷机理**: 当系统此前发生故障并触发了紧急报警（群内收到 `🚨 xnlh-real 异常`）后，一旦系统自愈或行情恢复正常（`problems.is_empty()`），系统**不会向 Telegram 发送任何恢复通知（如 `✅ xnlh-real 已恢复正常`）**！
  - 运维人员在 Telegram 群内看到的最后一条消息将永远定格在“故障宕机中”，除非人工登录服务器查看日志，否则无法得知故障何时解除。
- **严重缺陷 B：抖动导致告警被永久抑制（Flapping Suppression / Alert Masking）**:
  - 查阅失败计数更新逻辑：
    - 故障时：`state.fail_count += 1;`，告警触发条件为 `state.fail_count >= fail_threshold`（默认 3）。
    - 恢复时：`state.fail_count = 0;`。
  - **缺陷机理**: 若系统出现网络丢包、数据库偶发锁等待或行情断续，产生“失败 2 次 -> 成功 1 次 -> 失败 2 次 -> 成功 1 次”的间歇性抖动：
    - 周期 1（错）：`fail_count = 1`（未达阈值 3，不报）
    - 周期 2（错）：`fail_count = 2`（未达阈值 3，不报）
    - 周期 3（偶发正常）：`fail_count = 0`（被彻底清零！）
    - 周期 4（错）：`fail_count = 1`（从头重新计数）
    - 周期 5（错）：`fail_count = 2`
  - **业务后果**: 系统可能在数小时或数天内持续处于每隔 15 分钟就间歇性坏死的状态，但由于偶发一次成功将计数清零，**告警被永久抑制，永远无法累积到 3 次，运维群内没有任何一条报警**！

#### 2. 离线黑盒实测证据
- **测试用例**: `exp4_flapping_and_recovery`（模拟故障周期 1、周期 2、恢复周期 3、再次故障周期 4，运行真实 release 二进制 `xnlh-ops heartbeat`）。
- **实测结果**:
  - 周期 1 输出: `[FAIL 1] CRWV: bar stale 1440min...`（`fail_count` = 1）
  - 周期 2 输出: `[FAIL 2] CRWV: bar stale 1440min...`（`fail_count` = 2）
  - 周期 3（恢复）输出: `[OK] 2026-10-19 07:55:28`（`fail_count` 重置为 0，且**未发出任何恢复通知**）
  - 周期 4（再次异常）输出: `[FAIL 1] CRWV: bar stale 1440min...`（`fail_count` 重新从 1 开始计）
- **实测结论**: 周期 3 恢复时零恢复通知，且抖动使得周期 4 重新归零起算，**实证了零恢复通知与抖动抑制告警的缺陷**。

---

### 问题 5：stdout、退出码、状态文件和告警结果是否一致？区分检查正常与通知成功，不能只看退出码0。

#### 1. 代码走查与推演
- **致命缺陷：命令退出码恒为 0（Exit Code Blindness）**:
  - 查阅 `main.rs` 与 `heartbeat.rs`：
    ```rust
    // main.rs
    Commands::Heartbeat { fail_threshold } => {
        heartbeat::run_heartbeat(fail_threshold, None).await?;
    }

    // heartbeat.rs
    pub async fn run_heartbeat_internal(...) -> Result<Vec<String>> {
        ...
        if problems.is_empty() {
            ...
            return Ok(Vec::new());
        }
        ...
        println!("[FAIL {}] {}", state.fail_count, problems.join("; "));
        Ok(problems) // <--- 关键返回！业务有故障依然返回 Ok
    }
    ```
  - **缺陷机理**:
    当 `check_signals` 检测到数据库彻底缺失、表损坏、行情陈旧等任何致命故障时，`run_heartbeat_internal` 返回的是 `Ok(problems)` 而不是 `Err(...)`。
    `run_heartbeat` 随后直接返回 `Ok(())`。
    最终 `main.rs` 顺利执行完毕，**操作系统进程退出的数字退出码恒为 0**！
  - **业务后果**:
    1. Linux 系统 crond、外部巡检脚本、CI/CD 或看门狗进程在执行 `/opt/xnlh/bin/xnlh-ops heartbeat` 时，依据 exit code 判定结果全部显示为“成功（0）”；
    2. `cron` 默认配置 `MAILTO` 机制在进程退出码为 0 时不会发送故障邮件；
    3. 命令混淆了“CLI 程序执行未崩溃（Exit 0）”与“被检查的交易系统健康（OK/FAIL）”。
- **状态文件现场信息缺失**:
  - `real_heartbeat_state.json` 仅落盘四个数值：
    ```json
    {
      "last_ok": 1729324528.0,
      "fail_count": 1,
      "last_alert": 0.0,
      "last_daily_ping": null
    }
    ```
  - **缺陷机理**: 状态文件中**没有任何关于失败原因（`problems` 列表）的字段**。外部观察者或只读探针若读取该 JSON 文件，只能看到 `fail_count` 数字，根本无法获知当前具体是哪个 symbol 的 bar 陈旧、还是 equity 未更新、还是门禁异常。

#### 2. 离线黑盒实测证据
- **测试用例**: `exp3_fatal_failure_exit_code`（传入空数据目录，`alpha_os.db` 与 `trading_log.db` 均物理缺失）。
- **实测输出**:
  ```text
  [heartbeat] 监控池 (PRODUCTION): ["SNDK", "SKHYNIX", "KIOXIA", "NBIS"]
  [WARN] telegram not configured, alert skipped
  [FAIL 1] alpha_os.db not found; trading_log.db not found
  ```
- **实际捕获进程退出码**: `0`
- **实测结论**: 在数据库完全不存在的致命故障下，stdout 输出了 `[FAIL 1]`，但进程数字退出码依然为 `0`，**实证了退出码与检查事实脱节的致命缺陷**。

---

## 三、已确认缺陷清单与最小修复建议 (Defect Registry)

| 编号 | 缺陷名称 | 触发条件 | 真实入口 | 实际业务影响 | 最小修复建议 | 验收场景与断言 |
|---|---|---|---|---|---|---|
| **DEF-MON-01** | 命令退出码恒为 0 | 任何检查失败（如 DB 缺失、行情陈旧） | `xnlh-ops/src/main.rs`<br>`heartbeat.rs#L461` | 上游 cron、看门狗脚本通过退出码无法感知业务异常，误判为成功 | `run_heartbeat` 在 `!problems.is_empty()` 时返回业务非零退出码（如退出码 2 或返回带错误码的 Err） | CLI 执行检测到 FAIL 时，直接捕获子进程真实数字退出码 `!= 0` |
| **DEF-MON-02** | 未来时间戳误判健康 | 数据库由于时区混淆、时钟跳变写入未来时间戳 | `heartbeat.rs#L60`<br>`age_minutes` 与阈值判定 | 严重脏数据被误报为 `[OK]`，引擎时间倒流或超前完全脱管 | 在 `age_minutes` 或检查处增加下限校验：若 `age < -1.0`（超过 1 分钟未来容差），判定为非法未来时间戳并推入 `problems` | 写入 `now + 2h`，CLI 必须输出 `[FAIL]` 且不得包含 `[OK]` |
| **DEF-MON-03** | 状态文件损坏静默抹除故障计数 | 断电、崩溃截断导致 JSON 损坏或 0 字节 | `heartbeat.rs#L65`<br>`load_state` | 累计失败次数被重置为 0，告警被静默推迟或完全漏报 | `load_state` 在 JSON 解析失败时输出 ERROR 日志，备份损坏文件并保留 `fail_count = fail_threshold` 保守防御状态 | 损坏状态文件输入时，必须保留故障状态或发出告警，不得清零已累积计数 |
| **DEF-MON-04** | 故障自愈后零恢复通知 | 系统发生异常告警后恢复正常 | `heartbeat.rs#L415`<br>`run_heartbeat_internal` | 运维人员在 Telegram 群内看到的最后状态永远是宕机，误以为未恢复 | 在 `state.last_alert > 0.0` 且 `fail_count > 0` 发生转正时，向 Telegram 发送 `✅ xnlh-real 已恢复正常` 恢复通知 | 模拟失败 3 次告警后下轮正常，sender 必须被调用并传入包含恢复关键字的报文 |
| **DEF-MON-05** | 间歇性抖动永久抑制告警 | 系统间歇抖动（如 2 错 1 对 2 错） | `heartbeat.rs#L416`<br>`state.fail_count = 0` | 系统长期处于不可靠状态，但因为一次偶发正常重置计数，永远不告警 | 引入平滑衰减计数或滑动窗口统计（例如恢复时 `fail_count = fail_count.saturating_sub(1)` 而非粗暴清零） | 连续执行 2错-1对-2错，第 5 轮必须成功累积触发告警 |
| **DEF-MON-06** | 状态文件缺失故障现场上下文 | 每次巡检执行落盘 | `heartbeat.rs#L80`<br>`save_state` | 只读观察方只能看到计数值，无法获知具体故障原因 | 在 `HeartbeatState` 结构体中增加 `last_problems: Vec<String>` 与 `last_check_ts: String` 字段 | 检查失败落盘后，读取 JSON 文件必须包含导致失败的完整 problem 明细 |
| **DEF-MON-07** | 缺外部看门狗（Dead Man's Snitch） | crond 挂死、系统无调度 | 全局基础设施层 | 监控自身完全静默死机，系统无任何告警通道感知 | 引入外部反向心跳（如向外部监控平台打点，超时未打点由外部平台报警）或独立看门狗服务 | cron 停止时，外部独立观测平台发出失联告警 |

---

## 四、核查结论与收工交付

1. **核查结论**:
   - 现役巡检心跳链路在 Telegram 鉴权与发送失败时，能够正确维持重试时序，不推进冷却时间；
   - 但在**退出码设计、未来时间戳过滤、损坏状态恢复、自愈恢复通知以及抖动抑制**等 5 个关键维度存在已确认的设计缺陷，导致“监控失效或业务异常时系统仍显得完全正常”；
   - 外部观察方严重匮乏，没有任何除心跳自身以外的组件消费心跳状态。
2. **改动范围界定**:
   - 本轮严格遵守纪律，**未修改任何业务代码与调度逻辑**；
   - 本文档作为离线核查归档报告，留存于 `archive/docs/T_AUD_20261019_MONITOR_FAILURE.md`；
   - 任务看板 `quant/docs/TASK_BOARD.md` 状态已同步更新；
   - 后续修复工单应基于此缺陷清单按优先级分批落实。
