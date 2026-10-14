# L3 同机构建与有限离线行为对照报告 (T-VERIFY-20261014-L3)

- **性质定位**: 同机、独立源码/target 的 dev profile 干净重建，以及有限离线行为对照；**独立干净环境验证尚未完成**。
- **任务标识**: `T-VERIFY-20261014-L3`
- **执行 Agent**: `agy`
- **独立主审 Agent**: `codex`
- **源码基线**: `origin/main` @ `14440e601b2df16dce5faf9fd6eb944a16446fd4`
- **返工分支**: `agy/T-VERIFY-20261014-L3-rework`
- **主审依据**: `codex/T-VERIFY-20261014-L3-review@6111211`
- **执行日期**: 2026-10-14 (UTC)

---

## 一、环境现状、隔离手段与独立环境缺口

### 1. 系统与工具链基准
- **操作系统 / 内核**: `Linux xxnndwn 6.6.87.2-microsoft-standard-WSL2 #1 SMP PREEMPT_DYNAMIC Thu Jun  5 18:30:46 UTC 2025 x86_64`
- **精确编译器版本**:
  - `rustc 1.99.0 (b940084d7 2026-09-28)`
  - `host: x86_64-unknown-linux-gnu`
  - `LLVM version: 23.1.1`
- **包管理器**: `cargo 1.99.0 (5f94df478 2026-08-27)`
- **锁文件 SHA256**: `quant-rs/Cargo.lock`: `dcc03ca551d809a601d329830f957d782cfe34e1d3bf920566aa29cb219122ef`

### 2. 隔离环境能力排查事实
在当前 WSL Ubuntu-24.04 实例中排查结果如下：
- `docker`, `podman`, `nerdctl`, `containerd`, `runc`, `lxc-create`, `systemd-nspawn`: 均为 `NOT_INSTALLED`；
- 系统仅存在 `/usr/sbin/chroot`（需 root 权限）与 `/usr/bin/unshare`。
- **环境缺口声明**: 按照项目纪律，Agent 不擅自安装新的系统组件。当前由于缺少容器引擎，Build A 与 Build B 运行在同一个 WSL 实例中，共享底层 Linux 内核、系统动态库及宿主工具链。虽然通过 `git archive` 和 `env -i` 实现了无 `.env`、独立目录与清空继承变量，但**不能等同于物理或容器级独立干净隔离环境**。原 L3 的独立干净环境标准保留，缺口继续登记。

### 3. 本次采用的同机隔离与受控手段
1. **源码受控快照**: 通过 `git archive --format=tar 14440e6 | tar -x -C <dir>` 分别导出至 `/tmp/xnlh_l3_verify_$$/build_a` 与 `build_b`。检查确认导出树中 `.env*` 文件数量为 `0`；
2. **独立目录与缓存隔离**: A 与 B 拥有完全独立的源码目录与 `target/` 目录，B 独立冷编译，不复用 A 的编译缓存；
3. **环境变量剥离**: 构建与运行统一通过 `env -i` 清理系统继承的交易凭据与私钥，仅显式注入工具链 PATH 与 HOME。

---

### 4. 命令复现路径定义（codex 补充模板，未重跑构建）

原临时构建目录已删除，以下在 WSL 建立私有目录，给后续命令定义可执行路径；它不是对历史脚本逐字节取证。A/B仍共享本机环境，不改变本报告的证据等级。

```bash
set -euo pipefail
L3_REPRO_ROOT=$(mktemp -d /mnt/d/XNLH/scratch/l3-repro-XXXXXX)
L3_SOURCE_SHA=14440e601b2df16dce5faf9fd6eb944a16446fd4
for side in a b; do
    mkdir -p "$L3_REPRO_ROOT/build_$side" "$L3_REPRO_ROOT/run_$side"
    git -C /mnt/d/XNLH archive "$L3_SOURCE_SHA" | tar -x -C "$L3_REPRO_ROOT/build_$side"
done
L3_WORKSPACE="$L3_REPRO_ROOT/build_a/quant-rs"
L3_RUN_DIR="$L3_REPRO_ROOT/run_a"
L3_REAL_BIN="$L3_WORKSPACE/target/debug/xnlh-real"
L3_BACKTEST_BIN="$L3_WORKSPACE/target/debug/backtest-cli"
cd "$L3_WORKSPACE"
```

在各自 quant-rs 目录运行下文构建命令；运行 B 时将路径中的 build_a/run_a 改为 build_b/run_b。离线运行前检查 run 目录及其上一级 .env/quant/.env、/opt/xnlh/.env 均不存在，有文件则停止，不读取凭据；在对应私有 run 目录执行归档 fixture 生成代码，再运行下文二进制命令。仅删除本次 mktemp 创建的目录，先核对其绝对路径归属 scratch/l3-repro-*。

## 二、同机双目录干净构建对照度量 (Build A vs Build B)

### 1. 源码身份比对
两套导出目录关键源码文件 SHA256 均一致：
- `Cargo.lock`: `dcc03ca551d809a601d329830f957d782cfe34e1d3bf920566aa29cb219122ef`
- `quant-rs/bins/xnlh-real/src/main.rs`: `b3e4c8dfc34ae01572f2510bdeb91ff899e0b3c6b04319c30884d9e6852e6209`
- `quant-rs/bins/backtest-cli/src/main.rs`: `d5e0da03322df745b20506ab28ecfdcdf4022b2eb58683fec6c7b1a21544d248`

### 2. 构建命令与实际度量
- **构建命令**:
  ```bash
  env -i PATH=/home/man_shan_ji/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
         HOME=/home/man_shan_ji \
         CARGO_HOME=/home/man_shan_ji/.cargo \
         RUSTUP_HOME=/home/man_shan_ji/.rustup \
         cargo build --locked --bin xnlh-real --bin backtest-cli
  ```
- **构建 Profile**: 默认 `dev` profile（未带 `--release`，本次未覆盖生产 release profile 的重建）。

| 产物度量指标 | Build A (独立目录与 target) | Build B (独立目录与 target) | 对照结果 |
| :--- | :--- | :--- | :--- |
| **退出码** | `0` | `0` | 两套均构建成功 |
| **编译耗时** | 291s | 170s | 均为冷编译，耗时差异为宿主机调度波动 |
| **xnlh-real 大小** | 227,558,856 字节 | 227,558,856 字节 | **大小完全一致** |
| **xnlh-real SHA256** | `56a25185c00dda1ffaa932667743681d3270fcf03ba9603a5cd7de904277aa39` | `980370902a077ed6dee5045b671058a33e4b9cf5075981e61c07ed4cf22f07a9` | **哈希不同** |
| **backtest-cli 大小** | 28,363,064 字节 | 28,363,064 字节 | **大小完全一致** |
| **backtest-cli SHA256**| `01a7d5d17b9ab12ec3d4f513b6f44462646554a767395343a0f432499ea10f78` | `7388ec752f2c38ad82fe322d48268653b60badb1afd6bb4cf4bff3aca2b52a3f` | **哈希不同** |

### 3. 二进制差异结论修正
- **观察到的事实**:
  - `strings` 比对在产物 A 中观察到源码路径 `/tmp/xnlh_l3_verify_$$/build_a/quant-rs`；
  - `strings` 比对在产物 B 中观察到源码路径 `/tmp/xnlh_l3_verify_$$/build_b/quant-rs`；
- **修正结论**:
  - **观察到绝对路径差异，但尚未完成全部二进制差异的完整归因**；
  - 不做“可执行指令完全一致”或“哈希差异全部来自 DWARF 路径”等无直接反汇编证据的断言；
  - 明确本次是 `dev` 构建，未验证生产 `release` profile。

---

## 三、有限离线行为对照与归一化规则

### 1. 离线对照一：xnlh-real 的 dev 产物入口 (`xnlh-real --dry-run --once`)
先执行 `cd "$L3_RUN_DIR"`；下面为 codex 补充的显式私有路径复现模板，历史启动结果仍来自 agy 报告。
- **执行命令**:
  ```bash
  env -i PATH=/home/man_shan_ji/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
         HOME=/home/man_shan_ji \
         XNLH_DATA_DIR="$L3_RUN_DIR/data" \
         XNLH_ALPHA_DB="$L3_RUN_DIR/data/alpha_os.db" TMPDIR="$L3_RUN_DIR" \
         "$L3_REAL_BIN" --dry-run --once
  ```
- **输出比对与归一化规则 (Whitelist)**:
  1. `^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}` -> `[TIMESTAMP]`（行首系统时间）；
  2. `at [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} UTC` -> `at [TIMESTAMP] UTC`（启动时点日志）；
  3. `xnlh-dry-run-[0-9]+-[0-9]+` -> `[DRY_RUN_DIR]`（临时目录名中的 PID 与纳秒时间戳）；
  4. 指定集合字段成员顺序: `{"SPCX", "SNDK"}` 与 `{"SNDK", "SPCX"}` 保留所有标的成员，仅为 Rust `HashSet` 迭代输出顺序差异；
  5. 严禁整份日志乱序排序，严禁删除整行业务输出。
- **对照结果**:
  - 退出码: A 为 `0`，B 为 `0`；
  - 参数签名 (`Param Hash`): 均为 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`；
  - 配置基线: `Baseline: body=0.55, wick=0.38, hold=3h | sl=3.0%, be=1.5%(buf=0.200%), trail=1.5%, tp=8.0% | fee=0.000086 | mdd=10%, dl=5%, consec=6, cool=12h` 完全一致；
  - 控制流: 独占锁获取、DB 连接、选股池回退、NullBroker 离线执行轨、Fail-closed 取数告警及 run-once 平稳退出完全一致。

---

### 2. 离线对照二：固定确定性输入回放对照 (`backtest-cli`)

#### 完整 Fixture 生成脚本与 Schema 归档
为保证该对照完全可复现，以下为生成 70 根确定性 K 线数据库的完整 Python 脚本：
```python
import sqlite3
import datetime

# 目标数据库: fixture.db (生成后 SHA256 为 86f6106fbb0e3a57220667f9abdb7cd9efe34d0cc1f3f19e055af79b913a7d23)
conn = sqlite3.connect("fixture.db")
c = conn.cursor()
c.execute("""
CREATE TABLE ohlcv_1h (
    symbol TEXT NOT NULL,
    ts TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL
)
""")

base_ts = datetime.datetime(2026, 9, 1, 0, 0, 0, tzinfo=datetime.timezone.utc)
for i in range(70):
    cur_ts = base_ts + datetime.timedelta(hours=i)
    ts_str = cur_ts.strftime("%Y-%m-%d %H:%M:%S")
    if i < 50:
        o, h, l, c_px, vol = 100.0, 101.0, 99.0, 100.0, 1000.0
    elif i == 50:
        o, h, l, c_px, vol = 100.0, 105.0, 99.5, 104.5, 5000.0
    elif i < 55:
        o = 104.5 + (i - 50) * 0.5
        h, l, c_px, vol = o + 0.5, o - 0.2, o + 0.3, 2000.0
    else:
        o = 107.0 - (i - 55) * 1.5
        h, l, c_px, vol = o + 0.2, o - 2.0, o - 1.8, 3000.0
    c.execute(
        "INSERT INTO ohlcv_1h VALUES ('TESTSYM', ?, ?, ?, ?, ?, ?)",
        (ts_str, o, h, l, c_px, vol),
    )

conn.commit()
conn.close()
```
- **生成产物 SHA256**: `86f6106fbb0e3a57220667f9abdb7cd9efe34d0cc1f3f19e055af79b913a7d23`；

#### 完整执行命令（在 "$L3_RUN_DIR" 内生成 fixture.db 后）
```bash
env -i PATH=/home/man_shan_ji/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
       HOME=/home/man_shan_ji \
       "$L3_BACKTEST_BIN" \
       --db-path fixture.db \
       --symbols TESTSYM \
       --pos-size 1.0 \
       --leverage 2.0 \
       --fixed-sl 0.03 \
       --trailing-sl 0.015 \
       --be-threshold 0.015 \
       --be-buffer 0.002
```

#### 汇总显示值对比与范围限定
- **退出码**: A 为 `0`，B 为 `0`；
- **终端汇总显示值**:
  - 总成交交易数: `1 笔`；
  - 胜率: `100.0%`；
  - 盈利因子 (PF): `99.00`；
  - 最大回撤 (MDD): `-0.83%`；
  - 净收益率 (2x): `+9.53%`；
  - 正收益标的数: `1/1 (100.0%)`；
- **差异与范围收窄**:
  - 文本输出仅在耗时字段（`574.66µs` vs `493.83µs`）存在 CPU 瞬时波动差异；
  - **声明**: 本次回测仅对比了上述 CLI 终端汇总显示值，**未升格为完整逐交易订单记录及逐 bar 净值曲线的高精度一致性证明**。

---

## 四、最终结论与未验证范围声明

1. **同机构建完成**: 在同一 WSL 主机内完成了基于两套独立导出目录的 dev profile 干净重建；
2. **独立环境缺口保留**: 缺少容器化独立环境，未满足物理/沙箱级独立干净环境构建标准，原 L3 缺口继续保留；
3. **二进制哈希差异归因不完全**: 观察到源码绝对路径差异，但未作全部差异的深入证明，未验证 release profile；
4. **有限行为一致**: `--dry-run --once` 的参数签名与离线启动轨一致，固定 fixture 回测的终端汇总指标一致；
5. **未验证范围**: 真实交易所 REST/WebSocket 链路、生产私钥签名、线上真实持仓状态及完整逐 bar 净值精度均未在本次对照范围之内。


## 五、codex 部分证据审阅（2026-10-14 13:14:01 UTC）

- 对象agy/T-VERIFY-20261014-L3-rework@bdc9d9dfe755ee8b69545548fdefef862aa5d7aa。工具链、锁文件及两入口源码SHA经上轮本地只读核对匹配，本次候选保留业务源码与主干协作内容，无生产访问。
- 本次直接提取报告中的完整Python代码，在scratch/L3-review私有临时目录执行；生成70行，首末UTC为2026-09-01 00:00:00至2026-09-03 21:00:00，数据库SHA与报告86f6106fbb0e3a57220667f9abdb7cd9efe34d0cc1f3f19e055af79b913a7d23逐字匹配。环境Python3.12.3/SQLite3.45.1；按symbol/ts排序后的逻辑行JSON SHA为10371678a80771cb395a609d7228b8602f455a0a49846ff41456da9730eb2cdd。此为输入复现，不是重跑两套回测。
- 结论：同机dev干净重建及有限对照的证据整理审阅通过，独立环境、release重建、字节复现及完整曲线高精度对照仍未验证，原L3目标继续不勾完成。二进制/回放执行结果来源agy原报告；codex未重建Rust、未重跑二进制或读取生产。
- 本轮停止环境扩建与重复构建，后续有现成合适环境时再决定补验；下一张Q1。两个旧agy L3分支不重复合；当前统一候选codex/T-VERIFY-20261014-L3-acceptance仅两Markdown，待用户批准合入。
- 独立输入核查收据：本地scratch/L3-review/fixture-check-bdc9.json。临时生成数据库与探针已清理；检查链接、围栏、差分，按文档级验证，不跑全量门禁。
