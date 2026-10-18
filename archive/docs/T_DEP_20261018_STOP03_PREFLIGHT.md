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
    - **订单与影子队列 (SL State)**: 全量扫描 `shadow_state`，无任何 `sl_cloid_*`、`pending_sl_cancel_*`、`sl_inflight_*` 键，待处理队列与在途订单完全清空（零未决单、零在途单）；
    - **成交记录 (trades)**: 最近一次平仓记录为 2026-09-28 KORU EOD 平仓，此后无新成交；成交表不能证明交易所挂单情况，交易所实时挂单未核查。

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

### 4.2 后续部署待报批清单（当前未授权）

基线核验后，逐项向用户报备来源426eaa7、空源码差分、完整新旧SHA和资金/Gate前基线、备份及回滚命令，再请求本次部署授权。部署前重新检查实际调度及相关在途进程，不凭整点/半点猜所有任务；不改cron或杀进程。

1. 创建专属远端临时目录，通过scp -O -C上传固定gzip。原件与压缩层都以sha256sum -c及精确字节数硬断言，不只打印。发现漂移立即停止。
2. 停服前创建全新/opt/xnlh/backup/deploy-stop03-20261018-426eaa7/，若已存在先停下确认身份，不能覆盖旧备份。复制旧real为xnlh-real.bak-fdac59eb，核验其旧SHA。在备份目录内创建指向该备份文件的manifest.sha256，并在该目录执行sha256sum -c；不是校验/opt/xnlh/bin/原文件冒充备份校验。
3. 停服前安装同目录/opt/xnlh/bin/xnlh-real.stage-426eaa7（755 root:root），检查原先不存在、SHA和大小正确、与目标同文件系统。停服前再次动态获取MainPID，核对/proc/PID/exe与磁盘旧SHA；PID必须正整数，不使用写死2565941。
4. 停止real后硬断言inactive、MainPID=0且无残留real进程，SSH失败或空输出不算成功。按部署授权包含的范围再取第二份mode=ro backup下载核验，最新完整持仓批次仍账面空仓，风控/资金/Gate无不明变化才替换。
5. 尚未替换而条件不满足时，在部署授权明确包含的中止恢复范围内，核验目标仍为旧SHA后恢复旧服务；不能以此擅自回滚已经替换的文件。失败保留现场和日志，不继续清理。
6. 使用同目录stage经mv -T原子替换，仅更新real，立即核验新SHA。启动后核验新MainPID、/proc/PID/exe和磁盘新SHA、参数签名、锁、池及至少三个新鲜心跳。
7. 按该次部署授权再取第三份backup下载核对资金、持仓、风控、Gate及active/pending/inflight状态。三份副本使用独立目录不相互覆盖；数据变化要按事件解释，不要求正常写入后的整个数据库文件SHA相同。
8. 全部通过后仅清理本次精确临时目录及确认归属的stage，保留原备份、manifest和本地证据。写DECISIONS与TASK_BOARD，登记批准依据和实际UTC时刻。二进制回滚须另获明确批准，不自动执行。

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

## 五、当前结论与边界

发布物 20b9bf18 及 gzip 95cc43d3 验证通过，新候选隔离冒烟已独立通过。现场服务 MainPID 2565941 运行稳定，新旧二进制 SHA 一致。前置数据库只读副本已获用户明确授权并完成取证核验（原件 `75dce1d7...` / 压缩包 `3ec1fb7c...`），远端临时目录已完全物理清理（`CLEAN`），本地证据完整留存。账面持仓 `__FLAT__` (0 仓)，权益 `$785.76031`，peak `$805.651642`，连亏 0，熔断 0，Gate ON，无任何未决/在途止损影子键。至此发布前全部准备工作（编译产物、冒烟、服务检查、部署与回滚清单、前置金融基线）全部就绪，停止点为等待用户正式下达部署授权。本阶段未上传程序、未停服、未部署、未修改生产配置、未合 main。

## 六、codex独立基线验收与部署报批（2026-10-18）

本节收窄上文结论：线上现役real的运行/磁盘摘要同为fdac59eb；待发布候选为20b9bf18，两者不同，新候选尚未上线。不存在“新旧二进制内容相同”的结论。

codex仅在本地复核副本，未再次连接生产；远端导出、下载校验与清理结果引用agy@16c285d的执行记录。独立实测如下：

- 原件75dce1d77bbd28cec2715de79f4566258ff8f3b60fc75d0773842f61b35ece5e（16605184字节），gzip3ec1fb7cc4221ad5c44ecd71259b320633d0535b5d5f540c9ef0f572978ddae3（2868423字节），摘要一致、解压回环一致，integrity_check=ok。
- mode=ro&immutable=1读取本地副本。最新完整持仓批次单行__FLAT__，id80906、08:40:32 UTC；对应equity.positions=0，capital/equity均785.76031。
- peak_equity805.651642、day_start_equity785.76031、daily_anchor_day2026-10-18、consecutive_losses0、kill_switch_stopped0/reason空、exposure_pct0均来自shadow_state，不冒称equity表原生字段。
- 最近5条equity时间为08:40:32、08:39:58、08:39:28、08:38:54、08:38:23，间隔30–34秒；不外推全天连续性。
- 完整Gate仍ON，asof2026-10-18 06:00:00，n_elig70、b_now0.1143、b_ref_7d0.2286、drop_pp-11.4，cycle.trigger2026-09-29、below_302026-10-08、rise/resume为空、min_b0.1143、needs_human=true。
- sl_cloid_/pending_sl_cancel_/sl_inflight_均无账面键；不据此声明交易所无单。池5标的、各weight0.2，更新时间仍10-13 12:17:40。trades共20条，最新TRD_KORU_20260928_060000，时间09-28 06:00。
- 固定发布物仍为20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60、gzip95cc43d3df9feb15a9f03ea1f80b65c3dc57ae6f2d331aa4a6db905b0e84b5f4。主仓源码426eaa7无差分，预检候选只改文档，沿用已验收门禁和新release隔离冒烟，不重复测试。

本地独立结果保存在scratch/deploy-stop03-426eaa7/baseline/codex-baseline-verification.json。本次副本基线验收通过；部署开始前仍须刷新服务、调度、运行/磁盘旧SHA，并按第4.2节停服后第二份副本核验，不能把08:40快照当永不过期事实。

下一次明确部署授权范围：仅上传real固定包、备份/manifest、stage、停止/启动real、停服后和部署后两份mode=ro backup下载核查及精确清理；未替换时可在核验旧SHA后中止恢复旧服务；替换后失败保留现场，不自行回滚。xnlh-ops/其它服务、Gate、策略参数不改，不试单、不读凭据。回滚仍须单独批准并遵守第4.3节队列/仓位检查。

当前未取得上述部署授权，未合main、未部署。
