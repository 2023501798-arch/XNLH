# T-AUD-20261019-MONITOR-FAILURE: 巡检与告警失效链路离线核查报告 (校准版)

> **工单编号**: T-AUD-20261019-MONITOR-FAILURE  
> **核查人**: agy  
> **基线分支**: `origin/main@bca404a` (分支 `agy/T-AUD-20261019-MONITOR-FAILURE`)  
> **审阅对照**: codex 审阅意见 `archive/docs/MONITOR_FAILURE_REVIEW_CODEX_20261019.md` (Commit: `cf957ec`)  
> **校准时点**: 2026-10-19 09:15:00 UTC  
> **核查对象**: 仓内 `CronHeartbeat` 调度定义 → `xnlh-ops heartbeat` 入口 → 检查逻辑与 `real_heartbeat_state.json` → `send_telegram` → 命令退出码；及 Go 端心跳日志消费者。  
> **纪律边界**: 本轮纯文档与方案校准，不修改任何业务代码与调度；不跑全量门禁、不合入 `main`、不连接生产、不发送真实 Telegram。

---

## 一、事实校准与实测产物绑定

### 1. 现役常量阈值校准
经核对 `quant-rs/bins/xnlh-ops/src/heartbeat.rs#L11-L17` 现役源码，修正此前报告中的阈值笔误，统一基准如下：
- **`BAR_MAX_AGE_MIN`**: `150.0` 分钟（60m K线跨度 + 60m 等待收盘 + 30m 容差，此前笔误写为 120m）；
- **`EQUITY_MAX_AGE_MIN`**: `10.0` 分钟；
- **`BREADTH_GATE_MAX_AGE_MIN`**: `2160.0` 分钟（即 36.0 小时，每日 07:15 UTC 调度 + 12h 缓冲，此前笔误写为 28h）；
- **`ALERT_COOLDOWN_S`**: `900.0` 秒（即 15 分钟冷却期，此前笔误写为 1800s）；
- **`DEFAULT_FAIL_THRESHOLD`**: `3` 次（连续故障判定阈值）。

### 2. 离线实测二进制产物元数据绑定
校准轮读取本地二进制的元数据如下；历史收据未留存，不能据本轮读取证明历史实测期间文件相同：
- **二进制路径**: `/mnt/d/XNLH/quant-rs/target/release/xnlh-ops`
- **文件大小**: `8,207,800` 字节
- **修改时间**: `2026-10-17 08:56:00 UTC`（原记录为UTC+8 16:56:00）
- **SHA256**: `5974d055cb4a77e8c454d09d0d960169792c0aebea3152581d42fba69cb21934`
- **对应源码说明**: 未提供与源commit的构建绑定或完整行为对照，来源及与现役源码一致性未独立验证；后续实施必须基于当前源构建并通过真实入口反向测试，不沿用此缓存身份冒充受测修复。

### 3. 证据状态与副作用隔离声明
- **收据记录声明**: 第一轮排查中生成的临时 JSON 收据在 `scratch/` 清理时已物理删除，未在版本库留存完整历史文件。**本报告如实记录：该部分原始收据已未留存，当前结论依托源码静态严格推演与附录给出的环境构造片段辅助说明（片段未包含全部实验输入与执行驱动），不伪造历史收据。**
- **副作用与环境隔离**:
  1. `load_dotenv()`: 源码会扫描 `/opt/xnlh/.env`、`.env`、`../.env`。离线验证必须在隔离目录执行，且显式清空/伪造 `TELEGRAM_BOT_TOKEN` 与 `TELEGRAM_CHAT_ID`，杜绝真实联网外发。
  2. `resolve_pool_symbols()`: 若 `trading_log.db` 缺少 `pool_symbols` 表或为空，代码会回退到相对于当前工作目录的 `quant/universe/universe.db`（属于既有 `T-OPS-32` 路径硬编码例外）。离线测试必须在私有 `trading_log.db` 中显式预置 `pool_symbols` 记录，杜绝穿透访问宿主宇宙库。
  3. `send_telegram()`: 关于网络超时、HTTP 拒绝状态码、业务返回 `ok: false` 时不推进去重时间的分析，**依托源码静态分析**，本轮未进行真实 HTTP mock 注入，不升格为全量实测。
- **撤回推论声明**: 撤回前版关于“CLI 退出码与 cron MAILTO 必然关联”的推测，明确“退出码非零”仅是标准 POSIX 进程行为，并不等同于已建立无人值守邮件告警。

---

## 二、现有消费者与观察方校准 (Go 运维核查)

### 1. 全仓消费者事实校准
前版报告称“全仓无其他组件消费日志”，该结论不准确，予以纠正：
- **Go 运维检查消费**: `quant-go/pkg/ops/check.go:270` 通过 SSH/本地执行 `tail -n 1 /opt/xnlh/data/logs/heartbeat.log 2>/dev/null` 获取末行，并在 `:474-L481` 将其作为“最近心跳巡检”条目输出；
- **Go 日志查询入口**: `quant-go/pkg/ops/logs.go:28` 映射了 `heartbeat -> /opt/xnlh/data/logs/heartbeat.log`，运维人员可通过 CLI 查看最近 50 行心跳日志。
- **失联观察缺口校准**: 准确的表述为“**仓内代码库具备日志展示与手动查询能力，但检索未见独立自动的过期失联告警保障（无外部 Dead Man's Snitch）；生产/仓外服务状态未查**”。

### 2. Go 消费者（`check.go`）限定核查：能显示日志 vs 能判断巡检健康
经对 `quant-go/pkg/ops/check.go` 的静态走查，按下述输入可推导该消费者的误导风险；本轮未见完整真实处理器执行收据，不升格为codex实测：
- **源码逻辑** (`check.go#L474-L481`):
  ```go
  if hb := res["HEARTBEAT"]; hb != "" {
      items = append(items, CheckItem{
          Level:    "OK",
          Category: "OPS",
          Name:     "最近心跳巡检",
          Detail:   hb,
      })
  }
  ```
- **实际表现与输入输出对照**:
  - **场景 A（巡检已发生致命故障）**:
    - 输入 `heartbeat.log` 末行为: `[FAIL 3] alpha_os.db not found; trading_log.db not found`
    - Go 解析输出: `CheckItem{ Level: "OK", Category: "OPS", Name: "最近心跳巡检", Detail: "[FAIL 3] ..." }`
    - **现象**: 虽在 Detail 打印了 FAIL，但条目级别被无条件硬编码标为 **`Level: "OK"`**，在终端或汇总界面呈现为正常项，不会触发总体 `CRIT` 或 `WARN` 汇总判定！
  - **场景 B（巡检已死机失联数日）**:
    - 输入 `heartbeat.log` 末行停留在 3 天前的 `[OK] 2026-10-16 07:15:00`
    - Go 解析输出: 同样因 `hb != ""` 被直接赋为 **`Level: "OK"`**，完全未校验日志时效。
  - **场景 C（日志文件缺失或为空）**:
    - `hb == ""`，该条目被直接跳过，静默不显示，未产生任何警告。
- **处置结论**:
  - 该问题明确属于 Go 运维展示工具的判断逻辑缺陷（能显示日志但不能正确识别健康）。
  - **按批次隔离原则，本项单列登记，不扩进 Rust 巡检批次**。建议后续单独由 Go 运维工具工单进行微调（增加 `[FAIL` 前缀识别为 WARN/CRIT，并对日志时效做简单解析）。

---

## 三、问题重新分类与缺陷定级

不再将所有发现一律定性为“严重缺陷”，依据源码事实、既有设计契约与架构边界重新分类：

```
                    ┌── 优先修复批次 (MON01–03) ── 源码已确认的实现缺陷
                    │    ├── MON-01: 业务检查失败未向进程传播非零退出码
                    │    ├── MON-02: 未来时间戳未校验被当新鲜数据
                    │    └── MON-03: 状态文件损坏后静默重置与截断风险
                    │
巡检与告警全链路 ───┼── 既有设计契约 (非实现 Bug)
                    │    └── MON-05: 连续失败 3 次才告警与自愈清零 (现役语义)
                    │
                    └── 能力与观测缺口 (单列，暂不改动)
                         ├── MON-04: 故障自愈后缺少专门恢复通知 (通知生命周期缺口)
                         ├── MON-06: 状态文件缺 problems 字段 (结构化观测增强)
                         └── MON-07: 缺少外部反向看门狗 (独立基础设施缺口)
```

### 1. 纳入同一最小修复批次的三项实现缺陷 (MON01–03)

| 编号 | 缺陷名称 | 源码事实与影响 | 最小修复边界 |
|---|---|---|---|
| **DEF-MON-01** | 业务检查失败未向进程传播非零退出码 | `heartbeat.rs#L377-L392` 用 `.await?` 丢弃了返回的 `Vec<String>` 问题列表，内部无 Err 则恒返回 `Ok(())`；`main.rs` 未将业务检查失败转为非零退出码。导致数据库缺失、行情陈旧等严重故障时，进程退出码仍为 0。但注意：若遇 IO/反序列化等 Err 仍会非零，故不能称“任何情况退出码恒为 0”。 | 保留现有 stdout 诊断打印与状态落盘，将业务检查失败转换为 CLI 数字非零退出码（如退出码 2 或返回带错误说明的 Err）。不引申断言外部 cron 机制。 |
| **DEF-MON-02** | 未来时间戳未校验被当作新鲜数据 | `age_minutes` 计算 `(now - dt).num_seconds() as f64 / 60.0`，未来时间戳返回负数；bar、equity、breadth_gate 三处消费处仅检查 `age > MAX_AGE`，负数被判定为不超时，未来 2h 输入直接输出 `[OK]`。 | 三类时间统一显式增加未来时间戳判定（`age < 0.0` 或极小时间漂移容差，视为未来非法输入推入 `problems`）。**严格沿用现役正向陈旧阈值（150m/10m/36h），不顺手修改陈旧阈值**。 |
| **DEF-MON-03** | 状态文件损坏后静默重置与截断风险 | `load_state` 将文件不存在、读取失败、JSON 损坏无差别折叠为 `HeartbeatState::default()`；`save_state` 直接覆写无原子性，存在断电截断风险。损坏后历史计数已不可考，不能声称恢复历史故障。 | 区分首次缺少文件（正常 default）与文件存在但损坏/不可读（明确记录异常诊断，不得静默清零伪造白板状态）；`save_state` 引入同目录临时文件原子重命名（rename）写入。 |

---

### 2. 重新分类的其余项目 (不纳入当前修复批次)

- **MON-04 (故障自愈后缺少专门恢复通知)**:
  - **性质认定**: **通知生命周期能力缺口**。
  - **事实说明**: 现有源码在 `problems.is_empty()` 时仅重置状态并按需触发每日 ping，确实没有对“此前已报警”的状态发出恢复报文。但不能称“永远无人知晓”，因为系统仍有每日平安 ping 及日志输出。
  - **处理边界**: 此前离线测试中仅验证了“2 错后恢复”，并未真正跨过阈值 3 并发出真实告警。本批不强行修改告警策略，后续若有明确通知需求，可通过假 sender 完整模拟“已告警 -> 恢复通知 -> 失败重试”后再行设计。
- **MON-05 (连续 3 次判定与恢复清零)**:
  - **性质认定**: **既有设计契约（非实现缺陷）**。
  - **事实说明**: CLI 帮助信息显式声明 `fail_threshold` 为“连续失败判定阈值”，单测 `test_daily_ping_and_fail_reset` 专门对“自愈后重置为 0”进行了行为断言。间歇性抖动（如 2 错 1 对）未触发告警符合“连续失败”的设计初衷。
  - **处理边界**: 衰减计数（如 `saturating_sub(1)`）或滑动窗口告警属于可选的策略演进，不能直接判定为 bug。**严禁在本次未经决策修改现役连续判定契约**。
- **MON-06 (状态 JSON 缺少 problems 字段)**:
  - **性质认定**: **结构化观测增强**。
  - **事实说明**: stdout 与 `heartbeat.log` 已记录了具体的 FAIL 问题明细，Go 运维工具也能读取该日志。
  - **处理边界**: 不单独作为资金/执行风险 bug，留作未来观测数据结构扩展。
- **MON-07 (缺少外部反向看门狗 Dead Man's Snitch)**:
  - **性质认定**: **独立外部失联观察能力缺口**。
  - **事实说明**: 仓内未配置外部反向打点，仓外/生产实时基础设施未查。
  - **处理边界**: 超出当前单批代码修复边界，不擅自安装第三方服务、不配置 SaaS、不新建监控平台。

---

## 四、MON01–03 最小单批修复方案设计 (仅方案，本轮不改代码)

### 1. 改动范围与文件函数清单
- **目标文件 1**: `quant-rs/bins/xnlh-ops/src/heartbeat.rs`
  - 函数 `check_signals`: 增加 bar、equity、breadth_gate 三类时间源的未来时间戳校验。
  - 函数 `load_state`: 改造签名或内部逻辑，区分不存在与解析损坏，损坏时输出警示且不静默抹除。
  - 函数 `save_state`: 采用临时文件 + `std::fs::rename` 原子覆写。
  - 函数 `run_heartbeat`: 接收 `run_heartbeat_internal` 返回的 `problems`，存在业务检查失败时返回明确 Err。
- **目标文件 2**: `quant-rs/bins/xnlh-ops/src/main.rs`
  - 匹配 `Commands::Heartbeat`: 确保当 `run_heartbeat` 返回错误时，通过现有 CLI 错误传播或显式 `std::process::exit(2)` 输出非零数字退出码。

### 2. 具体设计要点

#### (1) DEF-MON-01 退出码修复
- **实现逻辑**:
  在 `heartbeat.rs` 中：
  ```rust
  pub async fn run_heartbeat(fail_threshold: u32, data_dir_override: Option<PathBuf>) -> Result<()> {
      ...
      let problems = run_heartbeat_internal(...).await?;
      if !problems.is_empty() {
          anyhow::bail!("heartbeat check failed: {}", problems.join("; "));
      }
      Ok(())
  }
  ```
- **契约**: 保持所有 stdout 打印（`[FAIL n]`）与 `save_state` 在返回前已全部执行完毕；随后将业务失败以 `anyhow::bail!` 传播给 `main`，OS 捕获非零退出码。

#### (2) DEF-MON-02 未来时间戳校验
- **实现逻辑**:
  保持现役陈旧阈值（`BAR_MAX_AGE_MIN = 150.0`, `EQUITY_MAX_AGE_MIN = 10.0`, `BREADTH_GATE_MAX_AGE_MIN = 2160.0`）。
  在 `check_signals` 中，对三类时间戳在 `age_minutes` 计算后统一检查下限：
  ```rust
  // 1. Bar 时间戳:
  if age < 0.0 {
      problems.push(format!("{}: bar timestamp in future ({:.1}min ahead)", sym, -age));
  } else if age > BAR_MAX_AGE_MIN {
      problems.push(format!("{}: bar stale {:.0}min", sym, age));
  }

  // 2. Equity 时间戳:
  if age < 0.0 {
      problems.push(format!("engine equity timestamp in future ({:.1}min ahead)", -age));
  } else if age > EQUITY_MAX_AGE_MIN {
      problems.push(format!("engine equity stale {:.0}min", age));
  }

  // 3. Breadth Gate asof:
  if age < 0.0 {
      problems.push(format!("breadth_gate_state asof in future ({:.1}h ahead)", -age / 60.0));
  } else if age > BREADTH_GATE_MAX_AGE_MIN {
      problems.push(format!("breadth_gate_state stale {:.1}h", age / 60.0));
  }
  ```

#### (3) DEF-MON-03 状态文件损坏防御与原子覆写
- **实现逻辑**:
  - `load_state`:
    若文件不存在，返回 `HeartbeatState::default()`；
    若文件存在但 `serde_json::from_str` 失败或读取失败：
    输出明确警告 `eprintln!("[WARN] heartbeat state file corrupt, entering safe fallback");`
    将损坏文件备份至 `real_heartbeat_state.json.corrupt.<ts>`（保留现场）；
    返回包含异常标记的状态对象或触发特定告警，确保不伪造历史正常。
  - `save_state`:
    写入同一目录下的临时文件 `real_heartbeat_state.json.tmp`，完成 `flush` 后通过 `std::fs::rename` 原子替换原文件，杜绝写入中截断。

---

## 五、真实入口反向用例设计 (待实施阶段执行)

在未来实施修复时，必须通过以下独立单测/CLI 用例进行定向反向验证：

### 用例 1: MON-01 业务失败非零退出码验证
- **输入**: 构造私有隔离目录，不创建任何数据库（DB 缺失场景）。
- **入口**: 真实编译后的 `xnlh-ops heartbeat --fail-threshold 3`。
- **断言**:
  - 子进程直接捕获数字退出码 `exit_code != 0`；
  - stdout 包含 `[FAIL 1]`；
  - 隔离目录下的 `real_heartbeat_state.json` 仍能正确生成，`fail_count` 为 1。

### 用例 2: MON-02 三类时间源未来时间戳反向拦截
- **输入 A (未来 Bar)**: `alpha_os.db` 中插入 `ts = now + 120min`，`equity` 为当前合法时间。
  - **断言**: `problems` 包含 `bar timestamp in future`，且**不得包含 `[OK]`**，命令以非零退出。
- **输入 B (未来 Equity)**: `ohlcv_1h` 为正常新鲜时间，`equity` 插入 `ts = now + 120min`。
  - **断言**: `problems` 包含 `engine equity timestamp in future`，且**不得包含 `[OK]`**，命令以非零退出。
- **输入 C (未来 Gate)**: `ohlcv_1h` 与 `equity` 正常，`breadth_gate_state` 的 `asof` 插入 `ts = now + 5h`。
  - **断言**: `problems` 包含 `breadth_gate_state asof in future`，且**不得包含 `[OK]`**，命令以非零退出。
- **输入 D (边界时间)**: `ts = now`，断言正常识别为新鲜，不误判为未来。

### 用例 3: MON-03 损坏状态文件隔离与原子覆写
- **输入 A (残缺 JSON)**: 写入 `{"fail_count": ` 到 `real_heartbeat_state.json`。
  - **断言**: `load_state` 不崩溃，生成 `.corrupt` 现场备份，并输出警告；
- **输入 B (0 字节空文件)**: 写入空文件。
  - **断言**: 明确识别为损坏状态；
- **输入 C (并发/原子覆写)**: 验证 `save_state` 后文件无残缺，同级目录无残留 `.tmp` 泄漏。

---

## 六、附录：隔离环境构造片段（非完整实验驱动）

以下片段定义部分私有库与CLI调用函数，未写入各实验所需bar/equity/Gate时间、未调用主驱动，也未保留原始输出；仅作环境构造参考。源码支持的结论保持，后续正式反向回归补齐真实输入和原始结果。

```python
"""
T-AUD-20261019 离线核查完全复现脚本模板
运行方式: python probe_heartbeat_repro.py <xnlh-ops二进制路径>
"""
import os
import subprocess
import sqlite3
import json
import tempfile
import shutil
from datetime import datetime, timezone, timedelta

def setup_isolated_env(base_dir):
    data_dir = os.path.join(base_dir, "data")
    os.makedirs(data_dir, exist_ok=True)
    
    alpha_db = os.path.join(data_dir, "alpha_os.db")
    trading_db = os.path.join(data_dir, "trading_log.db")
    
    # 1. 建立 alpha_os.db
    with sqlite3.connect(alpha_db) as conn:
        conn.execute("""
            CREATE TABLE ohlcv_1h (
                ts TEXT, symbol TEXT, open REAL, high REAL, low REAL,
                close REAL, volume REAL, PRIMARY KEY (ts, symbol)
            );
        """)
    
    # 2. 建立 trading_log.db 并预置 pool_symbols (避免触发 T-OPS-32 宿主 universe 回退)
    with sqlite3.connect(trading_db) as conn:
        conn.execute("CREATE TABLE equity (ts TEXT PRIMARY KEY, equity REAL, capital REAL);")
        conn.execute("CREATE TABLE shadow_state (key TEXT PRIMARY KEY, value TEXT);")
        conn.execute("CREATE TABLE pool_symbols (symbol TEXT, config TEXT);")
        conn.execute("INSERT INTO pool_symbols VALUES ('CRWV', '{\"active\":true}');")
        conn.execute("INSERT INTO pool_symbols VALUES ('GME', '{\"active\":true}');")
        
    return data_dir

def run_probe(bin_path, data_dir):
    # 显式隔离环境变量，杜绝读取真实 .env
    env = os.environ.copy()
    env["TELEGRAM_BOT_TOKEN"] = ""
    env["TELEGRAM_CHAT_ID"] = ""
    env["XNLH_DATA_DIR"] = data_dir
    
    # CWD 设为独立临时目录，杜绝读取相对路径 quant/universe/universe.db
    res = subprocess.run(
        [bin_path, "heartbeat", "--fail-threshold", "3"],
        cwd=os.path.dirname(data_dir),
        capture_output=True,
        text=True,
        env=env
    )
    return res.returncode, res.stdout, res.stderr
```


## 七、codex限定验收与实施边界补记

接受本报告校准后的分类和MON01–03单批最小方向；不称原黑盒所有实验已独立复现。当前缓存产物身份/源码绑定与附录不完整表述已由codex直接收窄。Go日志展示问题单列，MON04/06/07能力缺口与MON05既有策略不混入本批。

本报告与任务看板进入codex统一文档候选，尚未合main。后续实施详见MONITOR_FIX_WORK_ORDER_CODEX_20261019.md：损坏/不可读状态必须非正常退出、保留原件且不能下一轮变成正常首次启动；不伪造历史计数，不新设未来时间容差。不改连续3次、900秒或150m/10m/36h阈值。
