# T-DEP-20261018-BATCH 统一发布预检、执行与前后基线验证报告

本报告整合 codex 复核框架与 agy 生产现场实测证据。
用户已于会话中对部署范围明确回复“是”，授权本次部署及约定的中止恢复（未授权二进制回滚）。
阶段一前置数据库副本取证与阶段二生产部署均已严格执行并通过全量硬断言验证。

## 1. 固定来源与发布范围

源码：`17dd3c40406061e4e66e036eb54fd05182292190`。
相对已验收业务版本 `0473e81` 仅 GEMINI.md 一行变化，业务代码无差分。
复用既有业务验收及全量门禁记录；本次文档修订不重复跑全量门禁。
本批仅发布 Rust 的 xnlh-real 与 xnlh-ops，不上传 Go、Python、配置或数据库。
所查生产服务、bin 清单与 crontab 未见 Go 调用；不据此断言整机不存在 Go 程序。本批未上传 Go。

## 2. 本地发布物（codex 独立复核）

固定保存目录：`/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/`。
以下文件为发布产物及部署过程留存证据，保留供追溯核查：

| 文件 | 字节数 | SHA256 |
|---|---:|---|
| xnlh-real | 7882968 | fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2 |
| xnlh-ops | 8209048 | ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14 |
| xnlh-real.gz | 3775004 | 9aa35bc8aa973a2c5fe5a12f55c45721549055a8a2d16185cb7e4b103bc02fc7 |
| xnlh-ops.gz | 3944350 | 6437a35c862c827b75d454faab57c852268110aa51932bbfe4a9de12c995abd4 |

本地 xnlh-real --help 实测输出参数签名：
`bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`。

## 3. 现场只读取证证据（服务与进程）

下述为 2026-10-18 03:50 UTC 至 04:22 UTC 停服前只读取证结果：

| 项目 | 当时观察 |
|---|---|
| xnlh-real | active/running，MainPID 2548010，启动 2026-10-17 04:52 UTC |
| 旧 real 磁盘及运行摘要 | 123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 |
| 旧 real 字节数 | 7881848 |
| 旧 ops 磁盘摘要 | 4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 |
| 旧 ops 字节数 | 8186712 |
| real 执行路径 / 工作目录 | /opt/xnlh/bin/xnlh-real / /opt/xnlh |
| 服务环境所见 | XNLH_DATA_DIR=/opt/xnlh/data；ALLOW_SHORT=1 |
| 日志窗口 | 未见 panic / ERROR / Warning，最新心跳稳定 |
| dashboard | active，本批不重启 |

## 4. 阶段一：前置数据库副本取证结果（已获授权并执行）

用户于会话中明确授权执行阶段一数据库副本取证。执行凭据与实测结果如下：

### 4.1 副本传输与两级哈希核验
1. 远端专属目录：`/tmp/xnlh-deploy-20261018-batch-17dd3c4/`。
2. 备份方法：Python 调用 SQLite backup API，源数据库以 URI `file:/opt/xnlh/data/trading_log.db?mode=ro` 连接，向临时目录写入 `trading_log.db`。未对原库执行业务写 SQL；不宣称完全没有读取锁或 I/O 影响。
3. 压缩与下载：远端 `gzip -c` 压缩后经 SCP 下载至本地 `/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/baseline/`。
4. 两级哈希与大小比对：
   - 原始副本（解压层）：16,605,184 字节，SHA256: `0af4745637c6ee0eb7be0fd44ed5b38f2e928a7534237a48530e6e299327378b`（远端与本地完全一致）。
   - 压缩包（传输层）：2,870,186 字节，SHA256: `eee6e95120a00f07514c60590a01ad4c8f61cdc9153943bc3d5880904b4f085f`（远端与本地完全一致）。
5. 远端清理：下载校验成功后，已执行 `rm -rf` 清理，确认无残留。本地副本保留供比对。

## 5. 阶段二：生产部署执行实测证据（已获授权并严格执行）

用户对 codex 明确列出的部署范围回复“是”，明确授权本次部署及约定的中止恢复（未授权二进制回滚）。agy 于 2026-10-18 04:21 ~ 04:30 UTC 严格按照第 8 节硬断言规程执行完毕：

### 5.1 现场调度排查与旧 SHA 预检
1. **调度与在途进程核查**：
   - crontab 确认无正在运行的 `xnlh-ops` 或 `run_daily`；最近的 ops doctor 在 :30，heartbeat 在 :25，当前处于安全窗口；
   - 进程核实：仅 `market_collector` (PID 1755712)、`dashboard` (PID 2358253)、`xnlh-real` (PID 2548010) 运行，无竞争写入。
2. **停服前旧 SHA 硬断言**（通过 `sha256sum -c`）：
   - `/opt/xnlh/bin/xnlh-real`: OK (`123815cb...`)
   - `/proc/2548010/exe`: OK (`123815cb...`)
   - `/opt/xnlh/bin/xnlh-ops`: OK (`4b13d19b...`)

### 5.2 远端目录重建、上传与双层哈希验证
1. 重建专属远端临时目录 `/tmp/xnlh-deploy-20261018-batch-17dd3c4/`。
2. SCP 上传 `xnlh-real.gz` 与 `xnlh-ops.gz`。
3. 本地与远端硬核验：
   - `xnlh-real.gz`: 3775004 字节，SHA256 `9aa35bc8...` (OK)
   - `xnlh-ops.gz`: 3944350 字节，SHA256 `6437a35c...` (OK)
   - 解压后 `xnlh-real`: 7882968 字节，SHA256 `fdac59eb...` (OK)
   - 解压后 `xnlh-ops`: 8209048 字节，SHA256 `ff912e77...` (OK)

### 5.3 独立备份与同目录 Stage 创建
1. **独立备份目录创建**：创建全新目录 `/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/`（权限 755 root:root）。
2. **旧件备份与 Manifest**：
   - 复制原件为 `xnlh-real.bak` (7,881,848 字节) 与 `xnlh-ops.bak` (8,186,712 字节)；
   - 写入 `manifest.sha256` 并经 `sha256sum -c` 硬核验全部 OK。
3. **同目录 Stage 准备**：
   - 确认 `/opt/xnlh/bin/xnlh-real.stage-17dd3c4` 与 `/opt/xnlh/bin/xnlh-ops.stage-17dd3c4` 预先不存在；
   - 通过 `install -o root -g root -m 755` 安装至 `/opt/xnlh/bin/`；
   - 验证 stage 与目标处于同一文件系统；
   - 对 stage 文件经 `sha256sum -c` 硬断言校验全部 OK。

### 5.4 停服确认与第二份只读 Backup 取证
1. 真正停服前再次断言 PID 2548010 运行/磁盘 SHA 吻合。
2. 执行 `systemctl stop xnlh-real`。
3. 停服硬断言：
   - `is-active` 输出 `inactive`；
   - `MainPID=0`；
   - `pgrep -x xnlh-real` 为空，确认无残留进程。
4. **停服瞬间第二份只读 backup 取证**：
   - Python SQLite backup API 导出 `trading_log.db` 至临时目录 `pre_replace/`；
   - 压缩下载至本地 `/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/pre_replace/`；
   - 原件 SHA: `800fb8ea2dcc595668003a8c5f4948e42a7e17c8a8f49853bb1607149eb3919d` (16,605,184 字节)；
   - 压缩包 SHA: `4a381dbdd8020754956dff0b61a0a8df4613b882ce2c401b33cebe2ea161e18b` (2,872,073 字节)；
   - 本地实测核验：`integrity_check: ok`，最新快照 `id=80428` 为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，未熔断，Gate ON；满足替换前置条件。

### 5.5 原子替换与服务启动
1. 依次原子替换：
   - `sudo mv -T /opt/xnlh/bin/xnlh-ops.stage-17dd3c4 /opt/xnlh/bin/xnlh-ops`，立即硬核验 SHA `ff912e77...` 为 OK；
   - `sudo mv -T /opt/xnlh/bin/xnlh-real.stage-17dd3c4 /opt/xnlh/bin/xnlh-real`，立即硬核验 SHA `fdac59eb...` 为 OK。
2. 启动服务：`sudo systemctl start xnlh-real`。
3. 启动状态核验：
   - 服务状态为 `active`；
   - 新 MainPID 为 `2565941`；
   - 运行 `/proc/2565941/exe` SHA256 严格为 `fdac59eb...` (OK)；
   - 磁盘 `/opt/xnlh/bin/xnlh-real` SHA256 严格为 `fdac59eb...` (OK)；
   - 磁盘 `/opt/xnlh/bin/xnlh-ops` SHA256 严格为 `ff912e77...` (OK)。

### 5.6 运行证据与第三份只读 Backup 核验
1. **日志实测证据**：
   - 参数签名：`bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85` (零漂移)；
   - 独占锁：`/opt/xnlh/data/real_engine.lock` 成功获取（持锁 PID 2565941）；
   - HIP-3 DEX 汇聚：`Resolved 10 HIP-3 DEX(s) for position aggregation: ["xyz", "flx", "vntl", "hyna", "km", "abcd", "cash", "para", "mkts", "io"]`；
   - 选池加载：5 标的 `["CRWV", "GME", "HIMS", "SAMSUNG", "SOXL"]` 正常载入并同步 360 bars；
   - WS 订阅：连接 Hyperliquid WebSocket 并订阅 AllMids；
   - Gate 状态：`Breadth gate CLOSED: breadth gate ON` 正常跳过开仓；
   - 新鲜心跳序列（连续产生）：
     * `04:25:27 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
     * `04:26:00 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
     * `04:26:31 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
     * `04:28:39 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
     * `04:29:12 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
     * `04:29:43 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
2. **部署后第三份只读 backup 核查**：
   - 导出并压缩下载至本地 `/mnt/d/XNLH/scratch/deploy-batch-20261018-17dd3c4/post_replace/`；
   - 原件 SHA: `80de8782835b3aab69a2be8d1f5883dc9c4a8d7624bad3c211ad03f204fe21ae` (16,605,184 字节)；
   - 压缩包 SHA: `3d47edb3dca9f0ae84ff2ee541dc7986dbf98c826ff307d5c5a27fad7ef545a7` (2,868,968 字节)；
   - 本地核验：`integrity_check: ok`，新心跳持续落盘（04:25:24, 04:25:57, 04:26:30），快照 `id=80431` 为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，未熔断，Gate ON。

### 5.7 远端清理与备份留存核实
1. stage 文件 `/opt/xnlh/bin/xnlh-real.stage-17dd3c4` 与 `/opt/xnlh/bin/xnlh-ops.stage-17dd3c4` 经 `test ! -e` 确认已消费不存在；
2. 专属远端临时目录 `/tmp/xnlh-deploy-20261018-batch-17dd3c4` 经 `test ! -d` 确认已彻底删除；
3. 生产备份目录 `/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/` 完整保留 `xnlh-real.bak`、`xnlh-ops.bak` 与 `manifest.sha256`，校验全部 OK。

## 6. 三阶段前后基线完整对照表

| 检查维度 | 阶段一前置基线 (04:07:19 UTC) | 阶段二停服瞬间 (04:23:52 UTC) | 阶段二部署后 (04:26:30 UTC) | 状态结论 |
|---|---|---|---|---|
| real MainPID | 2548010 | 0 (stopped) | 2565941 | 正常重启切换 |
| real 运行与磁盘 SHA | `123815cb...` (旧) | `123815cb...` (旧，未替换) | `fdac59eb...` (新) | 成功升级新版 |
| ops 磁盘 SHA | `4b13d19b...` (旧) | `4b13d19b...` (旧，未替换) | `ff912e77...` (新) | 成功升级新版 |
| 账面权益 (equity) | $785.76031 | $785.76031 | $785.76031 | 0 漂移 |
| 资金余额 (capital) | $785.76031 | $785.76031 | $785.76031 | 0 漂移 |
| 今日日初权益 (day_start) | $785.76031 | $785.76031 | $785.76031 | 0 漂移 |
| 历史峰值权益 (peak) | $805.651642 | $805.651642 | $805.651642 | 0 漂移 |
| 连亏计数 (consec_losses) | 0 | 0 | 0 | 0 漂移 |
| 熔断标志 (kill_switch) | 0 (未触发) | 0 (未触发) | 0 (未触发) | 正常 |
| 持仓快照语义 | `__FLAT__` (id=80397) | `__FLAT__` (id=80428) | `__FLAT__` (id=80431) | 始终空仓 |
| equity 持仓计数 | 0 | 0 | 0 | 严格为 0 |
| 广度 Gate 状态 | ON (needs_human=true) | ON (needs_human=true) | ON (needs_human=true) | 保持防御关门 |
| 参数哈希签名 | `bd92ed9d...` | `bd92ed9d...` | `bd92ed9d...` | 零漂移 |
| 数据库完整性 | ok | ok | ok | 全部通过 |

> **现场未知项声明**：上述基线均为生产 SQLite 账面及引擎内存状态。由于全过程严格遵守边界护栏，未读取私钥与交易所 API 凭据，**交易所实时挂单、远端止损单及真实账户持仓保持未知**，不假设等同于账面空仓。

## 7. 保留备份与回滚方案（须单独授权，未执行）

备份原件已完好保留于 `/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/`。
未来如遇明确回滚授权，执行以下原子回滚命令（数据库不随二进制回滚）：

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
test "$(systemctl is-active xnlh-real || :)" = "inactive"
test "$(systemctl show -p MainPID --value xnlh-real)" = "0"
if pgrep -x xnlh-real; then exit 1; fi
sudo -n mv -T "$o" /opt/xnlh/bin/xnlh-ops
sudo -n mv -T "$r" /opt/xnlh/bin/xnlh-real
printf '%s  %s\n' \
  123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 /opt/xnlh/bin/xnlh-real \
  4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01 /opt/xnlh/bin/xnlh-ops | sha256sum -c -
sudo -n systemctl start xnlh-real
test "$(systemctl is-active xnlh-real)" = "active"
pid=$(systemctl show -p MainPID --value xnlh-real)
[[ "$pid" =~ ^[1-9][0-9]*$ ]]
printf '%s  %s\n' 123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06 "/proc/$pid/exe" | sha256sum -c -
```

## 8. 结论与交付

1. 生产核心交易引擎 `xnlh-real` 与运维工具 `xnlh-ops` 已成功完成原子替换并启动；
2. 新 MainPID 为 `2565941`，运行与磁盘 SHA256 均与本地 release 产物一致（`fdac59eb...` 与 `ff912e77...`）；
3. 停服瞬间与部署后两份数据库 backup 已安全下载并核验，全量金融基线零异常漂移；
4. 远端临时目录已彻底删除，生产备份及本地证据完整留存；
5. agy 原交付 f367e29 已由 codex 独立核验。统一文档候选为 codex/T-DEP-20261018-BATCH-acceptance，代替此前预检/基线审阅候选及 agy 部署文档候选的分别合入；未合入 main。

## 9. codex 独立验收（2026-10-18 04:34:43 UTC）

- 只读 SSH 核查：real active/running，MainPID=2565941，NRestarts=0，启动时间04:25:15 UTC；dashboard、market-collector 均 active。本轮未重启服务、未读生产数据库或凭据。
- real 磁盘与 /proc/2565941/exe 均经 sha256sum -c 验为第2节 fdac59eb 完整摘要；ops 磁盘验为 ff912e77 完整摘要。两份旧备份分别验为123815cb与4b13d19b的完整摘要。manifest文件存在；两项stage与远端专属临时目录不存在。
- 独立读本地三份副本，使用 mode=ro&immutable=1，逐份核对原件与压缩层完整SHA、字节数、解压回环及 integrity_check。最新完整持仓批次分别为80397/80428/80431，均单行 __FLAT__；equity.positions均0，capital/equity均785.76031；shadow_state的capital、peak_equity、consecutive_losses、kill_switch_stopped/reason、day_start_equity、daily_anchor_day及完整breadth_gate_state逐字段一致；成交记录数均20。
- Gate的asof仍为2026-10-17 06:00:00，b_now=0.1286，ON；这不是部署时重新计算的市场状态，也不把needs_human解释成已恢复或永久锁。
- 独立读取的日志包含04:27:04、04:27:35、04:28:08三条心跳，补足第5节摘录；新版本心跳持续至04:34:30，未见该窗口panic/ERROR。部署的停服间隔与正常运行的心跳节拍分开，不将计划停服写成全天无丢点证明。
- 日志显示新进程恢复时按现有逻辑设置5标的2x isolated并清理338条30天前持仓快照。这是服务重启后的程序行为；“没有手工修改业务库/配置”不代表运行期间数据库完全无写入或交易所侧完全无请求。
- ops本次独立核实磁盘产物更新，没有主动调用reconcile或故障注入，不据此宣称新对账链路已经过真实有仓缺保护事件验收。交易所实时持仓/挂单仍未独立核查；自然开仓与保护单验证保留在原观察项。
- 结论：本次限定发布验收通过，无需重新部署或重复门禁。后续主干合入只涉及三份文档，等待用户明确批准。

原始独立验收日志与本地逐份验证输出分别保存于固定发布目录的 `codex-acceptance-readonly.log` 和 `codex-copy-verification.jsonl`；没有手工改写执行结果。
