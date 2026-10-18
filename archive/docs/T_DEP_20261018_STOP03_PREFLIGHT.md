# T-DEP-20261018-STOP03 生产发布预检方案（仅准备、不执行部署）

> **任务编号**: `T-DEP-20261018-STOP03-preflight`  
> **执行角色**: `agy`  
> **编制时刻**: 2026-10-18 08:35 UTC  
> **代码基线**: `origin/main @ 426eaa719ac8b23463ab94f60af83b9636d98d84`  
> **发布产物范围**: 仅发布 `xnlh-real` 单一二进制；不修改 `xnlh-ops`、Go 面板、Python 或生产配置；不修改策略与风控参数。  
> **当前状态**: `preflight_prepared_pending_deployment_authorization`（发布产物构建、隔离冒烟与只读取证全部通过，已固化发布物与脚本清单；未经用户明确授权，不合 main、不执行部署、不写生产）。

---

## 一、固定来源与本地构建产物固化

### 1.1 源码基线与工作树纯净性核验
- **基线 Commit**: `426eaa719ac8b23463ab94f60af83b9636d98d84`（STOP-03 最终通过门禁并合入 main 的固定提交）；
- **工作分支**: `agy/T-DEP-20261018-STOP03-preflight`；
- **工作树状态**: 纯净，`git status -s` 无任何未跟踪死文件或临时杂质；
- **发布范围收窄**: 本批次仅构建并发布 `xnlh-real`；`xnlh-ops` 保持生产现役版本 `ff912e77...` 不变。

### 1.2 本地 Release 构建环境与两级 SHA256 固化
- **构建工具链**:
  - `rustc 1.99.0 (b940084d7 2026-09-28)`
  - `cargo 1.99.0 (5f94df478 2026-08-27)`
- **构建命令**:
  ```bash
  cd quant-rs && cargo build --release -p xnlh-real
  ```
  （复用基础依赖编译缓存，由 cargo 基于 `426eaa7` 干净源码对 `quant-core`、`hl-client`、`signal-builder`、`sltp-engine`、`xnlh-real` 进行全新编译，耗时 1m 02s，退出码 0）。
- **固定产物保存目录（主仓独立持久化）**:
  `/mnt/d/XNLH/scratch/deploy-stop03-426eaa7/`
- **产物两级哈希与大小**:

| 文件名 | 类型 | 字节数 (Bytes) | SHA256 校验和 |
|---|---|---:|---|
| `xnlh-real` | ELF 64-bit LSB executable (未压缩原件) | 7,972,888 | `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60` |
| `xnlh-real.gz` | gzip 压缩传输包 (`gzip -n -c`) | 3,810,129 | `95cc43d3df9feb15a9f03ea1f80b65c3dc57ae6f2d331aa4a6db905b0e84b5f4` |

- **解压回环校验 (Decompression Loop Check)**:
  ```bash
  gzip -dc /mnt/d/XNLH/scratch/deploy-stop03-426eaa7/xnlh-real.gz | sha256sum
  # 实测返回: 20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60  - (完全一致)
  ```

### 1.3 参数签名与基线核对
运行新二进制 `xnlh-real --help` 实测输出：
- **参数签名 (Single Source of Truth Param Hash)**:
  `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`（与生产正式基线完全一致，零漂移）；
- **策略基线**:
  `body=0.55, wick=0.38, hold=3h | sl=3.0%, be=1.5%(buf=0.200%), trail=1.5%, tp=8.0% | fee=0.000086 | mdd=10%, dl=5%, consec=6, cool=12h`。

---

## 二、新二进制隔离 Dry-Run 冒烟实测

复用工程标准测试 `test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths`，在严格隔离环境下执行冒烟验证：

### 2.1 隔离防护条件
1. **私有临时目录**: 使用隔离私有临时路径，真实业务数据库路径由环境变量重定向至假哨兵目录；
2. **假格式凭据**: 注入格式合法但完全虚构的测试凭据 (`HL_AGENT_PRIVATE_KEY="0x"+"1"*64`, `HL_MASTER_ADDRESS="0x"+"2"*40`)；
3. **外网阻断**: 注入无效代理 `HTTP_PROXY="http://127.0.0.1:1"`, `HTTPS_PROXY="http://127.0.0.1:1"` 物理切断网络；
4. **哨兵文件防篡改**: 预置 `trading_log.db`、`alpha_os.db`、`real_engine.lock` 并填充哨兵内容 `b"must not touch"`。

### 2.2 实测结果收据
- **执行命令**:
  ```bash
  /home/man_shan_ji/xnlh-venv/bin/python -m pytest quant/tests/test_system_audit_remaining.py -k test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths -v
  ```
- **测试收据**:
  `quant/tests/test_system_audit_remaining.py::test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths PASSED [100%]` (耗时 1.95s, 退出码 0)；
- **命中核验与行为断言**:
  - 进程返回值严格为 0；
  - 哨兵目录内 `trading_log.db`、`alpha_os.db`、`real_engine.lock` 字节内容 100% 未被触碰；
  - 进程内部安全重定向连接至私有临时库 `/tmp/xnlh-dry-run-*`；
  - 退出后私有临时目录已被干净自动销毁，零文件泄漏。

---

## 三、生产服务器只读取证现状

取证时刻：`2026-10-18 08:27:52 UTC`，WSL 侧通过只读 SSH 查询（无 sudo、无写入、未读取生产数据库与凭据）：

### 3.1 现役服务与进程基线
| 项目 | 实测状态 / 证据值 |
|---|---|
| **服务状态** | `active (running)` (退出码 0) |
| **现役 MainPID** | `2565941` |
| **连续重启计数 (NRestarts)** | `0` (运行稳定) |
| **激活时间戳** | `Sun 2026-10-18 04:25:15 UTC` (已平稳运行约 4 小时) |
| **运行进程 SHA (`/proc/2565941/exe`)** | `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2` |
| **现役磁盘 real SHA (`/opt/xnlh/bin/xnlh-real`)** | `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2` (7,882,968 字节) |
| **现役磁盘 ops SHA (`/opt/xnlh/bin/xnlh-ops`)** | `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14` (8,209,048 字节) |
| **双通道一致性** | 运行进程 SHA 与磁盘 real SHA 100% 吻合 |

### 3.2 运行心跳与调度窗口核查
- **心跳日志 (最新截取至 08:27:43 UTC)**:
  `2026-10-18 08:27:43 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
  （连续产生心跳，未见 panic、未见 ERROR、未见 Warning）；
- **调度冲突排查 (Crontab)**:
  - `*/5` 执行 ops heartbeat；
  - `30 *` 执行 ops doctor；
  - 部署操作须避开整点与半点整分钟，在心跳间隔期推进。
- **资金基线状态声明**:
  **未获本次生产数据库副本取证授权**；日志账面显示权益 $785.76 / 0 仓，但该值不作为生产数据库物理状态的已核验事实，真实数据库基线标记为**待部署会话授权后取证核验**。

---

## 四、部署执行与回滚全流程操作清单

> [!IMPORTANT]
> 以下步骤仅为预先固化的操作清单。**未经用户在当次会话下达明确授权指令（如“执行部署”），严禁执行任何写操作**。

### 4.1 阶段一：前置取证与同目录 Stage 准备（需授权）
1. **安全窗口核对**：检查远端无在途 doctor 或 run_daily 进程；
2. **停服前旧 SHA 硬断言**：
   ```bash
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   sha256sum /opt/xnlh/bin/xnlh-real | grep -q fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2
   sha256sum /proc/2565941/exe | grep -q fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2
   echo \"Pre-deploy baseline assertions PASS.\"
   "'
   ```
3. **建立独立备份目录并备份旧原件**：
   ```bash
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   BAK_DIR=\"/opt/xnlh/backup/deploy-stop03-20261018-426eaa7\"
   sudo mkdir -p \"\${BAK_DIR}\"
   sudo cp -p /opt/xnlh/bin/xnlh-real \"\${BAK_DIR}/xnlh-real.bak-fdac59eb\"
   sha256sum /opt/xnlh/bin/xnlh-real | sudo tee \"\${BAK_DIR}/manifest.sha256\"
   sudo sha256sum -c \"\${BAK_DIR}/manifest.sha256\"
   echo \"Backup created and verified.\"
   "'
   ```
4. **传输新文件并准备 Stage**：
   ```bash
   # 上传压缩包至远端专属临时目录
   ssh xnlh-aliyun "mkdir -p /tmp/xnlh-deploy-stop03-426eaa7"
   scp /mnt/d/XNLH/scratch/deploy-stop03-426eaa7/xnlh-real.gz xnlh-aliyun:/tmp/xnlh-deploy-stop03-426eaa7/
   # 远端两级哈希核验并 stage 到同目录
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   TMP_DIR=\"/tmp/xnlh-deploy-stop03-426eaa7\"
   echo \"95cc43d3df9feb15a9f03ea1f80b65c3dc57ae6f2d331aa4a6db905b0e84b5f4  \${TMP_DIR}/xnlh-real.gz\" | sha256sum -c -
   gzip -dc \"\${TMP_DIR}/xnlh-real.gz\" > \"\${TMP_DIR}/xnlh-real\"
   echo \"20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60  \${TMP_DIR}/xnlh-real\" | sha256sum -c -
   sudo install -o root -g root -m 755 \"\${TMP_DIR}/xnlh-real\" /opt/xnlh/bin/xnlh-real.stage-426eaa7
   echo \"20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60  /opt/xnlh/bin/xnlh-real.stage-426eaa7\" | sha256sum -c -
   echo \"Stage binary installed and verified.\"
   "'
   ```

### 4.2 阶段二：停服、原子替换与启动验证（需授权）
1. **停止旧服务**：
   ```bash
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   sudo systemctl stop xnlh-real
   IS_ACT=\$(systemctl is-active xnlh-real || true)
   PID_ACT=\$(systemctl show xnlh-real -p MainPID --value)
   [ \"\${IS_ACT}\" = \"inactive\" ] || { echo \"ERROR: Service still active: \${IS_ACT}\" >&2; exit 1; }
   [ \"\${PID_ACT}\" = \"0\" ] || { echo \"ERROR: MainPID not 0: \${PID_ACT}\" >&2; exit 1; }
   echo \"Service stopped cleanly, MainPID=0.\"
   "'
   ```
2. **原子替换二进制**：
   ```bash
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   sudo mv -T /opt/xnlh/bin/xnlh-real.stage-426eaa7 /opt/xnlh/bin/xnlh-real
   sha256sum /opt/xnlh/bin/xnlh-real | grep -q 20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60
   echo \"Atomic replacement completed and verified.\"
   "'
   ```
3. **启动新服务**：
   ```bash
   ssh xnlh-aliyun 'bash -euo pipefail -c "
   sudo systemctl start xnlh-real
   systemctl is-active xnlh-real
   NEW_PID=\$(systemctl show xnlh-real -p MainPID --value)
   [ \"\${NEW_PID}\" != \"0\" ] || { echo \"ERROR: New MainPID is 0\" >&2; exit 1; }
   PROC_SHA=\$(sha256sum \"/proc/\${NEW_PID}/exe\" | awk \"{print \\\$1}\")
   DISK_SHA=\$(sha256sum /opt/xnlh/bin/xnlh-real | awk \"{print \\\$1}\")
   [ \"\${PROC_SHA}\" = \"20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60\" ] || { echo \"ERROR: Proc SHA mismatch\" >&2; exit 1; }
   [ \"\${DISK_SHA}\" = \"20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60\" ] || { echo \"ERROR: Disk SHA mismatch\" >&2; exit 1; }
   echo \"Service active with PID=\${NEW_PID}, dual SHA verified.\"
   "'
   ```
4. **日志查验与清理**：
   - 查看最新日志 `tail -n 30 /opt/xnlh/data/logs/trading.log` 确认参数签名 `bd92ed9d...`、独占锁获取与正常心跳；
   - 清理远端临时目录 `ssh xnlh-aliyun "rm -rf /tmp/xnlh-deploy-stop03-426eaa7"`；
   - 确认 stage 文件已消费不存在。

### 4.3 应急回滚规程（严禁自动触发，仅在收到用户明确“执行回滚”授权后操作）
若启动失败、出现反复崩溃或二进制哈希异常：
```bash
ssh xnlh-aliyun 'bash -euo pipefail -c "
OLD_SHA=\"fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2\"
BAK_FILE=\"/opt/xnlh/backup/deploy-stop03-20261018-426eaa7/xnlh-real.bak-fdac59eb\"

# 1. 停止异常服务
sudo systemctl stop xnlh-real

# 2. 核验备份文件完整性
sha256sum \"\${BAK_FILE}\" | grep -q \"\${OLD_SHA}\"

# 3. 准备回滚 Stage
sudo install -m 755 -o root -g root \"\${BAK_FILE}\" /opt/xnlh/bin/xnlh-real.stage-rollback
sha256sum /opt/xnlh/bin/xnlh-real.stage-rollback | grep -q \"\${OLD_SHA}\"

# 4. 原子恢复
sudo mv -T /opt/xnlh/bin/xnlh-real.stage-rollback /opt/xnlh/bin/xnlh-real
sha256sum /opt/xnlh/bin/xnlh-real | grep -q \"\${OLD_SHA}\"

# 5. 启动旧服务并验证
sudo systemctl start xnlh-real
systemctl is-active xnlh-real
ROLL_PID=\$(systemctl show xnlh-real -p MainPID --value)
sha256sum \"/proc/\${ROLL_PID}/exe\" | grep -q \"\${OLD_SHA}\"
echo \"Rollback completed successfully. Restored PID=\${ROLL_PID}\"
"'
```

---

## 五、边界声明

1. **未执行部署、未连生产写操作**：生产服务器 `xnlh-real` 仍为 PID 2565941，SHA `fdac59eb...`，零改动；
2. **未合入 main 分支**：当前工作位于独立分支 `agy/T-DEP-20261018-STOP03-preflight`；
3. **未读取生产数据库**：数据库基线核验留待正式部署会话中取得明确授权后执行；
4. **策略与模型参数完全冻结**：参数签名严格对齐 `bd92ed9d...`。
