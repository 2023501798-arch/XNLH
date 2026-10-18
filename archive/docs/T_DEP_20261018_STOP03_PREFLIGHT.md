# T-DEP-20261018-STOP03 生产发布预检方案（仅准备、不执行部署）

> **任务编号**: `T-DEP-20261018-STOP03-preflight`
> **执行角色**: `agy`
> **编制时刻**: 2026-10-18 08:35 UTC
> **代码基线**: `origin/main @ 426eaa719ac8b23463ab94f60af83b9636d98d84`
> **发布产物范围**: 仅发布 `xnlh-real` 单一二进制；不修改 `xnlh-ops`、Go 面板、Python 或生产配置；不修改策略与风控参数。
> **当前状态**: `artifact_verified_pending_baseline_backup_authorization`（发布产物构建、隔离冒烟与只读取证全部通过，已固化发布物与脚本清单；未经用户明确授权，不合 main、不执行部署、不写生产）。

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
3. **外网阻断**: 注入无效代理 `HTTP_PROXY="http://127.0.0.1:1"`, `HTTPS_PROXY="http://127.0.0.1:1"` 设置不可达代理（不是系统级防火墙或独立网络命名空间的证明）；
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
- **数据库前置基线取证与核验事实 (用户明确授权“允许取副本”)**:
  - **取证时刻与链路**: `2026-10-18 08:40:32 UTC`；按授权在云端专属目录 `/tmp/xnlh-deploy-stop03-426eaa7/` 执行 `sqlite3 'file:/opt/xnlh/data/trading_log.db?mode=ro' ".backup ..."`；通过 `scp -O -C` 传输至本地 `/mnt/d/XNLH/scratch/deploy-stop03-426eaa7/baseline/`；
  - **文件哈希与回环校验**:
    - 原件 `trading_log.db`: `16,605,184` 字节，SHA256: `75dce1d77bbd28cec2715de79f4566258ff8f3b60fc75d0773842f61b35ece5e`；
    - 压缩包 `trading_log.db.gz`: `2,868,423` 字节，SHA256: `3ec1fb7cc4221ad5c44ecd71259b320633d0535b5d5f540c9ef0f572978ddae3`；
    - 远端与本地双层摘要及解压回环 100% 吻合；
  - **远端精确清理**: 下载验证完成后立即执行 `rm -rf /tmp/xnlh-deploy-stop03-426eaa7 && test ! -e /tmp/xnlh-deploy-stop03-426eaa7`，严格确认远端临时目录已不存在（返回 `CLEAN`）；本地证据完整留存；
  - **前置金融与风控事实**:
    - **账面持仓**: 最新 `position_snapshots` 记录 (id 80906, `2026-10-18 08:40:32 UTC`) 为 `__FLAT__`，size=0.0，notional=0.0，当前 0 仓；
    - **资金与权益**: 最新 `equity` 记录 (`2026-10-18 08:40:32 UTC`) 权益 `$785.76031`，`capital` `$785.76031`，持仓数 0；`peak_equity` 为 `$805.651642`；`day_start_equity` 为 `$785.76031`；`daily_anchor_day` 为 `2026-10-18`；`exposure_pct` 为 `0`；
    - **风控与熔断**: `consecutive_losses` 为 `0`；`kill_switch_stopped` 为 `0`，`kill_switch_reason` 为空；
    - **Breadth Gate**: 状态 `ON` (`asof: 2026-10-18 06:00:00 UTC`, `day: 2026-10-18`, `n_elig: 70`, `b_now: 0.1143`, `b_ref_7d: 0.2286`, `drop_pp: -11.4`, `min_b: 0.1143`, `needs_human: true`)；
    - **池标的 (pool_symbols)**: 5 标的 `CRWV`, `GME`, `HIMS`, `SAMSUNG`, `SOXL`；
    - **订单与影子队列 (SL State)**: 全量扫描 `shadow_state`，无任何 `sl_cloid_*`、`pending_sl_cancel_*`、`sl_inflight_*` 键，账本未记录待撤单或在途键，不据此推断交易所无挂单；
    - **成交记录 (trades)**: 最近一次平仓记录为 2026-09-28 KORU EOD 平仓（id 5532），此后无新成交；仅核对本地账本及影子键，交易所实时挂单未核查。

---

## 四、codex集中修订与下一阶段授权范围

本节取代agy@45509f2原第4节执行命令。codex独立核对固定原件、gzip和解压回环SHA；主仓实际测试入口命中相同20b9bf18摘要的release文件，独立运行现有隔离冒烟1 passed / 0 skipped（28 deselected）。help参数签名也一致。此处不冒称独立重建或独立SSH取证。

原方案需修正：manifest原先指向仍在运行的原文件而非备份件；运行PID写死；没有停服后基线再核查和完整失败处置；scp缺少既定-O -C参数；rollback未确认MainPID=0。全部在本节统一收口，不要求agy再返工一轮文档。

### 4.1 前置数据库副本取证核查 (已获授权并执行完毕)

用户已于当次会话明确授权“允许取副本”：
1. 在远端创建专属目录 `/tmp/xnlh-deploy-stop03-426eaa7/`，通过 `sqlite3 'file:/opt/xnlh/data/trading_log.db?mode=ro' ".backup ..."` 导出只读副本并 gzip 压缩；
2. 记录远端原件（16,605,184 字节，`75dce1d7...`）与压缩层（2,868,423 字节，`3ec1fb7c...`）摘要；
3. 通过 `scp -O -C` 下载至本地 `/mnt/d/XNLH/scratch/deploy-stop03-426eaa7/baseline/`，两层摘要及解压回环 100% 吻合；
4. 确认下载与校验成功后，远端执行 `rm -rf /tmp/xnlh-deploy-stop03-426eaa7 && test ! -e /tmp/xnlh-deploy-stop03-426eaa7` 严格确认清理完成（返回 `CLEAN`）；本地证据留存；
5. 本地只读核查确认：账面持仓 `__FLAT__` (0 仓)、权益与 capital `$785.76031`、peak `$805.651642`、连亏 0、熔断 0、Gate ON (asof 06:00:00 UTC, 5 标的 CRWV/GME/HIMS/SAMSUNG/SOXL)、无任何 `sl_cloid` / `pending_sl_cancel` / `sl_inflight` 影子挂单，队列完全清空。

此阶段严格遵守只读与隔离约束：未上传程序、未 stage、未备份生产二进制、未执行 sudo、未停启服务、未读取凭据/私钥，未在生产写入任何业务数据。

### 4.2 生产部署执行全流程 (用户明确授权“执行部署”，已执行完毕)

用户于 2026-10-18 在会话中明确回复“执行部署”，授权本次部署 real，包含上传、备份、暂存、停启服务、停服后及部署后副本核查和清理（未授权二进制回滚）：

1. **上传并校验**: 创建远端 `/tmp/xnlh-deploy-stop03-426eaa7/`，通过 `scp -O -C` 上传固定的 `xnlh-real.gz`。远端校验 `95cc43d3...  xnlh-real.gz` OK；解压后校验 `20b9bf18...  xnlh-real` OK，字节数 7,972,888；
2. **备份旧版本**: 创建全新备份目录 `/opt/xnlh/backup/deploy-stop03-20261018-426eaa7/`，备份旧版为 `xnlh-real.bak-fdac59eb` 并生成 `manifest.sha256`，在备份目录内实测 `sha256sum -c manifest.sha256` 返回 OK；
3. **暂存 stage 二进制**: 安装同目录 `/opt/xnlh/bin/xnlh-real.stage-426eaa7`（755 root:root），核验 SHA 为 `20b9bf18...`，字节数 7,972,888；停服前动态核查 MainPID `2565941`，运行与磁盘 SHA 均为 `fdac59eb...` 零漂移；
4. **停服并取第二份 stopped 副本**: `sudo -n systemctl stop xnlh-real`，硬断言 `inactive`、`MainPID=0` 且 `pgrep -x xnlh-real` 无残留进程；停服瞬间以 `mode=ro` 导出第二份只读 backup `trading_log_stopped.db`（原件 SHA `0822d6bc...`，压缩包 SHA `4473bead...`），下载至本地 `scratch/deploy-stop03-426eaa7/stopped/` 经 Python 脚本核验：账面持仓 `__FLAT__` 0 仓，权益 `$785.76031`，连亏 0，未熔断，Gate ON，0 SL 影子单；
5. **原子替换并启动**: 使用同目录 stage 经 `sudo -n mv -T /opt/xnlh/bin/xnlh-real.stage-426eaa7 /opt/xnlh/bin/xnlh-real` 原子替换，硬断言磁盘 SHA 为 `20b9bf18...`；启动 real 服务，状态 `active`，新 MainPID 为 `2572245`，运行进程 `/proc/2572245/exe` SHA256 严格为 `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`；
6. **运行状态与心跳核实**: 单源配置参数签名 `bd92ed9d...` 零漂移；独占锁 `/opt/xnlh/data/real_engine.lock` 获取成功；10 HIP-3 DEX 汇聚与 5 标的选池加载正常；持续输出新鲜心跳（09:09:31, 09:10:04 等）；
7. **取第三份 deployed 副本并核对**: 启动后以 `mode=ro` 导出第三份只读 backup `trading_log_deployed.db`（原件 SHA `65b09057...`，压缩包 SHA `3f0f32db...`），下载至本地 `scratch/deploy-stop03-426eaa7/deployed/` 经 Python 脚本比对：账面持仓 `__FLAT__` 0 仓，权益 `$785.76031`，连亏 0，未熔断，Gate ON，0 SL 影子单，前后基线零异常漂移；
8. **清理现场与保留备份**: 确认 stage 文件已由 `mv -T` 原子消费；远端专属临时目录 `/tmp/xnlh-deploy-stop03-426eaa7` 彻底删除（验证返回 `CLEAN`）；远端旧二进制备份及本地三份独立副本（`baseline/`, `stopped/`, `deployed/`）完整保留。

### 4.3 已准备的回滚命令（报备而非执行）

仅在取得“执行回滚”后使用。若新版本已产生实际仓位或未决pending/inflight，先报告状态并补充对应处置，不直接套用空仓回滚；旧版本不认识新增队列语义。保留数据库与新旧证据，不覆盖/恢复生产数据库。

```bash
set -euo pipefail
b=/opt/xnlh/backup/deploy-stop03-20261018-426eaa7
r=/opt/xnlh/bin/xnlh-real.rollback-426eaa7
old=fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2
test ! -e "$r"
printf '%s  %s\n' "$old" "$b/xnlh-real.bak-fdac59eb" | sha256sum -c -
sudo -n install -o root -g root -m 755 "$b/xnlh-real.bak-fdac59eb" "$r"
printf '%s  %s\n' "$old" "$r" | sha256sum -c -
sudo -n systemctl stop xnlh-real
test "$(systemctl is-active xnlh-real || :)" = inactive
test "$(systemctl show -p MainPID --value xnlh-real)" = 0
if pgrep -x xnlh-real; then exit 1; fi
sudo -n mv -T "$r" /opt/xnlh/bin/xnlh-real
printf '%s  %s\n' "$old" /opt/xnlh/bin/xnlh-real | sha256sum -c -
sudo -n systemctl start xnlh-real
systemctl is-active --quiet xnlh-real
pid=$(systemctl show -p MainPID --value xnlh-real)
[[ "$pid" =~ ^[1-9][0-9]*$ ]]
printf '%s  %s\n' "$old" "/proc/$pid/exe" | sha256sum -c -
```

之后只读核对新鲜日志与服务状态。备份原件不被消费。此命令仅本地语法核查，未在服务器执行。

## 五、部署完成结论与边界

STOP-03 核心交易引擎（`origin/main@426eaa7`，release `20b9bf18...`）已成功部署至线上生产环境。服务状态 active，新 MainPID 为 `2572245`，运行进程 `/proc/2572245/exe` 与磁盘二进制 SHA 严格为 `20b9bf18...` 吻合；参数签名 `bd92ed9d...` 零漂移；部署前后三份只读 SQLite backup 逐字段核查严格一致（$785.76031 / 0 仓 / 连亏 0 / Gate ON / 0 影子单）；远端备份与本地三份副本完好留存，专属临时目录已物理清理。线上未改动 Gate、未试单，二进制回滚须另获明确批准。详见 [DEC-20261018-02](../../quant/docs/DECISIONS.md#dec-20261018-02-生产发布-426eaa7-核心引擎-xnlh-real-stop-03-撤单结果不确定追踪重试与重启恢复-部署与前后基线验证登记-执行人-agy)。



## 六、codex 独立部署验收（2026-10-18 09:34:16 UTC）

限定发布验收通过。codex 仅只读 SSH 查询服务、运行文件、备份与日志，并读取已有本地 backup；未重启、未取新生产数据库副本、未部署或回滚。

- real active/running，MainPID 2572245，启动 09:09:19 UTC，NRestarts=0；dashboard 与 collector 均 active。
- real 磁盘及 `/proc/2572245/exe` 均为 `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`；ops 仍为 `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14`。
- 旧备份 `xnlh-real.bak-fdac59eb` 的完整摘要为 `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2`，备份目录 manifest 校验通过；stage 与专属远端临时目录均不存在。
- 三份已有本地副本均 integrity_check=ok、gzip 解压回环一致，原件及 gzip 摘要与发布记录一致。全量 shadow_state 与池配置逐字段相同；最新持仓批次各只有 __FLAT__；权益/capital 785.76031，peak 805.651642，连亏0、未熔断，总成交20笔。副本最新时间分别为08:40:32、09:06:08、09:11:06 UTC。
- Gate 的保存内容一致：ON，asof 06:00:00 UTC，b_now=0.1143，仍拦截新开仓；三份副本均未记录 sl_cloid/pending_sl_cancel/sl_inflight 键。交易所实时持仓及挂单未核查。
- 部署账本停写窗口：旧记录09:06:08至新记录09:09:28，间隔200秒，包含有计划停服与下载核查；不把它称作无中断运行。
- 新进程日志心跳窗口 2026-10-18 09:09:31 至 2026-10-18 09:34:05 UTC，共47条，最大相邻间隔34秒；该窗口未见 panic、ERROR 或 SL-Guard Warning。该结论仅覆盖所读取日志窗口。
- 原始证据保留在主仓 `scratch/deploy-stop03-426eaa7/codex-remote-verification.log` 与 `codex-deployment-verification.json`；副本不入库。此处不把离线撤单恢复测试升级为真实成交/撤单事件已验收，OBS16/17/18等继续保留。
- 本候选统一包含 agy 部署记录和 codex 验收，替代本批预检/基线/部署文档候选分别合入。仅修改文档，未重复跑全量门禁，尚未合 main。
