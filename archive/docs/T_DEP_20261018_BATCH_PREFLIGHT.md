# T-DEP-20261018-BATCH 统一发布预检与执行方案

本清单整合 codex 复核框架与 agy 现场实测证据。
阶段一生产数据库前置取证已由用户明确授权并执行完毕，阶段二部署与回滚待用户单独明确授权。

## 1. 固定来源与发布范围

源码：`17dd3c40406061e4e66e036eb54fd05182292190`。
相对已验收业务版本 `0473e81` 仅 GEMINI.md 一行变化，业务代码无差分。
复用既有业务验收及全量门禁记录；本次文档修订不重复跑全量门禁。
本批仅发布 Rust 的 xnlh-real 与 xnlh-ops，不上传 Go、Python、配置或数据库。
所查生产服务、bin 清单与 crontab 未见 Go 调用；不据此断言整机不存在 Go 程序。本批不上传 Go。

## 2. 本地发布物（codex 独立复核）

固定保存目录：`/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/`。
以下文件是待发布产物，保留至发布结束；不是遗留排查脚本。

| 文件 | 字节数 | SHA256 |
|---|---:|---|
| xnlh-real | 7882968 | fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2 |
| xnlh-ops | 8209048 | ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14 |
| xnlh-real.gz | 3775004 | 9aa35bc8aa973a2c5fe5a12f55c45721549055a8a2d16185cb7e4b103bc02fc7 |
| xnlh-ops.gz | 3944350 | 6437a35c862c827b75d454faab57c852268110aa51932bbfe4a9de12c995abd4 |

本地 xnlh-real --help 实测输出参数签名：
`bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`。

## 3. 现场只读取证证据（服务与进程）

下述为 2026-10-18 03:50 UTC 至 04:08 UTC 只读取证结果：

| 项目 | 当时观察 |
|---|---|
| xnlh-real | active/running，MainPID 2548010，启动 2026-10-17 04:52 UTC |
| 旧 real 磁盘及运行摘要 | 123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 |
| 旧 real 字节数 | 7881848 |
| 旧 ops 磁盘摘要 | 4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 |
| 旧 ops 字节数 | 8186712 |
| real 执行路径 / 工作目录 | /opt/xnlh/bin/xnlh-real / /opt/xnlh |
| 服务环境所见 | XNLH_DATA_DIR=/opt/xnlh/data；ALLOW_SHORT=1 |
| 日志窗口 | 近 30 周期未见 panic / ERROR / Warning，最新心跳稳定 |
| dashboard | active，本批不重启 |

## 4. 阶段一：前置数据库副本取证结果（已获授权并执行）

用户于会话中明确授权执行阶段一数据库副本取证。执行凭据与实测结果如下：

### 4.1 副本传输与两级哈希核验
1. 远端专属目录：`/tmp/xnlh-deploy-20261018-batch-17dd3c4/`。
2. 备份方法：Python 调用 SQLite backup API，源数据库以 URI `file:/opt/xnlh/data/trading_log.db?mode=ro` 连接，向临时目录写入 `trading_log.db`。未对源库执行业务写 SQL；不宣称读取完全没有锁或 I/O 影响。
3. 压缩与下载：远端 `gzip -c` 压缩后经 SCP 下载至本地 `/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/baseline/`。
4. 两级哈希与大小比对：
   - 原始副本（解压层）：16,605,184 字节，SHA256: `0af4745637c6ee0eb7be0fd44ed5b38f2e928a7534237a48530e6e299327378b`（远端与本地完全一致）。
   - 压缩包（传输层）：2,870,186 字节，SHA256: `eee6e95120a00f07514c60590a01ad4c8f61cdc9153943bc3d5880904b4f085f`（远端与本地完全一致）。
5. 远端清理：下载校验成功后，立即执行 `rm -rf /tmp/xnlh-deploy-20261018-batch-17dd3c4`，经验证远端专属临时目录已注销，现场零残留。本地副本保留供部署报批。

### 4.2 本地只读核验实测基线（基于 2026-10-18 04:07:19 UTC 账本快照）

| 检查维度 | 字段 / 表名 | 实测值 | 说明与来源 |
|---|---|---|---|
| 实际 Schema | sqlite_master | 10 个表：`equity`, `event_log`, `event_log_archive`, `pool_symbols`, `position_snapshots`, `shadow_state`, `signal_context`, `signals`, `sqlite_sequence`, `trades` | 证实无 `positions` 表，持仓快照表实为 `position_snapshots` |
| 持仓快照 | position_snapshots | id=80397, ts=`2026-10-18 04:07:19`, symbol=`__FLAT__`, size=0.0, notional=0.0 | 最新快照为 `__FLAT__` 语义，账面无活跃持仓 |
| 账面资金与持仓 | equity | ts=`2026-10-18 04:07:19`, equity=785.76031, capital=785.76031, positions=0 | positions 严格为 0，与 `__FLAT__` 吻合 |
| 资金状态 | shadow_state: capital | 785.76031 | 与 equity 表一致 |
| 权益状态 | shadow_state: day_start_equity | 785.76031 | 今日初锚点权益 |
| 日初日期锚点 | shadow_state: daily_anchor_day | 2026-10-18 | 当日锚点日期 |
| 历史峰值权益 | shadow_state: peak_equity | 805.651642 | 历史全量记录中 MAX(equity)=808.861455，当前持久化水位为 805.651642 |
| 连亏计数 | shadow_state: consecutive_losses | 0 | 连亏计数为 0 |
| 熔断状态 | shadow_state: kill_switch_stopped | 0 | 未熔断，正常交易状态 |
| 熔断原因 | shadow_state: kill_switch_reason | 空 | 无熔断触发 |
| 敞口百分比 | shadow_state: exposure_pct | 0 | 0% 敞口 |
| 心跳节拍 | equity: ts 序列 | 04:07:19, 04:06:46, 04:06:16, 04:05:43, 04:05:10 | 心跳间隔稳定在 30~33 秒 |
| 广度 Gate 状态 | shadow_state: breadth_gate_state | `{"asof":"2026-10-17 06:00:00","day":"2026-10-17","n_elig":70,"b_now":0.1286,"b_ref_7d":0.3143,"drop_pp":-18.6,"new_trigger":false,"state":"ON","cycle":{"trigger":"2026-09-29","below_30":"2026-10-08","rise":null,"resume":null,"min_b":0.1143},"needs_human":true,"reason":null}` | Gate 状态为 ON（关门防御中，拦截新开仓），needs_human=true，cycle 始于 2026-09-29 |
| 选池配置 | pool_symbols | CRWV, GME, HIMS, SAMSUNG, SOXL | 5 标的，权重各 0.2，updated_at=`2026-10-13 12:17:40` |
| 最新交易记录 | trades | 最近一次成交为 2026-09-28 06:00:00 KORU 平仓 (`TRD_KORU_20260928_060000`) | 此后 Gate 持续为 ON，无新成交 |
| 最新信号 | signals | 2026-10-18T04:00:01 5 标的均为 FLAT，score 0.0 | 正常空仓信号 |
| 止损影子记录 | shadow_state | last_signal_hour_{ARM,KORU,MRVL,NBIS,SAMSUNG,SNDK} | 无当前活动止损影子 |

### 4.3 边界说明与现场未知项
1. **账面与现场隔离**：上述基线为生产 SQLite 账面事实。由于本次只读取证范围严格受限（禁止读取 `.env` 和私钥凭据），未连接交易所接口；**交易所实时挂单、远端保护单及实时持仓保持未知**，不假定等同于账面 `__FLAT__`。
2. **凭据安全**：取证过程零凭据读取，未接触私钥，未执行 `sudo`，未写入生产业务表。

## 5. 阶段二：部署执行方案与硬断言（待用户单独明确授权）

本阶段涉及生产写入与服务停启，当前保持**未执行**。用户明确授权后，按以下严格顺序和命令执行：

### 5.1 部署前硬断言与调度避让
1. 检查 `run_daily` 与 `xnlh-ops` 调度，避开整点/30分可能执行的写库或 Gate 任务。
2. 停服前再次抓取 MainPID，并硬断言当前运行与磁盘 SHA 零漂移：
   - real 磁盘与运行 SHA 必须仍为 `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`
   - ops 磁盘 SHA 必须仍为 `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`
   - 若出现任何不一致，立即中止。

### 5.2 上传、暂存与备份命令
1. 上传本地固定包至专属远端目录 `/tmp/xnlh-deploy-20261018-batch-17dd3c4/`：
   ```bash
   scp -O -C /mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/xnlh-real.gz xnlh-aliyun:/tmp/xnlh-deploy-20261018-batch-17dd3c4/
   scp -O -C /mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/xnlh-ops.gz xnlh-aliyun:/tmp/xnlh-deploy-20261018-batch-17dd3c4/
   ```
2. 远端解压并核对两级哈希（压缩层与解压层均必须与第 2 节完全一致）：
   ```bash
   ssh xnlh-aliyun 'cd /tmp/xnlh-deploy-20261018-batch-17dd3c4 && gzip -d -k xnlh-real.gz xnlh-ops.gz && sha256sum xnlh-real xnlh-ops'
   ```
3. 建立备份目录 `/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/`，备份当前旧二进制并保留 manifest：
   ```bash
   ssh xnlh-aliyun 'sudo mkdir -p /opt/xnlh/backup/deploy-batch-20261018-17dd3c4 && sudo cp -p /opt/xnlh/bin/xnlh-real /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-real.bak && sudo cp -p /opt/xnlh/bin/xnlh-ops /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-ops.bak && sha256sum /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-real.bak /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-ops.bak'
   ```
   硬断言备份文件的 SHA 必须精确匹配 `123815cb...` 与 `4b13d19b...`。

### 5.3 停服与停服后复查
1. 停止服务：
   ```bash
   ssh xnlh-aliyun 'sudo systemctl stop xnlh-real'
   ```
2. 硬断言服务已完全停止：
   ```bash
   ssh xnlh-aliyun 'systemctl is-active xnlh-real || true; systemctl show -p MainPID xnlh-real; ps -ef | grep xnlh-real | grep -v grep || true'
   ```
   断言条件：`is-active` 输出 `inactive`，`MainPID=0`，且无残留僵尸进程。
3. 停服后第二次只读 SQLite backup 并快速核查：
   确认停服瞬间账面仍为 `__FLAT__` 且无未决写入。若非空仓，中止替换并按失败处置流程处理。

### 5.4 原子替换与启动
1. 同文件系统 stage 准备（权限 755 root:root）：
   ```bash
   ssh xnlh-aliyun 'sudo cp /tmp/xnlh-deploy-20261018-batch-17dd3c4/xnlh-ops /opt/xnlh/bin/xnlh-ops.stage && sudo cp /tmp/xnlh-deploy-20261018-batch-17dd3c4/xnlh-real /opt/xnlh/bin/xnlh-real.stage && sudo chown root:root /opt/xnlh/bin/xnlh-*.stage && sudo chmod 755 /opt/xnlh/bin/xnlh-*.stage'
   ```
2. `mv -T` 原子替换（先替换 ops，再替换 real）：
   ```bash
   ssh xnlh-aliyun 'sudo mv -T /opt/xnlh/bin/xnlh-ops.stage /opt/xnlh/bin/xnlh-ops && sudo mv -T /opt/xnlh/bin/xnlh-real.stage /opt/xnlh/bin/xnlh-real && sha256sum /opt/xnlh/bin/xnlh-real /opt/xnlh/bin/xnlh-ops'
   ```
   硬断言目标文件 SHA 为 `fdac59eb...` 与 `ff912e77...`。
3. 启动 real 服务：
   ```bash
   ssh xnlh-aliyun 'sudo systemctl start xnlh-real'
   ```
4. 部署后验证：
   - 检查 `systemctl status xnlh-real`，确认 active (running)
   - 检查新 MainPID 及 `/proc/$NEW_PID/exe` SHA256 为 `fdac59eb...`
   - 检查日志前 3 个周期，确认首周期心跳正常、独占锁获取成功、池加载正确、无 panic。
   - 清理远端 `/tmp/xnlh-deploy-20261018-batch-17dd3c4/`。

## 6. 回滚方案与硬断言（待用户单独明确授权）

若部署过程中出现中间状态（如替换后 real 启动失败、SHA 异常或日志报错），**严禁擅自自动回滚**；须保持现场并报备。获得用户明确授权后，执行以下原子回滚流程：

1. 确认保留的旧版备份完整无损：
   ```bash
   ssh xnlh-aliyun 'sha256sum /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-real.bak /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-ops.bak'
   ```
   硬断言备份 SHA 分别精确为 `123815cb...` 与 `4b13d19b...`。
2. 停止 real 服务并确认停透：
   ```bash
   ssh xnlh-aliyun 'sudo systemctl stop xnlh-real && systemctl show -p MainPID xnlh-real'
   ```
   断言 `MainPID=0`。
3. 从备份复制至 rollback stage，不直接消耗唯一备份原件：
   ```bash
   ssh xnlh-aliyun 'sudo cp -p /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-ops.bak /opt/xnlh/bin/xnlh-ops.rollback && sudo cp -p /opt/xnlh/backup/deploy-batch-20261018-17dd3c4/xnlh-real.bak /opt/xnlh/bin/xnlh-real.rollback && sudo mv -T /opt/xnlh/bin/xnlh-ops.rollback /opt/xnlh/bin/xnlh-ops && sudo mv -T /opt/xnlh/bin/xnlh-real.rollback /opt/xnlh/bin/xnlh-real && sha256sum /opt/xnlh/bin/xnlh-real /opt/xnlh/bin/xnlh-ops'
   ```
4. 重新启动 real 服务：
   ```bash
   ssh xnlh-aliyun 'sudo systemctl start xnlh-real'
   ```
5. 验证服务恢复正常、运行 SHA 回退为 `123815cb...`。
   > 注意：生产 SQLite 数据库不随二进制回滚。

## 7. 本轮结论

1. 阶段一前置数据库副本取证已获授权并严格执行完毕，两级哈希一致，本地核验各金融字段完整齐备，远端临时目录已确认彻底注销。
2. 本地发布产物已在固定目录 `/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/` 留存，哈希已独立复核。
3. 阶段二部署操作（含远端上传、停服、替换、启动）与回滚操作全部保持待授权状态。本轮只有已获授权的临时目录、副本与压缩包创建及清理，没有业务表或程序替换写入。

## 8. codex 副本复核与执行修订（2026-10-18）

身份 codex；独立读取本地副本，未连接生产。两层文件摘要、字节数与第4节一致，SQLite integrity_check=ok；最新 equity、完整最新持仓批次、资金影子键、日初锚点、连亏、熔断、Gate 全字段与池配置已独立核对。
其中 Gate asof 为 2026-10-17 06:00:00，不是取证当刻市场重算；30–33 秒仅指报告列出的最近五条心跳。历史 MAX(equity) 与持久化 peak 的差异保留记录，本轮未归因或修改。
远端摘要与删除结果来自 agy 执行报告；codex 独立核实的是本地副本，不冒称二次远端检查。

以下修订优先于第5、6节示意命令；禁止直接照抄其中仅打印而无断言的命令执行：

1. 专属远端临时目录已清理。获部署授权后必须先重建它，再上传固定两包；本地、远端都用第2节完整 SHA 与字节数作失败即非0的检查。解压后校验原件。检查完整退出码，不把 SSH 失败当作停服成功。
2. 在停服前完成两文件的备份、manifest、同目录 stage 创建与摘要/权限核验。stage 精确命名为 `/opt/xnlh/bin/xnlh-real.stage-17dd3c4` 和 `/opt/xnlh/bin/xnlh-ops.stage-17dd3c4`。不得使用通配符 chown/chmod；不得覆盖未知 stage 或已存在备份。
3. 备份目录 `/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/` 必须是本次独立创建，已有目录先停下确认身份。将两旧文件保存为 xnlh-real.bak 与 xnlh-ops.bak，固定旧摘要写入 manifest 并校验；不得覆盖旧副本。
4. 读取实际调度与当前进程，避开相关任务；不得按“整点/30分”猜全部调度。不能擅改 cron 或杀进程。正在运行的 ops 仍使用旧 inode，不把磁盘替换等同于运行实例升级。
5. 真正停服前再次对 real 磁盘、当前 MainPID 的 /proc/PID/exe 及 ops 磁盘作旧摘要硬断言；停服后用字符串比较硬断言 inactive、MainPID=0，交叉核对无 real 残留。停服后取第二份 mode=ro backup 下载本地，核对最新完整批次仍 __FLAT__ 且 equity.positions=0，并复核风控/资金/Gate。第二份备份须纳入本次部署授权，不沿用阶段一授权。
6. 任一停服后检查失败或未知，不替换。若两个磁盘仍为批准旧 SHA，允许在本次部署授权明确包含的“中止后恢复旧服务”范围启动旧 real 并验证；这是未换文件的中止恢复，不涉及二进制回滚。若目标已改变，则保存现场并请求单独回滚授权。
7. 依次以精确 stage 路径 mv -T 替换 ops、real，每替换一项立即断言新 SHA，再开始下一项。启动 real 后核对新 MainPID、运行与磁盘新 SHA、参数签名、独占锁、池及新鲜心跳。未满足不得宣告成功或清理现场。
8. 部署后再取 mode=ro backup 下载核查，与前述两份基线对比。保留每份原始副本及两层摘要，不覆盖 baseline。该第三份备份也须纳入部署授权。至少观察三个新鲜心跳；不调用需要凭据或额外生产数据库访问的 doctor/reconcile，不强开 Gate 或试单。
9. 失败即停止后续变更与清理，报告已替换文件、运行身份和服务状态；不自行回滚。成功后只清理本批精确临时目录及确认归属的 stage，保留备份/manifest，登记 DECISIONS、TASK_BOARD 及批准依据。

### 8.1 硬断言写法

执行脚本使用 `set -euo pipefail`，SHA 校验必须采用 `sha256sum -c` 或值比较，不能仅打印。例如远端停服前：

```bash
set -euo pipefail
pid=$(systemctl show -p MainPID --value xnlh-real)
[[ "$pid" =~ ^[1-9][0-9]*$ ]]
printf '%s  %s\n' \
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 /opt/xnlh/bin/xnlh-real \
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 "/proc/$pid/exe" \
  4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 /opt/xnlh/bin/xnlh-ops | sha256sum -c -
```

### 8.2 明确回滚命令（仅报备，另获“执行回滚”才可运行）

在远端依次执行；预期备份来自本次独立目录，stage 不覆盖现有文件。不恢复数据库。备份原件保留：

```bash
set -euo pipefail
b=/opt/xnlh/backup/deploy-batch-20261018-17dd3c4
r=/opt/xnlh/bin/xnlh-real.rollback-17dd3c4
o=/opt/xnlh/bin/xnlh-ops.rollback-17dd3c4
test ! -e "$r"; test ! -e "$o"
printf '%s  %s\n' \
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 "$b/xnlh-real.bak" \
  4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 "$b/xnlh-ops.bak" | sha256sum -c -
sudo -n install -o root -g root -m 755 "$b/xnlh-real.bak" "$r"
sudo -n install -o root -g root -m 755 "$b/xnlh-ops.bak" "$o"
printf '%s  %s\n' \
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 "$r" \
  4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 "$o" | sha256sum -c -
sudo -n systemctl stop xnlh-real
state=$(systemctl is-active xnlh-real || :)
test "$state" = inactive
test "$(systemctl show -p MainPID --value xnlh-real)" = 0
if pgrep -x xnlh-real; then exit 1; fi
sudo -n mv -T "$o" /opt/xnlh/bin/xnlh-ops
sudo -n mv -T "$r" /opt/xnlh/bin/xnlh-real
printf '%s  %s\n' \
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 /opt/xnlh/bin/xnlh-real \
  4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 /opt/xnlh/bin/xnlh-ops | sha256sum -c -
sudo -n systemctl start xnlh-real
systemctl is-active --quiet xnlh-real
pid=$(systemctl show -p MainPID --value xnlh-real)
[[ "$pid" =~ ^[1-9][0-9]*$ ]]
printf '%s  %s\n' 123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 "/proc/$pid/exe" | sha256sum -c -
```

随后只读核对新鲜日志与服务状态。上述命令本轮未在生产运行，不把语法检查当作回滚实测。
