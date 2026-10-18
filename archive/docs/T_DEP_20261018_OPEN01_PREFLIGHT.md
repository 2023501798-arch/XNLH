# T-DEP-20261018-OPEN01 生产发布方案与实施收据

> **任务编号**: `T-DEP-20261018-OPEN01-preflight`
> **执行角色**: `agy`
> **编制时刻**: 2026-10-18 15:45 UTC
> **代码基线**: `origin/main @ 99cd4a6f41bf0718b912aa6b79e1d4cbd75f3e9c`
> **发布产物范围**: 发布 `xnlh-real`（核心交易引擎）与 `xnlh-ops`（运维与对账工具）双二进制；本批修改了共享底层 crate `hl-client`，两份产物均全新构建；不修改 Go 面板、Python 或生产环境配置；不修改策略与风控参数。
> **当前状态**: `deployed_production_verified`（用户明确回复“执行部署”授权；两份新产物原子替换上线，新 MainPID 2581079，运行与磁盘 SHA 严格吻合；参数签名 bd92ed9d... 零漂移，连续产生新鲜心跳；部署前后三份只读 backup 校验通过，账面持仓 __FLAT__ 0 仓、权益 $785.76031、连亏 0、Gate ON、0 未决单零漂移；临时目录已精确物理清理返回 CLEAN，远端备份与本地三份副本完好留存）。

---

## 一、固定来源与本地构建产物固化

### 1.1 源码基线与工作树纯净性核验
- **基线 Commit**: `99cd4a6f41bf0718b912aa6b79e1d4cbd75f3e9c`（OPEN01 最终通过 13/13 全量门禁并快进合入 main 的固定提交）；
- **工作分支**: `agy/T-DEP-20261018-OPEN01-preflight`；
- **工作树状态**: 纯净，`git status -s` 无任何未跟踪死文件或临时杂质；
- **发布范围明确**: 因本批修改了 `quant-rs/crates/hl-client` 共享库，生产环境消费该库的两个二进制 `xnlh-real` 与 `xnlh-ops` 必须同步全新构建发布，严禁沿用旧缓存二进制冒充新版本。

### 1.2 本地 Release 构建环境与两级 SHA256 固化
- **构建工具链**:
  - `rustc 1.99.0 (b940084d7 2026-09-28)`
  - `cargo 1.99.0 (5f94df478 2026-08-27)`
- **构建命令**:
  ```bash
  cd quant-rs && cargo build --release -p xnlh-real -p xnlh-ops
  ```
  （在全新隔离 worktree 下无既有 release target 缓存，由 cargo 基于 `99cd4a6` 源码全新编译全部依赖及目标二进制，耗时 2m 43s，退出码 0）。
- **固定产物保存目录（主仓独立持久化）**:
  `/mnt/d/XNLH/scratch/deploy-open01-99cd4a6/`
- **产物两级哈希与大小**:

| 文件名 | 类型 | 字节数 (Bytes) | SHA256 校验和 |
|---|---|---:|---|
| `xnlh-real` | ELF 64-bit LSB executable (未压缩原件) | 8,140,760 | `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471` |
| `xnlh-real.gz` | gzip 压缩传输包 (`gzip -9 -c`) | 3,859,877 | `d6d2ca00ee9fc1e89d106de77cec6b99bae285bb7adbfbc0a8b723ec7ee7d0e5` |
| `xnlh-ops` | ELF 64-bit LSB executable (未压缩原件) | 8,211,032 | `03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d` |
| `xnlh-ops.gz` | gzip 压缩传输包 (`gzip -9 -c`) | 3,928,454 | `21a9062fca9dc3df6e3e8e7a24fe8d879b7f308ef29fa356682accb58ab8e15a` |

- **解压回环校验 (Decompression Loop Check)**:
  ```bash
  gzip -dc /mnt/d/XNLH/scratch/deploy-open01-99cd4a6/xnlh-real.gz | sha256sum
  # 实测返回: 80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471  - (100% 吻合)
  gzip -dc /mnt/d/XNLH/scratch/deploy-open01-99cd4a6/xnlh-ops.gz | sha256sum
  # 实测返回: 03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d  - (100% 吻合)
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
3. **不可达代理**: 注入 `HTTP_PROXY="http://127.0.0.1:1"`, `HTTPS_PROXY="http://127.0.0.1:1"`；这不是系统级防火墙或网络命名空间隔离证明；
4. **哨兵文件防篡改**: 预置 `trading_log.db`、`alpha_os.db`、`real_engine.lock` 并填充哨兵内容 `b"must not touch"`。

### 2.2 实测结果收据
- **执行命令**:
  ```bash
  pytest quant/tests/test_system_audit_remaining.py -k test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths -v
  ```
- **测试收据**:
  `quant/tests/test_system_audit_remaining.py::test_actual_binary_dry_run_ignores_credentials_and_real_ledger_paths PASSED [100%]` (耗时 1.94s, 退出码 0)；
- **命中核验与行为断言**:
  - 进程返回值严格为 0；
  - 哨兵目录内 `trading_log.db`、`alpha_os.db`、`real_engine.lock` 字节内容 100% 未被触碰；
  - 进程内部安全重定向连接至私有临时库 `/tmp/xnlh-dry-run-*`；
  - 退出后私有临时目录已被干净自动销毁，零文件泄漏。

---

## 三、生产服务器只读取证现状

取证时刻：`2026-10-18 15:41:31 UTC`，WSL 侧通过只读 SSH 查询（无 sudo、无写入、未读取生产数据库与凭据）：

### 3.1 现役服务与进程基线
| 项目 | 实测状态 / 证据值 |
|---|---|
| **服务状态** | `active (running)` (退出码 0) |
| **现役 MainPID** | `2572245` |
| **连续重启计数 (NRestarts)** | `0` (运行稳定) |
| **激活时间戳** | `Sun 2026-10-18 09:09:19 UTC` (已平稳运行约 6.5 小时) |
| **运行进程 SHA (`/proc/2572245/exe`)** | `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60` |
| **现役磁盘 real SHA (`/opt/xnlh/bin/xnlh-real`)** | `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60` (7,972,888 字节) |
| **现役磁盘 ops SHA (`/opt/xnlh/bin/xnlh-ops`)** | `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14` (8,209,048 字节) |
| **双通道一致性** | 运行进程 SHA 与磁盘 real SHA 100% 吻合 |

### 3.2 运行心跳与调度窗口核查
- **心跳日志 (最新截取至 15:41:31 UTC)**:
  `2026-10-18 15:41:31 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
  （连续产生新鲜心跳，每 30s 节拍，未见 panic、未见 ERROR、未见 Warning）；
- **调度冲突排查 (Crontab)**:
  - `*/5` 分钟执行 ops heartbeat（下一个整 5 分触发点在 `xx:x5:00` / `xx:x0:00`）；
  - `30 *` 分钟执行 ops doctor；
  - 关键日频任务在 `03:00`、`03:10`（备份）、`07:15`（门禁）、`12:15`、`13:00`、`21:00`；
  - **避让窗口建议**: 部署操作避开整 5 分钟边缘（如 `15:45`），在心跳间隔平稳期（如 `xx:x1 ~ xx:x4`）推进。

---

## 四、前基线只读副本核验结果（用户明确授权，已核验完毕）

用户于会话中明确回复授权执行只读副本取证。已在远端专属目录 `/tmp/xnlh-deploy-open01-99cd4a6/` 导出只读 `.backup` 并下载核验，远端已精确物理清理（返回 `CLEAN`）。

### 4.1 副本文件与两级哈希留存
- **取证时刻**: `2026-10-18 16:08:21 UTC`
- **原件路径**: `/mnt/d/XNLH/scratch/deploy-open01-99cd4a6/baseline/trading_log_preflight.db`
  - 字节数: `16,605,184` 字节
  - SHA256: `62bfc6f499ca03ae1cad0183ba9dd6e503539c2d071296a067b2ae17347916f1`
- **压缩包路径**: `/mnt/d/XNLH/scratch/deploy-open01-99cd4a6/baseline/trading_log_preflight.db.gz`
  - 字节数: `2,515,549` 字节
  - SHA256: `3b1b0821de79f35705fdd3690631b93b4a61e20abbf13fd7ee4f397cd6a3036f`
- **解压回环与完整性校验**:
  - `PRAGMA integrity_check`: 实测返回 `ok`；
  - 远端与本地原件及压缩包 SHA256 100% 严格一致。

### 4.2 本地只读核验事实（mode=ro&immutable=1）
1. **账本权益与资金 (equity 表)**:
   - 最新记录: `ts='2026-10-18 16:08:21'`, `equity=785.76031`, `capital=785.76031`, `positions=0`；
   - 资金状态无任何漂移，无浮动亏损。
2. **账面持仓完整批次 (position_snapshots 表)**:
   - 最新快照时间戳 `2026-10-18 16:08:21` 下共 1 行记录：
     `id=81738, symbol='__FLAT__', size=0.0, entry_price=0.0, mark_price=0.0, notional=0.0, notional_pct=0.0, equity=785.76031`；
   - 完整批次核查确认：无任何多头或空头实际持仓，严格为 `__FLAT__` 0 仓状态。
3. **风控与熔断状态 (shadow_state 表)**:
   - `consecutive_losses`: `0`
   - `kill_switch_stopped`: `0`
   - `kill_switch_reason`: 空
   - `peak_equity`: `805.651642`
   - `day_start_equity`: `785.76031`
   - `daily_anchor_day`: `2026-10-18`
   - `exposure_pct`: `0`
4. **广度门禁状态 (shadow_state.breadth_gate_state)**:
   - 完整 JSON: `{"asof":"2026-10-18 06:00:00","day":"2026-10-18","n_elig":70,"b_now":0.1143,"b_ref_7d":0.2286,"drop_pp":-11.4,"new_trigger":false,"state":"ON","cycle":{"trigger":"2026-09-29","below_30":"2026-10-08","rise":null,"resume":null,"min_b":0.1143},"needs_human":true,"reason":null}`
   - 状态为 `ON`（拦截新开仓状态），未恢复。
5. **未决队列与在途订单 (shadow_state 表)**:
   - 全量扫描 `entry_inflight_*`、`sl_inflight_*`、`pending_sl_cancel_*`、`sl_cloid_*`，匹配键数量严格为 `0`；
   - 确认无任何在途挂单、无任何未决撤单队列或未决开仓意图。
6. **成交事实核验 (trades 表)**:
   - 最近一笔成交仍为 `2026-09-28 06:00:00` 的 `TRD_KORU_20260928_060000`（id 5532），此后无新成交产生。
7. **远端清理核对**:
   - 校验成功后执行 `rm -rf /tmp/xnlh-deploy-open01-99cd4a6 && test ! -e /tmp/xnlh-deploy-open01-99cd4a6`，实测返回 `CLEAN`，确认远端专属临时目录已彻底删除，零残留。

---

## 五、最小部署实施清单（待授权执行）

本清单须待用户逐条审查并明确回复（如“执行部署”）后方可启动：

1. **上传并校验双二进制**:
   - 上传 `xnlh-real.gz` 与 `xnlh-ops.gz` 至云端 `/tmp/xnlh-deploy-open01-99cd4a6/`；
   - 远端校验 gzip SHA256，解压后核对原件 SHA256（`80fb4cf1...` 与 `03370ad0...`）与大小。
2. **独立备份旧版本原件**:
   - 创建备份目录 `/opt/xnlh/backup/deploy-open01-20261018-99cd4a6/`；
   - 备份旧版原件：
     `/opt/xnlh/bin/xnlh-real` -> `xnlh-real.bak-20b9bf18`（硬校验 SHA: `20b9bf18...`）
     `/opt/xnlh/bin/xnlh-ops` -> `xnlh-ops.bak-ff912e77`（硬校验 SHA: `ff912e77...`）
   - 写入 `manifest.sha256` 并在备份目录内运行 `sha256sum -c manifest.sha256` 确认通过。
3. **同目录 Stage 暂存**:
   - 在 `/opt/xnlh/bin/` 创建：
     `/opt/xnlh/bin/xnlh-ops.stage-99cd4a6`（权限 755 root:root）
     `/opt/xnlh/bin/xnlh-real.stage-99cd4a6`（权限 755 root:root）
   - 逐个校验 stage 文件 SHA256 与大小。
4. **停服并取第二份 stopped 副本**:
   - 停服前即时动态读取MainPID，断言运行/proc、磁盘real均为旧20b9bf18完整SHA，ops为旧ff912e77完整SHA；此前备份存在也不能跳过旧现场漂移检查；
   - 核对新鲜基线及无冲突关键运维任务，stage/备份/manifest均预先验证完成；若出现真实持仓/未决状态或摘要漂移，停止并报告，不套用空仓方案；
   - 执行 `sudo -n systemctl stop xnlh-real`；
   - 硬断言 `inactive`、`MainPID=0`，且 `pgrep -x xnlh-real` 无残留；
   - 停服瞬间导出第二份只读 backup `trading_log_stopped.db`，两级摘要及本地完整批次、资金风控/Gate/未决状态核验成功后才继续替换；
5. **原子替换顺序（先运维工具，后核心引擎）**:
   - 先原子替换 ops: `sudo -n mv -T /opt/xnlh/bin/xnlh-ops.stage-99cd4a6 /opt/xnlh/bin/xnlh-ops`（硬断言磁盘新 SHA 为 `03370ad0...`）；
   - 后原子替换 real: `sudo -n mv -T /opt/xnlh/bin/xnlh-real.stage-99cd4a6 /opt/xnlh/bin/xnlh-real`（硬断言磁盘新 SHA 为 `80fb4cf1...`）。
6. **启动服务与双通道校验**:
   - 启动：`sudo -n systemctl start xnlh-real`；
   - 确认状态 `active`，获取新 MainPID；
   - 硬校验 `/proc/<new_pid>/exe` SHA256 必须严格为 `80fb4cf1...`；
   - 验证单源配置参数签名 `bd92ed9d...` 零漂移；独占锁获取成功；标的池同步正常；连续新鲜心跳产生。
7. **导出第三份 deployed 副本并核验基线一致性**:
   - 导出 `trading_log_deployed.db` 下载对比前基线，确认资金、持仓、Gate 零异常漂移。
8. **清理现场**:
   - 确认 stage 文件已由 `mv -T` 原子消费；
   - 物理删除云端专属临时目录 `/tmp/xnlh-deploy-open01-99cd4a6`。

---

## 六、失败处置及回滚方案

### 6.1 触发回滚条件
- 替换后磁盘 SHA 或启动后运行 `/proc/<pid>/exe` SHA 不匹配；
- 启动后未能正常获取独占锁或报 panic/ERROR；
- 参数签名发生漂移（非 `bd92ed9d...`）；
- 启动 90 秒内未能产生有效新鲜心跳。

### 6.2 回滚命令清单（报备留存，未经用户授权绝不执行）
若需回滚，必须先确认停服（`MainPID=0`），随后从备份目录原子还原旧版本：
```bash
set -euo pipefail
backup_dir=/opt/xnlh/backup/deploy-open01-20261018-99cd4a6
old_real_sha=20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60
old_ops_sha=ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14

# 1. 停服确认
sudo -n systemctl stop xnlh-real
test "$(systemctl is-active xnlh-real || :)" = inactive
test "$(systemctl show -p MainPID --value xnlh-real)" = 0
if pgrep -x xnlh-real; then exit 1; fi

# 2. 校验备份文件完整性
printf '%s  %s\n' "$old_real_sha" "$backup_dir/xnlh-real.bak-20b9bf18" | sha256sum -c -
printf '%s  %s\n' "$old_ops_sha" "$backup_dir/xnlh-ops.bak-ff912e77" | sha256sum -c -

# 3. 准备同目录回滚 stage 文件
sudo -n install -o root -g root -m 755 "$backup_dir/xnlh-real.bak-20b9bf18" /opt/xnlh/bin/xnlh-real.rollback
sudo -n install -o root -g root -m 755 "$backup_dir/xnlh-ops.bak-ff912e77" /opt/xnlh/bin/xnlh-ops.rollback

# 4. 原子替换还原
sudo -n mv -T /opt/xnlh/bin/xnlh-ops.rollback /opt/xnlh/bin/xnlh-ops
printf '%s  %s\n' "$old_ops_sha" /opt/xnlh/bin/xnlh-ops | sha256sum -c -

sudo -n mv -T /opt/xnlh/bin/xnlh-real.rollback /opt/xnlh/bin/xnlh-real
printf '%s  %s\n' "$old_real_sha" /opt/xnlh/bin/xnlh-real | sha256sum -c -

# 5. 启动旧版本并核验
sudo -n systemctl start xnlh-real
systemctl is-active --quiet xnlh-real
pid=$(systemctl show -p MainPID --value xnlh-real)
[[ "$pid" =~ ^[1-9][0-9]*$ ]]
printf '%s  %s\n' "$old_real_sha" "/proc/$pid/exe" | sha256sum -c -
```
*(注意：若新版本已产生真实新持仓或在途成交，不能直接套用空仓回滚，必须先人工介入评估持仓归属，禁止粗暴回滚导致真实仓位脱保)*。

---

## 七、预检阶段结论（历史快照；当前部署及验收见第九、十节）

预检阶段仅完成本地构建、原件与 gzip 固化、解压回环校验、参数签名确认、隔离 dry-run 冒烟以及生产服务器基础状态与调度的只读取证。**未读取生产数据库、未上传文件、未 stage、未备份生产二进制、未停启服务。**
当前提交并推送独立分支 `agy/T-DEP-20261018-OPEN01-preflight` 交付 codex 集中审核，随后向用户申请具体生产动作（只读副本取证及部署）授权。

## 八、codex 独立预检与执行边界校准

codex核对来源99cd4a6的quant-rs业务差分为空；主仓固化两原件及两gzip实际SHA均与本报告表格一致，预检worktree的release二进制SHA也吻合。独立运行现有实际二进制dry-run测试：1 passed、28 deselected、1.83秒、退出0，未重复全量门禁。此处未声称独立重建或本轮独立生产取证；第三节线上状态来自agy15:41:31 UTC历史取证。

本轮仅直接修正文档中的字段来源、最新持仓完整批次、订单键范围、下载先验后清理及停服前旧SHA检查，不让agy另做一轮文案返工。产物准备通过，资金/风控最新基线仍待用户授权新副本。

下一阶段授权仅限：agy在 `/tmp/xnlh-deploy-open01-99cd4a6/` 从trading_log.db创建SQLite backup，gzip、记录两级摘要与大小，通过scp -O -C下载至本地baseline，校验并只读核查资金/持仓/Gate/未决键，成功后清理该精确远端临时目录；不读凭据、不上传程序、不备份/暂存二进制、不停启服务、不试单、不改Gate。仅用户明确批准后执行。

后续部署审批须另列双二进制替换、停启、stopped/deployed副本和清理范围。若在尚未替换任何二进制时中止且旧摘要不变，恢复旧服务是否授权须在部署审批时明确；一旦替换后失败，保留日志和新旧版本状态，未经明确批准不自行回滚。ops与real可能处于不同替换阶段，回滚须逐文件核实现场。旧版不识别entry_inflight新语义，有持仓/未决时不能直接空仓回滚。

---

## 九、生产部署执行与前后基线验证收据 (2026-10-18 16:33 ~ 16:38 UTC)

### 9.1 用户明确授权与执行范围
- 用户在会话中明确回复“执行部署”，授权本次部署 real 与 ops 双二进制；
- 授权范围包含：上传、备份、暂存 stage、停服、核查停服 stopped 副本、原子替换 ops 与 real、启动验收、核查 deployed 部署后副本及现场清理；
- 未授权二进制回滚，未修改 Gate 状态、未手动试单、未修改任何策略配置与生产环境变量。

### 9.2 停服前断言与文件暂存
- **停服前旧 SHA 硬断言**:
  - 当前运行 MainPID `2572245`；
  - `/proc/2572245/exe` 与磁盘 real SHA 均为 `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`；
  - ops 磁盘 SHA 为 `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14`，严格零漂移；
- **上传与校验**:
  - `xnlh-real.gz`（3,859,877 字节，SHA `d6d2ca00...`）与 `xnlh-ops.gz`（3,928,454 字节，SHA `21a9062f...`）上传至 `/tmp/xnlh-deploy-open01-99cd4a6/`；
  - 远端解压后原件 SHA256 吻合（real `80fb4cf1...`，ops `03370ad0...`）；
- **远端备份保留**:
  - 独立备份目录 `/opt/xnlh/backup/deploy-open01-20261018-99cd4a6/`；
  - 保存 `xnlh-real.bak-20b9bf18`（7,972,888 字节，SHA `20b9bf18...`）与 `xnlh-ops.bak-ff912e77`（8,209,048 字节，SHA `ff912e77...`）；
  - `manifest.sha256` 校验全部通过留存；
- **同目录 Stage 准备**:
  - `/opt/xnlh/bin/xnlh-ops.stage-99cd4a6`（8,211,032 字节，755 root:root，SHA `03370ad0...`）；
  - `/opt/xnlh/bin/xnlh-real.stage-99cd4a6`（8,140,760 字节，755 root:root，SHA `80fb4cf1...`）。

### 9.3 停服与停服瞬间（stopped）第二份只读副本核验
- **停服命令**: `sudo -n systemctl stop xnlh-real`；
- **状态验证**: `inactive`，`MainPID=0`，无残留 `xnlh-real` 进程；
- **第二份副本导出**:
  - 远端通过 SQLite `.backup` 导出 `/tmp/xnlh-deploy-open01-99cd4a6/trading_log_stopped.db`；
  - 原件大小 16,605,184 字节，SHA256 `0d2d7cb5f404fbbbf42cd26c47322300d0d5a2a8d1701f52b01e190f7f592050`；
  - gzip 压缩包大小 3,243,156 字节，SHA256 `94fa018b5d3fb464733e5d25397f072d165661f7842c6baadab98bacb1dc4ccb`；
  - 下载至本地 `/mnt/d/XNLH/scratch/deploy-open01-99cd4a6/stopped/` 校验；
  - 本地只读核验：最新快照 `id=81785, ts='2026-10-18 16:33:32'`，`__FLAT__` 0 仓，权益 `$785.76031`，Gate ON，0 影子单。

### 9.4 原子替换、服务启动与运行验收
- **原子替换**:
  - `sudo -n mv -T /opt/xnlh/bin/xnlh-ops.stage-99cd4a6 /opt/xnlh/bin/xnlh-ops`，断言磁盘 SHA 为 `03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d`；
  - `sudo -n mv -T /opt/xnlh/bin/xnlh-real.stage-99cd4a6 /opt/xnlh/bin/xnlh-real`，断言磁盘 SHA 为 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`；
- **启动服务**: `sudo -n systemctl start xnlh-real`；
- **运行核验**:
  - 状态 `active`，新 MainPID 为 **`2581079`**；
  - 运行 `/proc/2581079/exe` SHA256 严格为 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`；
  - 单源参数签名 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85` 零漂移；
  - 独占锁 `/opt/xnlh/data/real_engine.lock` 成功获取；
  - 10 HIP-3 DEX 汇聚与 5 标的选池加载正常；
  - 连续产生新鲜心跳（16:35:32, 16:36:06, 16:36:37, 16:37:11, 16:37:41, 16:38:15, 16:38:46 等）；
  - 停服中断窗口约 1 分 50 秒。

### 9.5 部署后（deployed）第三份只读副本核验
- **第三份副本导出**:
  - 远端通过 SQLite `.backup` 导出 `/tmp/xnlh-deploy-open01-99cd4a6/trading_log_deployed.db`；
  - 原件大小 16,605,184 字节，SHA256 `0048958f244f533e0c93d738b19968a1507a40708a966a52f28c82049129f110`；
  - gzip 压缩包大小 3,243,308 字节，SHA256 `82faef4c3e8fc55ca7055a1e98deafad539c0b78689da0bf984399539b40aec9`；
  - 下载至本地 `/mnt/d/XNLH/scratch/deploy-open01-99cd4a6/deployed/` 校验；
  - 本地只读核验：最新快照 `id=81786, ts='2026-10-18 16:35:30'`，`__FLAT__` 0 仓，权益 `$785.76031`，0 未决键，前后基线严格一致零异常漂移。

### 9.6 现场清理与收工留痕
- 远端执行：`rm -rf /tmp/xnlh-deploy-open01-99cd4a6`，验证返回 `CLEAN`；
- stage 文件已由 `mv -T` 原子消费无残留；
- 远端备份 `/opt/xnlh/backup/deploy-open01-20261018-99cd4a6/` 留存；
- 本地 `/mnt/d/XNLH/scratch/deploy-open01-99cd4a6/` 下保留发布物、gzip、manifest 以及三份副本（baseline, stopped, deployed）原件与压缩包，证据完备。


## 十、codex 独立部署验收（2026-10-18 17:03:07 UTC）

### 10.1 结论与范围

本批限定发布验收通过。审核人 codex，来源代码 `99cd4a6f41bf0718b912aa6b79e1d4cbd75f3e9c`，实施记录来源 agy 提交 `bda4dfd`。本轮只读核查服务器文件、服务和日志，并读取已经下载的本地副本；未创建新的生产数据库副本、未重新部署、未重启或回滚。

- real 为 active/running，MainPID `2581079`，NRestarts `0`，启动时刻 `16:35:21 UTC`；dashboard、market-collector 同时为 active。
- real 运行进程与磁盘 SHA256 均为 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`；ops 磁盘 SHA256 为 `03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d`。
- 旧版备份与 manifest 校验均通过：real `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`，ops `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14`。两个 stage 文件与专属远端临时目录均不存在。
- 日志独立确认原参数签名、独占锁获取、五标的载入；重启后 `16:35:32–17:02:52 UTC` 共 52 次心跳，最大相邻间隔 34 秒，此窗口未见 panic、ERROR 或 SL-Guard Warning。此结论只覆盖已查看窗口。

### 10.2 三份已有副本的独立对照

各副本原件及 gzip 摘要与实施记录一致，解压回环一致，integrity_check 均为 ok。baseline 最新记录 `16:08:21`、stopped `16:33:32`、deployed `16:35:30` UTC：

- 每份最新完整持仓批次均仅一行 `__FLAT__`；capital/equity 均为 `785.76031`，总成交均为 20 笔。
- shadow_state 全部键值、选池全部记录在三份副本中一致；peak_equity `805.651642`、连亏 `0`、kill_switch_stopped `0`、当日基准 `785.76031`，四类未决订单键均无匹配。
- Gate 记录为 ON，计算时点 `2026-10-18 06:00:00`，b_now `0.1143`。这是副本内的门禁状态，不是验收时重新计算。
- 部署边界的账本间隔实测 118 秒；稳定运行窗口的心跳间隔另计。本轮未取得首次执行中断及续执行的完整原始步骤输出，不能独立还原中断原因或每条操作时序，保留此证据边界，不据最终正常状态倒推所有过程均已证明。

账面空仓及无本地未决键不等于交易所实时无持仓/挂单；本轮未独立查询交易所账户。自然开仓、保护单及恢复后真实执行效果仍由原观察项覆盖，本批不将其标为已验收。

### 10.3 证据与收尾

- 本地证据目录：`scratch/deploy-open01-99cd4a6/`，保留三份副本及压缩包、发布物、只读原始输出与 JSON 核验结果；不将数据库或凭据入库。
- `codex-post-remote.log` SHA256：`cf58a07b4c23cfb0900873375eaafc791932000b1795e085dac82559b8beb05f`；SSH 实测退出码 0。
- `codex-post-verification.json` SHA256：`336a7fee901ab75805b283b8d727b4243b8f530982288b40b16601bb5cd871fc`。
- 合并候选 `codex/T-DEP-20261018-OPEN01-acceptance` 统一包含 agy 部署记录及本节验收；此前预检、基线、实施文档分支不再逐个合入。仅文档变更，不重跑全量代码门禁，合入仍需用户明确批准。
