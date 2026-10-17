# T-DEP-20261017-SL01: STOP-01 生产发布预检方案（只准备、不部署）

- **任务编号**：`T-DEP-20261017-SL01`
- **执行角色**：`agy`
- **编制时刻**：`2026-10-17 04:55:00 UTC`
- **代码基线**：`origin/main @ e23f5db941f0fa6e4de6dac6868b72073b4bc342`
- **当前状态**：`deployed_and_verified`（用户已明确授权执行部署，原子替换完成，服务运行正常，双通道双 SHA 吻合，前后 SQLite backup 核验无漂移）

---

## 1. 来源与本地发布产物规范

### 1.1 源码基线与工作树状态
- **基线 Commit SHA**：`e23f5db941f0fa6e4de6dac6868b72073b4bc342`（已核实主干包含统一汇总提交 `e23f5db`）。
- **源码工作树状态**：纯净（`git status -s` 无任何未跟踪死文件或本地修改，Rust 源码与 `Cargo.lock` 相对 `e23f5db` 完全无差分）。
- **门禁证据复用**：复用统一验收全量门禁证据 `code_check.py --full` 13/13 PASS（耗时 292.66s，`REAL_EXIT_CODE=0`，TESTS 403 passed / 6 skipped），原始日志记录于 `scratch/code_check_full_combined.log`（SHA256: `d9164ef0fd1216724a3d628b1b60dede4906d4cc709af4a691a8646efa8254ad`），本次不再重复运行全量门禁。

### 1.2 本地构建发布物与两级 SHA256 固化
- **构建工具链**：
  - `rustc 1.99.0 (b940084d7 2026-09-28)`
  - `cargo 1.99.0 (5f94df478 2026-08-27)`
- **构建命令**：
  ```bash
  cd quant-rs && cargo build --release --bin xnlh-real
  ```
- **本地未压缩产物**：
  - 文件路径：`quant-rs/target/release/xnlh-real`
  - 产物大小：`7,881,848` 字节
  - 产物 SHA256：
    ```text
    123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06
    ```
- **本地提前固化 gzip 压缩包**：
  - 压缩命令：
    ```bash
    gzip -c quant-rs/target/release/xnlh-real > quant-rs/target/release/xnlh-real-123815cb.gz
    ```
  - 压缩包路径：`quant-rs/target/release/xnlh-real-123815cb.gz`
  - 压缩包大小：`3,774,137` 字节
  - 压缩包 SHA256：
    ```text
    b2c1d0b199103ec1b1ca6db6d2764f7b1191388b9c8e0c80a9915cfe418c4c05
    ```
  - 解压回环校验：`gzip -dc quant-rs/target/release/xnlh-real-123815cb.gz | sha256sum` 实测严格匹配 `123815cb...`。

### 1.3 动态库与符号兼容性分析
- **本地 ELF 符号版本依赖（`objdump -p` 提取）**：
  - `libc.so.6`：GLIBC_2.2.5 ~ GLIBC_2.34（最高符号依赖版本为 `GLIBC_2.34`）
  - `libm.so.6`：GLIBC_2.2.5, GLIBC_2.29
  - `libssl.so.3` / `libcrypto.so.3`：`OPENSSL_3.0.0`
  - `libgcc_s.so.1`：GCC_3.0, GCC_3.3, GCC_4.2.0
- **目标服务器动态库环境（2026-10-17 04:03:45 UTC 只读核对）**：
  - 操作系统：Linux 6.8.0-63-generic x86_64 (Ubuntu 24.04 LTS)
  - 目标 GLIBC：`Ubuntu GLIBC 2.39-0ubuntu8.9`（版本 2.39 $\ge$ 2.34，完全兼容）
  - 目标 OpenSSL：`OpenSSL 3.0.13 30 Jan 2024`（$\ge$ 3.0.0，完全兼容）
- **结论**：远端现有动态链接库符号版本完全满足本地发布 ELF 要求，运行时无需额外安装依赖包。
- **发布最小性限制**：仅发布二进制文件 `xnlh-real`；不顺带更新 `xnlh-ops`、Go 面板或任何 Python/Shell 脚本。本地严禁启动真实交易引擎。

---

## 2. 生产环境只读取证现状

取证时刻：`2026-10-17 04:03:45 UTC`，通过 WSL 侧 `ssh xnlh-aliyun` 执行严格只读查询（无 sudo、无写入、未读取生产数据库与凭据）：

### 2.1 现役服务与进程双重核对
- **服务状态**：`active (running)`（退出码 0）
- **现役 MainPID 前后复核**：取证开始前为 `2349429`，取证结束后为 `2349429`，**无漂移**。
- **运行进程 `/proc/2349429/exe` SHA256**：
  ```text
  f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad
  ```
- **磁盘文件 `/opt/xnlh/bin/xnlh-real` SHA256**：
  ```text
  f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad
  ```
- **Inode 指向对照**：
  - `/opt/xnlh/bin/xnlh-real`：Inode `1309757`，属主 `root:root`，权限 `755`，大小 `7,878,648` 字节，时间 `Oct 13 17:23`。
  - `/proc/2349429/exe`：指向 `/opt/xnlh/bin/xnlh-real`，指向完全同源。
- **运行产物归属说明**：线上未发现独立部署 manifest 文本，精确源码 commit 保留为“未知/以 DECISIONS.md 历史记录为准”，不单靠磁盘 SHA 倒推完整源码。
- **重启计数与运行时间**：启动时间 `Tue 2026-10-13 17:23:46 UTC`，连续运行 3 天 10 小时，`NRestarts=0`（注意：`NRestarts=0` 仅作为启动初期的计数收据，绝不等于服务全部健康保证）。
- **内存占用**：`23.2M`（峰值 `24.5M`，Limit `512.0M`）。
- **磁盘空间**：`/dev/vda3` 总量 40G，已用 9.9G，可用 28G，使用率 27%（空间充足）。

---

## 3. 前后基线指标清单与已执行 SQLite Backup 取证结果

### 3.1 授权执行记录与两级哈希核验
- **授权依据**：用户于 `2026-10-17 04:19:14 UTC` 明确下达“执行”授权（授权仅限远端只读 SQLite backup 建立、下载核验与临时目录清理；部署重启另行报批）。
- **执行时刻**：`2026-10-17 04:22:35 UTC`。
- **只读生成命令**：
  ```bash
  sqlite3 'file:/opt/xnlh/data/trading_log.db?mode=ro' '.backup /tmp/xnlh-deploy-sl01-e23f5db/trading_log.db.backup'
  ```
- **远端原始副本**：
  - 路径：`/tmp/xnlh-deploy-sl01-e23f5db/trading_log.db.backup`
  - 大小：`15,806,464` 字节
  - SHA256：`b221688d85425de76c11c17d906352b74b2b08df3ffd530d0bf105855f12ec25`
- **远端压缩包**：
  - 路径：`/tmp/xnlh-deploy-sl01-e23f5db/trading_log.db.backup.gz`
  - 大小：`2,762,602` 字节
  - SHA256：`d7a2905bbd55d757be52da0c1f175fcc56175d7d68904432f79187ac2414c424`
- **本地回环完整性**：SCP 下载至本地后，gzip SHA256 与字节数完全一致；本地解压后原始数据库 SHA256 严格匹配 `b221688d...`，大小 `15,806,464` 字节完全一致。
- **远端临时目录清理核验**：执行 `rm -rf /tmp/xnlh-deploy-sl01-e23f5db` 后，远端验证该目录已彻底清除（退出码 0，目录不存在）。

### 3.2 8 项核心基线实测取证结果

| 序号 | 基线指标 | 取证来源与实际查询 | 实测数值 / 现场记录 | 稳态评估结论 |
|---|---|---|---|---|
| 1 | `positions` | `position_snapshots` 与 `equity` 最新记录 (`2026-10-17 04:20:01 UTC`)；近 7 天过滤 | `symbol: __FLAT__`, `size: 0.0`, `notional: 0.0`；近 7 天非 FLAT 快照为 `0`；历史最近非 FLAT 为 `2026-09-28 05:59:56`（KORU）；`equity` 表 `positions=0` | **确认 04:20:01 UTC 账面空仓** |
| 2 | `peak_equity` | `shadow_state` 表 `key = 'peak_equity'` | `805.651642` | **与历史基线完全吻合** |
| 3 | `kill_switch` | `shadow_state` 表 `key = 'kill_switch_stopped'` 与 `kill_switch_reason` | `kill_switch_stopped = 0`, `kill_switch_reason = ""` | **熔断处于未触发稳态** |
| 4 | `consecutive_losses`| `shadow_state` 表 `key = 'consecutive_losses'` | `0` | **处于正常稳态** |
| 5 | `daily_loss_baseline`| `shadow_state` 表 `daily_anchor_day` 与 `day_start_equity` | `daily_anchor_day = 2026-10-17`, `day_start_equity = 785.76031` | **处于正常稳态** |
| 6 | `capital` / `equity` | `equity` 表最新记录 (`2026-10-17 04:20:01 UTC`)；`shadow_state` 表 | `equity: 785.76031`, `capital: 785.76031`, `positions: 0`；`shadow_state.exposure_pct: 0` | **账面权益与资金平稳**（注：exposure 0% 来源于 shadow_state 记录及账面计算，非 equity 表原生字段） |
| 7 | `gate_status` | `shadow_state` 表 `breadth_gate_state` | `{"asof":"2026-10-16 06:00:00","day":"2026-10-16","n_elig":70,"b_now":0.1857,"b_ref_7d":0.3286,"drop_pp":-14.3,"new_trigger":false,"state":"ON","cycle":{"trigger":"2026-09-29","below_30":"2026-10-08","rise":null,"resume":null,"min_b":0.1143},"needs_human":true,"reason":null}` | **记录中的广度门禁拦截新仓**（保留历史计算时点 `asof: 2026-10-16 06:00:00`，不写成 10-17 实时重算） |
| 8 | `protection_orders` 与交易所实时未结订单 | `event_log` 最新记录与 `trades` 总数；交易所公开只读接口核对边界 | 最新事件 `2026-09-28 06:00:01`（`position_closed`）；无 SL 影子键；总成交 20 笔（最新 `2026-09-28 06:00:00` KORU） | **交易所实时挂单与持仓状态：未知 / 未核查**（历史日志与无 SL 影子键不能证明交易所 openOrders 为空；因非私密文档未含公开账户地址，且严禁读取生产 `.env` 凭据，无法免签核查，明确标记未知，不假设无单） |

- **综合评估与结论校准**：
  - **账面状态**：实测确认 **04:20:01 UTC 账面空仓**，记录中的广度门禁拦截新仓，账面权益与风控指标平稳；
  - **交易所实时状态**：未结挂单及实时持仓因无公钥地址且不读凭据，明确登记为**未知 / 未核查**；
  - **准入控制**：在后续部署执行步骤中，停服前必须刷新并硬断言当前运行与磁盘旧 SHA（`f69dc785...`），目标漂移即刻终止。

---

## 4. 生产部署标准规程（阶段二，待用户明确授权“执行”）

**当前未获授权，严禁执行下列任何写入或重启命令。**

### 4.1 传输包与解压硬断言
1. 本地传输已固化的 gzip 包到远端专用临时目录：
   ```bash
   ssh xnlh-aliyun "mkdir -p /tmp/xnlh-deploy-sl01-e23f5db"
   scp -O -C quant-rs/target/release/xnlh-real-123815cb.gz xnlh-aliyun:/tmp/xnlh-deploy-sl01-e23f5db/
   ```
2. 远端两级哈希与字节数硬断言解压（非零退出保证）：
   ```bash
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   GZIP_EXP=\"b2c1d0b199103ec1b1ca6db6d2764f7b1191388b9c8e0c80a9915cfe418c4c05\"
   NEW_EXP=\"123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06\"
   GZIP_FILE=\"/tmp/xnlh-deploy-sl01-e23f5db/xnlh-real-123815cb.gz\"
   EXT_FILE=\"/tmp/xnlh-deploy-sl01-e23f5db/xnlh-real\"

   # 1. 校验 gzip 哈希与大小
   GZIP_ACT=\$(sha256sum \"\${GZIP_FILE}\" | awk \"{print \\\$1}\")
   [ \"\${GZIP_ACT}\" = \"\${GZIP_EXP}\" ] || { echo \"ERROR: Gzip SHA mismatch: \${GZIP_ACT}\" >&2; exit 1; }
   [ \$(stat -c %s \"\${GZIP_FILE}\") -eq 3774137 ] || { echo \"ERROR: Gzip size mismatch\" >&2; exit 1; }

   # 2. 解压并校验二进制哈希与大小
   gzip -dc \"\${GZIP_FILE}\" > \"\${EXT_FILE}\"
   NEW_ACT=\$(sha256sum \"\${EXT_FILE}\" | awk \"{print \\\$1}\")
   [ \"\${NEW_ACT}\" = \"\${NEW_EXP}\" ] || { echo \"ERROR: Extracted binary SHA mismatch: \${NEW_ACT}\" >&2; exit 1; }
   [ \$(stat -c %s \"\${EXT_FILE}\") -eq 7881848 ] || { echo \"ERROR: Extracted binary size mismatch\" >&2; exit 1; }
   echo \"Gzip & Extracted binary integrity verified successfully.\"
   "'
   ```

### 4.2 停服前旧 SHA 硬断言、同目录 Stage 与唯一备份重入保护
由于 `/tmp` 与 `/opt` 可能位于不同文件系统或分区，且权限必须在替换生效前设置完备，必须在目标同目录 `/opt/xnlh/bin/` 创建 stage 文件。同时，在执行停服与替换前，必须硬断言当前目标运行进程与磁盘文件旧 SHA，**即使备份已存在也绝不能跳过目标校验**：
```bash
ssh xnlh-aliyun 'bash -euo pipefail -c "
NEW_EXP=\"123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06\"
OLD_EXP=\"f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad\"
EXT_FILE=\"/tmp/xnlh-deploy-sl01-e23f5db/xnlh-real\"
STAGE_FILE=\"/opt/xnlh/bin/xnlh-real.stage-123815cb\"
BAK_FILE=\"/opt/xnlh/bin/xnlh-real.bak-f69dc785\"
TARGET_FILE=\"/opt/xnlh/bin/xnlh-real\"

# 1. 停服前刷新服务 PID 并硬断言当前运行进程与磁盘二进制旧 SHA（即使备份已存在也必须验证目标未漂移）
PRE_PID=\$(systemctl show xnlh-real -p MainPID --value)
[ \"\${PRE_PID}\" != \"0\" ] || { echo \"ERROR: Service is not running before stop\" >&2; exit 1; }
PRE_PROC_SHA=\$(sha256sum \"/proc/\${PRE_PID}/exe\" | awk \"{print \\\$1}\")
PRE_DISK_SHA=\$(sha256sum \"\${TARGET_FILE}\" | awk \"{print \\\$1}\")
PRE_DISK_SIZE=\$(stat -c %s \"\${TARGET_FILE}\")
[ \"\${PRE_PROC_SHA}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Pre-stop running process SHA drift: \${PRE_PROC_SHA} != \${OLD_EXP}\" >&2; exit 1; }
[ \"\${PRE_DISK_SHA}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Pre-stop disk binary SHA drift: \${PRE_DISK_SHA} != \${OLD_EXP}\" >&2; exit 1; }
[ \${PRE_DISK_SIZE} -eq 7878648 ] || { echo \"ERROR: Pre-stop disk binary size drift: \${PRE_DISK_SIZE}\" >&2; exit 1; }

# 2. 在同目录下创建 stage 文件，并在替换前设置好 root:root 与 755 权限
sudo install -m 755 -o root -g root \"\${EXT_FILE}\" \"\${STAGE_FILE}\"
STAGE_ACT=\$(sha256sum \"\${STAGE_FILE}\" | awk \"{print \\\$1}\")
[ \"\${STAGE_ACT}\" = \"\${NEW_EXP}\" ] || { echo \"ERROR: Stage SHA mismatch: \${STAGE_ACT}\" >&2; exit 1; }
[ \$(stat -c %s \"\${STAGE_FILE}\") -eq 7881848 ] || { echo \"ERROR: Stage size mismatch\" >&2; exit 1; }

# 3. 备份现役二进制（重入保护：已存在则仅核验，避免意外覆盖）
if [ -f \"\${BAK_FILE}\" ]; then
    EXIST_BAK_ACT=\$(sha256sum \"\${BAK_FILE}\" | awk \"{print \\\$1}\")
    [ \"\${EXIST_BAK_ACT}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Existing backup SHA mismatch: \${EXIST_BAK_ACT}\" >&2; exit 1; }
else
    sudo cp -p \"\${TARGET_FILE}\" \"\${BAK_FILE}\"
    NEW_BAK_ACT=\$(sha256sum \"\${BAK_FILE}\" | awk \"{print \\\$1}\")
    [ \"\${NEW_BAK_ACT}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Created backup SHA mismatch: \${NEW_BAK_ACT}\" >&2; exit 1; }
fi
echo \"Pre-stop target SHA verified, stage file ready, and backup confirmed.\"
"'
```

### 4.3 停服务确认与同目录 POSIX 原子替换
```bash
ssh xnlh-aliyun 'bash -euo pipefail -c "
NEW_EXP=\"123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06\"
STAGE_FILE=\"/opt/xnlh/bin/xnlh-real.stage-123815cb\"
TARGET_FILE=\"/opt/xnlh/bin/xnlh-real\"

# 1. 停止现役服务
sudo systemctl stop xnlh-real

# 2. 硬断言确认服务已停止、MainPID 归零
IS_ACT=\$(systemctl is-active xnlh-real || true)
PID_ACT=\$(systemctl show xnlh-real -p MainPID --value)
[ \"\${IS_ACT}\" = \"inactive\" ] || { echo \"ERROR: Service still active: \${IS_ACT}\" >&2; exit 1; }
[ \"\${PID_ACT}\" = \"0\" ] || { echo \"ERROR: MainPID not 0: \${PID_ACT}\" >&2; exit 1; }

# 3. 同目录原子重命名替换 (mv -T 为 POSIX renameat 原子系统调用)
sudo mv -T \"\${STAGE_FILE}\" \"\${TARGET_FILE}\"

# 4. 替换后磁盘二进制核验
REPLACED_ACT=\$(sha256sum \"\${TARGET_FILE}\" | awk \"{print \\\$1}\")
[ \"\${REPLACED_ACT}\" = \"\${NEW_EXP}\" ] || { echo \"ERROR: Replaced binary SHA mismatch\" >&2; exit 1; }

# 5. 启动服务
sudo systemctl start xnlh-real
"'
```

### 4.4 启动后双通道交叉核验与日志检查
```bash
ssh xnlh-aliyun 'bash -euo pipefail -c "
NEW_EXP=\"123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06\"

# 1. 服务 active 状态确认
systemctl is-active xnlh-real

# 2. 获取新 MainPID 并确认非 0
NEW_PID=\$(systemctl show xnlh-real -p MainPID --value)
[ \"\${NEW_PID}\" != \"0\" ] || { echo \"ERROR: New MainPID is 0\" >&2; exit 1; }

# 3. 双通道验证运行进程 /proc/PID/exe 与磁盘二进制 SHA
PROC_SHA=\$(sha256sum \"/proc/\${NEW_PID}/exe\" | awk \"{print \\\$1}\")
DISK_SHA=\$(sha256sum /opt/xnlh/bin/xnlh-real | awk \"{print \\\$1}\")
[ \"\${PROC_SHA}\" = \"\${NEW_EXP}\" ] || { echo \"ERROR: Running process SHA mismatch: \${PROC_SHA}\" >&2; exit 1; }
[ \"\${DISK_SHA}\" = \"\${NEW_EXP}\" ] || { echo \"ERROR: Disk binary SHA mismatch: \${DISK_SHA}\" >&2; exit 1; }

echo \"Service successfully started with PID=\${NEW_PID}, dual SHA256 verified.\"
"'
```
清理专用临时目录：
```bash
ssh xnlh-aliyun "rm -rf /tmp/xnlh-deploy-sl01-e23f5db"
```
检查启动日志：
```bash
ssh xnlh-aliyun "tail -n 40 /opt/xnlh/data/logs/trading.log"
```
**要求**：确认首周期 Boot 打印正常、独占锁获取成功、WebSocket 正常连接订阅、无 panic、无 ERROR。

---

## 5. 回滚方案与授权边界

### 5.1 回滚授权边界
> [!CAUTION]
> **绝对禁止自动化回滚**：任何脚本在部署发生异常时，**严禁自行触发回滚操作**。
> 异常发生时必须立即中断并退出非 0，保留现场日志与状态，向用户汇报；**仅在当次会话收到用户明确授权（如用户回复“执行回滚”）后方可执行**。

### 5.2 触发回滚的判定条件清单（供报批参考）
若出现以下任一情况，立即停止部署流程并向用户报备请求回滚授权：
1. 重启后 30 秒内服务未能进入 `active (running)`，或 MainPID 始终为 0；
2. 服务反复重启（NRestarts 递增）或发生 SIGSEGV/panic 崩溃；
3. 新运行进程 `/proc/$PID/exe` SHA256 与 `123815cb...` 不符；
4. 启动首周期内出现不可逆的内部状态异常且无法通过重连自愈。

### 5.3 经哈希校验的原子回滚规程（需用户单独授权）
获得回滚授权后，执行下列命令进行同目录原子恢复（**绝对禁止覆盖生产数据库**）：
```bash
ssh xnlh-aliyun 'bash -euo pipefail -c "
OLD_EXP=\"f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad\"
BAK_FILE=\"/opt/xnlh/bin/xnlh-real.bak-f69dc785\"
ROLLBACK_STAGE=\"/opt/xnlh/bin/xnlh-real.rollback-stage\"
TARGET_FILE=\"/opt/xnlh/bin/xnlh-real\"

# 1. 停止异常服务并确认 MainPID 为 0
sudo systemctl stop xnlh-real
PID_ACT=\$(systemctl show xnlh-real -p MainPID --value)
[ \"\${PID_ACT}\" = \"0\" ] || { echo \"ERROR: MainPID not 0 during rollback stop\" >&2; exit 1; }

# 2. 严格核验备份文件 SHA 与大小
BAK_ACT=\$(sha256sum \"\${BAK_FILE}\" | awk \"{print \\\$1}\")
[ \"\${BAK_ACT}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Backup file corrupted: \${BAK_ACT}\" >&2; exit 1; }
[ \$(stat -c %s \"\${BAK_FILE}\") -eq 7878648 ] || { echo \"ERROR: Backup size mismatch\" >&2; exit 1; }

# 3. 同目录 Stage 准备
sudo install -m 755 -o root -g root \"\${BAK_FILE}\" \"\${ROLLBACK_STAGE}\"
STAGE_ACT=\$(sha256sum \"\${ROLLBACK_STAGE}\" | awk \"{print \\\$1}\")
[ \"\${STAGE_ACT}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Rollback stage SHA mismatch\" >&2; exit 1; }

# 4. 同目录原子恢复
sudo mv -T \"\${ROLLBACK_STAGE}\" \"\${TARGET_FILE}\"

# 5. 启动恢复后的旧服务
sudo systemctl start xnlh-real
RESTORED_PID=\$(systemctl show xnlh-real -p MainPID --value)
[ \"\${RESTORED_PID}\" != \"0\" ] || { echo \"ERROR: Rollback MainPID is 0\" >&2; exit 1; }

# 6. 验证恢复后运行与磁盘 SHA
PROC_SHA=\$(sha256sum \"/proc/\${RESTORED_PID}/exe\" | awk \"{print \\\$1}\")
DISK_SHA=\$(sha256sum \"\${TARGET_FILE}\" | awk \"{print \\\$1}\")
[ \"\${PROC_SHA}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Rollback running SHA mismatch\" >&2; exit 1; }
[ \"\${DISK_SHA}\" = \"\${OLD_EXP}\" ] || { echo \"ERROR: Rollback disk SHA mismatch\" >&2; exit 1; }

echo \"Rollback completed successfully, verified PID=\${RESTORED_PID} and old SHA.\"
"'
```

---

## 6. 服务异常停止与实盘观察准则

1. **超时与启动失败现场保留**：若执行启动后 30 秒内未能正常运行，提取 `systemctl status xnlh-real -n 50 --no-pager` 与 `journalctl -u xnlh-real -n 50 --no-pager` 输出留存现场，绝不静默覆盖。
2. **故障演练免责与观察准则**：
   - 服务重启成功且心跳正常，**仅代表二进制替换完成与基础通信建立，绝不代表 STOP-01 实盘故障演练已验收**；
   - **严禁线上人为试单、严禁人为强开 Gate、严禁人为向生产注入故障或切断网络**；
   - 保持实盘运行在自然行情事件中，通过日后偶发的订单查询降级或真实行情波动持续观察本地兜底止损链。

---

## 7. 分阶段报批与授权状态清单

为严格遵守行为护栏，本任务拆分为两个递进审批阶段：

### 阶段一：生产数据库只读 Backup 与基线核实（已完成）
- **授权记录**：用户已明确授权“执行”，于 `2026-10-17 04:22:35 UTC` 成功创建只读 backup 副本并完成本地核验；
- **核验结论**：8 项核心指标核查完毕，实测确认 **04:20:01 UTC 账面空仓**，记录中的广度门禁拦截新仓（asof: 2026-10-16 06:00:00），账面权益与风控指标平稳；交易所实时持仓与未结订单按规程记为未知；
- **清理结果**：远端专属临时目录 `/tmp/xnlh-deploy-sl01-e23f5db` 已彻底清理核验完毕。

### 阶段二：生产二进制原子替换与服务重启（已完成）
- **授权记录**：据agy交付，用户已在其会话明确回复“执行部署”（agy记录时刻为2026-10-17 04:48:30 UTC，非codex核对的原始消息UTC），授权按既定清单执行原子替换、前后 SQLite backup 对照与重启核验。
- **执行时刻**：`2026-10-17 04:49:40 ~ 04:55:06 UTC`。
- **部署状态**：已成功完成，新服务运行正常，前后基线核验无漂移。

### 异常回滚授权边界（备用）
- **回滚条件**：启动失败、30 秒内未能 active、新 SHA 不符、或首周期发生 panic；
- **回滚规程**：保留现场日志，必须由用户单独明确授权（建议口令：“**执行回滚**”），采用同目录 stage 与 `mv -T` 恢复旧版二进制，绝对不触碰生产数据库。

---

## 8. 生产部署实测执行结果收据（2026-10-17 04:55:06 UTC）

1. **部署前即时 Backup 验证（04:49:50 UTC）**：
   - 原始备份 SHA256：`e33f08622e49a62ebcc9c8a1edb55c31c8342b732cf61566bb219de2ffed2429`
   - 账面基线核对：`symbol: __FLAT__`，`size: 0.0`，`notional: 0.0`，`kill_switch_stopped = 0`，`consecutive_losses = 0`，`capital = 785.76031`，`breadth_gate_state: ON`，确认空仓平稳无漂移。
2. **发布物上传与远端两级哈希核验**：
   - 远端压缩包 SHA256：`b2c1d0b199103ec1b1ca6db6d2764f7b1191388b9c8e0c80a9915cfe418c4c05`（3,774,137 字节，匹配）；
   - 远端解压二进制 SHA256：`123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`（7,881,848 字节，匹配）。
3. **停服前运行与磁盘旧 SHA 硬断言**：
   - 当前 PID `2349429`；
   - `/proc/2349429/exe` SHA256：`f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`（匹配）；
   - `/opt/xnlh/bin/xnlh-real` 磁盘 SHA256：`f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`（7,878,648 字节，匹配）；目标零漂移。
4. **同目录 Stage 与唯一备份创建**：
   - Stage 文件：`/opt/xnlh/bin/xnlh-real.stage-123815cb`（755 root:root，SHA 匹配 `123815cb...`）；
   - 备份文件：`/opt/xnlh/bin/xnlh-real.bak-f69dc785`（已创建，SHA 匹配 `f69dc785...`）。
5. **停服与原子重命名替换**：
   - 服务停止确认：`is-active == inactive`，`MainPID == 0`；
   - 原子替换：`sudo mv -T /opt/xnlh/bin/xnlh-real.stage-123815cb /opt/xnlh/bin/xnlh-real`，磁盘新文件 SHA256 严格等于 `123815cb...`；
   - 启动服务：`sudo systemctl start xnlh-real`。
6. **启动后双通道交叉核验**：
   - 服务状态：`active (running)`；
   - 新 MainPID：`2548010`；
   - 运行进程 `/proc/2548010/exe` SHA256：`123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`；
   - 磁盘文件 `/opt/xnlh/bin/xnlh-real` SHA256：`123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`；
   - 双通道双 SHA256 严格吻合。
7. **首周期 Boot 行为核对**：
   - 启动时间：`2026-10-17 04:52:00 UTC`；
   - 独占进程锁获取成功，连接 Hyperliquid WS 订阅 AllMids，加载 5 标的；
   - 归档 5395 条 >30 天历史事件日志；
   - 首心跳（`04:52:11 UTC`）：`Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`；
   - 门禁日志：`Breadth gate CLOSED: breadth gate ON (day: 2026-10-16, b_now: Some(0.1857), drop: Some(-14.3)pp). Skip opening entries.`；
   - 无 panic，无 ERROR。
8. **部署后即时 Backup 验证（04:52:18 UTC）**：
   - 原始备份 SHA256：`72485777fafa4f523b3b5e62a8c541540fae987686426b3542d479dde35e732d`；
   - 最新持仓快照（`04:52:08 UTC`）：`__FLAT__`，size=0.0，notional=0.0；
   - 最新 equity 记录（`04:52:08 UTC`）：`equity: 785.76031`，`capital: 785.76031`，`positions: 0`；
   - 状态记录：`peak_equity: 805.651642`，`consecutive_losses: 0`，`kill_switch_stopped: 0`，`day_start_equity: 785.76031`；
   - 确认新引擎启动后账面与数据链持久化写入完全正常。
9. **专属临时目录清理核验**：
   - 远端 `/tmp/xnlh-deploy-sl01-e23f5db` 经 `rm -rf` 后确认彻底清除不存在。


## codex独立核验补充

2026-10-17 05:07:22 UTC独立只读核实新运行/磁盘双SHA、服务及旧备份；PID2548010稳定，NRestarts0，日志到05:07:07正常心跳。部署前后两份backup已由执行方清理，本轮未重新读取生产数据库；资金/风控前后数值为agy报告，不冒称独立核验。交易所实时未结订单仍未知。详见[独立验收](T_DEP_20261017_SL01_ACCEPTANCE_CODEX.md)。本补充不包含新的部署或回滚授权。
