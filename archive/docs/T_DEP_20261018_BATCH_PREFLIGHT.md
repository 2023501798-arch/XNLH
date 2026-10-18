# T-DEP-20261018-BATCH 已合入修复统一发布准备与预检清单

> **任务标识**: `T-DEP-20261018-BATCH` (统一发布预检方案，本阶段只读取证，不执行部署)
> **执行人 / Harness**: `agy`
> **审查人 / Harness**: `codex`
> **基准来源 Commit**: `17dd3c40406061e4e66e036eb54fd05182292190` (`origin/main@17dd3c4`)
> **执行分支**: `agy/T-DEP-20261018-BATCH` (独立 worktree: `/mnt/d/XNLH-wt/agy-T-DEP-20261018-BATCH`)
> **当前阶段边界**: **本阶段仅完成发布闭包确认、本地确定性构建与两级哈希留底、生产只读取证、执行与回滚清单制定；严禁在生产执行任何写入、上传、创建 stage、停启服务、重启或回滚操作；严禁读取生产数据库或凭据；所有生产写入动作均保持“待授权”状态，等待用户集中核验与明确授权**。

---

## 一、发布闭包与影响范围确认

### 1. 业务修复来源与主干合并事实
本次统一发布包含已合入主干的三项核心修复（依序推进，互不冲突）：
1. **Go 止损保护对账 (`quant-go`)**: 提交 `8c1aaca` / `b4f464b`，落实工单 A 反向核查与只读阻断；
2. **Rust 运维止损保护对账 (`quant-rs/bins/xnlh-ops`)**: 提交 `7d5c76f`，落实工单 B 反向核查与隔离环境失败保护契约；
3. **共享客户端持仓解析与跨轮未决状态机 (`quant-rs/crates/hl-client`)**: 提交 `0473e81`，消除 szi 非法/NaN 吞错为零仓，消除 429 短路漏检与解除队列死锁。

### 2. 生产实际使用产物与边界核对
- **待发布生产二进制 1: `/opt/xnlh/bin/xnlh-real`**
  - 核心交易引擎（systemd 守护进程 `xnlh-real.service`）；
  - 必须重新发布原因：`hl-client` 属于其实盘依赖 crate，必须重新构建发布包才能在实盘中生效持仓输入解析校验与跨轮降级/恢复。
- **待发布生产二进制 2: `/opt/xnlh/bin/xnlh-ops`**
  - 生产运维与系统巡检 CLI（由 crontab 每 5 分钟 heartbeat、每日 breadth 等周期调用）；
  - 必须重新发布原因：包含 STOP02-RS 运维对账逻辑更新以及共享 `hl-client` 升级。
- **Go 运维工具 (`quant-go/bin/xnlh-ctl`) 边界声明**:
  - 经生产 `/opt/xnlh/bin`、`/etc/systemd/system/` 及 crontab 现场只读核对，生产服务器**未安装 Go 运行时，不存在任何 Go 生产服务或定时任务**；
  - Go 工具系本地/运维人员工作站 CLI 工具，属于本地工具链更新，**不纳入本次生产上传清单**，杜绝凑数上传无关产物。
- **配置与源码不变量**:
  - 生产参数哈希签名保持 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85` 100% 不变；
  - 生产 systemd 配置 `xnlh-real.service` 不变；
  - 生产数据库 schema、目录结构、环境变量与 crontab 不做任何变更。

---

## 二、本地构建与确定性留底

### 1. 构建环境与源码身份
- **源码 Commit**: `17dd3c40406061e4e66e036eb54fd05182292190`
- **工作区状态**: 100% clean (`git status -s` 为空)
- **业务代码一致性证明**: `git diff 0473e81..17dd3c4` 仅包含 `GEMINI.md` 规则文本（1+），业务源码与门禁通过版本 100% 一致。
- **构建工具链**:
  - `rustc 1.99.0 (b940084d7 2026-09-28)`
  - `cargo 1.99.0 (5f94df478 2026-08-27)`
  - 构建命令: `cargo build --release --bin xnlh-real --bin xnlh-ops`

### 2. 发布候选二进制两级指纹 (Raw & Gzip)

| 目标产物 | 原始大小 (Bytes) | 原始 SHA256 | Gzip 大小 (Bytes) | Gzip SHA256 (`gzip -c`) |
|---|---|---|---|---|
| `xnlh-real` | 7,882,968 | `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2` | 3,775,014 | `e0ac9dc55d7edc1d534f8d81cc7239d39b6ff3c46c56201b5bf0f95f4b93012b` |
| `xnlh-ops` | 8,209,048 | `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14` | 3,944,359 | `0748d41e1d0e3582e58b62621588f10c5b00e15a64c05b247c676dd8ebfcc135` |

*(注：`xnlh-ops` 原始 SHA256 与前次工单门禁实测使用的候选 release 产物完全一致)*

### 3. 本地离线检查与已验收门禁证据复用
- **门禁收据复用**: 提交 `0473e81` 已完成全量发布门禁 `code_check.py --full` 13/13 PASS（耗时 243.90s，`proc_returncode: 0`，原始日志 `ad1af708...`）；
- **参数哈希核查**: 本地 `./quant-rs/target/release/xnlh-real --help` 打印确认 Single Source of Truth Param Hash 为 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`，未发生任何策略漂移；
- **副作用隔离**: 仅在本地构建，未调用任何带上传/重启/写库副作用的部署脚本。

---

## 三、生产环境只读取证证据 (2026-10-18 03:50 UTC)

### 1. 现役服务状态与调用路径
- **服务状态**: `active (running)`
  - 启动时间: `Sat 2026-10-17 04:52:00 UTC`（已平稳连续运行 22 小时）
  - 现役 Main PID: `2548010`
  - 资源开销: 内存 10.8M，CPU 59.95s，Tasks 3
  - 启动命令: `/opt/xnlh/bin/xnlh-real`
- **调用路径与环境**:
  - `WorkingDirectory=/opt/xnlh`
  - `Environment=XNLH_DATA_DIR=/opt/xnlh/data`
  - `Environment=ALLOW_SHORT=1`
  - 标准输出/错误日志重定向至: `/opt/xnlh/data/logs/trading.log`

### 2. 磁盘与内存二进制 SHA256 交叉核验
- **磁盘 `xnlh-real`**: `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06` (大小 7,881,848)
- **内存 `/proc/2548010/exe`**: `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`（磁盘与在役进程 100% 吻合，零漂移）
- **磁盘 `xnlh-ops`**: `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01` (大小 8,186,712)

### 3. 近期运行日志取证 (`/opt/xnlh/data/logs/trading.log`)
- 最新连续心跳（2026-10-18 03:34 ~ 03:49 UTC 每 30-34s 节拍）：
  `2026-10-18 03:49:43 [Heartbeat] Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`
- 日志窗口内零 panic、零 ERROR、零 Warning，资金与持仓稳定处于空仓状态。

---

## 四、完整执行与回滚方案清单 (待授权)

### 1. 部署前后基线查验与临时清理清单（必须取得单独授权后执行）

| 序号 | 查验项 | 目标数据库 / 途径 | 允许状态 / 关键字段基线 | 异常动作 |
|---|---|---|---|---|
| 1 | **持仓状态** | `/opt/xnlh/data/trading_log.db` (只读 backup 副本) | `positions` 必须为 `__FLAT__` (0 仓位) | 若有活动仓位立即中止发布 |
| 2 | **资金基线** | 同上 | `capital` / `equity` 约 `$785.76`，无异常抽资或暴跌 | 偏离 > 5% 中止 |
| 3 | **风控计数** | 同上 | `consecutive_losses == 0`，`kill_switch == 0` | 处于熔断或连亏即中止 |
| 4 | **门禁状态** | 同上 | `breadth_gate` 为既有状态 (ON/CLOSED) | 保持客观事实 |
| 5 | **临时目录清理** | `/opt/xnlh/data/backup/pre_deploy_20261018/` | 取证核验完毕后立即 `rm -rf` 物理清除 | 杜绝留存垃圾副本 |

### 2. 原子替换与停服启服顺序清单（必须取得单独授权后执行）

1. **Step 1 (远端 Stage 准备)**:
   - 建立专属 stage 目录: `/opt/xnlh/bin/.stage_20261018/`
   - 上传 `xnlh-real.gz` 与 `xnlh-ops.gz`
   - 校验 gzip SHA256 (`e0ac9dc5...` 与 `0748d41e...`)
   - 解压并设置权限: `chmod 755`, `chown root:root`
   - 校验解压后二进制 SHA256 (`fdac59eb...` 与 `ff912e77...`)
2. **Step 2 (替换 `xnlh-ops`)**:
   - 备份旧件: `cp -p /opt/xnlh/bin/xnlh-ops /opt/xnlh/bin/xnlh-ops.bak-4b13d19b`
   - 校验备份件 SHA256 是否为 `4b13d19b...`
   - 原子替换: `mv -T /opt/xnlh/bin/.stage_20261018/xnlh-ops /opt/xnlh/bin/xnlh-ops`
   - 校验磁盘新件 SHA256 是否为 `ff912e77...`
3. **Step 3 (停服、替换与重启 `xnlh-real`)**:
   - 备份旧件: `cp -p /opt/xnlh/bin/xnlh-real /opt/xnlh/bin/xnlh-real.bak-123815cb`
   - 校验备份件 SHA256 是否为 `123815cb...`
   - 停止服务: `sudo systemctl stop xnlh-real`
   - 停服硬断言: `systemctl is-active xnlh-real` 退出非 0，`ps -ef | grep '[x]nlh-real'` 确认无残留
   - 原子替换: `mv -T /opt/xnlh/bin/.stage_20261018/xnlh-real /opt/xnlh/bin/xnlh-real`
   - 校验磁盘新件 SHA256 是否为 `fdac59eb...`
   - 启动服务: `sudo systemctl start xnlh-real`
   - 启服硬断言: `systemctl is-active xnlh-real` 必须为 active，新 PID 必须 != 2548010；`/proc/<new_pid>/exe` 的 SHA256 必须为 `fdac59eb...`
4. **Step 4 (清理远端 Stage)**:
   - `rm -rf /opt/xnlh/bin/.stage_20261018/`
5. **Step 5 (金融后基线查验)**:
   - 取只读 SQLite backup，核对 `equity`、持仓仍为 `__FLAT__`；
   - 检查启动日志首周期无 panic/ERROR。

### 3. 一键回滚清单与命令

- **回滚铁律**: **数据库绝对不随二进制回滚**（实盘运行期间成交和资金账本只向前递增，严禁覆盖）。
- **回滚命令**:
  ```bash
  sudo systemctl stop xnlh-real
  sudo /bin/mv -T /opt/xnlh/bin/xnlh-real.bak-123815cb /opt/xnlh/bin/xnlh-real
  sudo /bin/mv -T /opt/xnlh/bin/xnlh-ops.bak-4b13d19b /opt/xnlh/bin/xnlh-ops
  sudo systemctl start xnlh-real
  ```
- **回滚硬断言**:
  - `sha256sum /opt/xnlh/bin/xnlh-real` 恢复为 `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`；
  - `sha256sum /opt/xnlh/bin/xnlh-ops` 恢复为 `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`；
  - `systemctl is-active xnlh-real` 恢复 active。

---

## 五、待授权动作与未验证事项

### 1. 待用户逐条明确授权的生产写入动作
1. **授权 A**: 连接生产服务器使用 sqlite3 产生临时只读 `.backup` 副本，用于核验当前金融前基线（持仓 `__FLAT__`、权益、连亏、熔断）；
2. **授权 B**: 在服务器创建临时 stage 目录并上传 release gzip 包；
3. **授权 C**: 在服务器执行二进制备份与 `mv -T` 原子替换，执行 `sudo systemctl stop / start xnlh-real` 重启服务；
4. **授权 D**: 替换后产生临时后基线 `.backup` 副本校验并清理 stage 临时目录。

### 2. 未验证事项声明
1. **未直连真实网络发包**: 客户端修复未对 Hyperliquid 发起实网真实报文；
2. **未触碰生产数据库**: 本预检阶段严格遵守只读约束，未读取或备份生产 SQLite 数据库；
3. **未上传任何发布物**: 服务器未存放任何新二进制、脚本或 stage 文件；
4. **未重启生产服务**: `xnlh-real`（PID 2548010）与 `xnlh-dashboard` 保持原样持续运行。
