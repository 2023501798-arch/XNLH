# 风险决定依据审计与 Go Doctor 发布前检

- 记录人：agy；2026-10-24 15:20:00 UTC（北京时间 23:20）；状态：`preflight_verified_pending_execution`。
- 本批已由用户明确确认核心路径改动并合入主干 `main@b5afa4e`；尚未取得数据库只读副本授权与生产部署执行授权；尚未连接生产数据库、未上传产物、未停服、未替换、未重启。

---

## 一、源码与发布产物核对

1. **主干基线与源码关系**：
   - 远程与本地主干：`b5afa4e406f43ca96cce12d97e2bec2dc6156e61`
   - 正式受测业务源码：`fd8d67e8863fa951b6c4c551d2869a5404792f1b`
   - 源码差分核验：`git diff --stat fd8d67e8863fa951b6c4c551d2869a5404792f1b..b5afa4e` 仅涉及文档与收据索引（`archive/docs/RISK_DECISION_AUDIT_*`、`DECISIONS.md`、`TASK_BOARD.md`），业务代码零差分。
   - 保留未暂存项：主仓保留 `.claude/settings.json` 与 `CLAUDE.md` 删除状态，未作清理或还原。
2. **xnlh-real 本地干净 Release 构建**：
   - 构建环境：WSL Ubuntu-24.04 独立干净 worktree (`/mnt/d/XNLH-wt/agy-T-DEP-20261024-preflight`)
   - 构建命令：`cd quant-rs && cargo build --release --bin xnlh-real`
   - 二进制路径：`quant-rs/target/release/xnlh-real`
   - 二进制大小：`7,558,424` 字节
   - 二进制 SHA256：`065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558`（与 codex 验收记录完全一致）
   - Gzip 传输包：`scratch/preflight-risk-audit-20261024/xnlh-real.gz`
   - Gzip 大小：`3,570,096` 字节
   - Gzip SHA256：`f1f29497296ea3ec272a2c5a97391d135321642c4bf313ed398525b2350a3201`
3. **Go Doctor 工具核验**：
   - 工具定位：`quant-go/cmd/xnlh-ctl`（子命令 `doctor`）及 `quant-go/pkg/ops`，属于本地操作员 CLI 工具。
   - 验证：本地 `go test -v ./pkg/ops -run 'TestDoctor|TestRunDoctor'` 4 组用例全 PASS；本地构建 `bin/xnlh-ctl`（SHA256: `7cd9eb673a36c06dd2683f2a7df46826120ccad3167cbea88e4a01c5b738505d`，16,117,358 字节）。
   - 边界确认：该工具不作为云端服务运行，不扩大云端发布范围；云端 `xnlh-ops` 保持不变，本次云端部署严格限定为单件 `xnlh-real`。

---

## 二、复用的前序验证依据

本批业务源码完全一致，按规程复用已归档的全量门禁及测试证据，不无差别重复耗时门禁：
- **Rust 工作区**：557 passed / 0 failed / 0 ignored；`xnlh-real` 313 passed（包含本批 10 项新增风险审计回归用例）。生产 check、clippy `-D warnings`、fmt 及实盘契约 ERROR 0 通过。
- **全量门禁**：`code_check.py --full` 13/13 PASS，子进程直接数字退出码 0，耗时 142.232s。
- **Python 测试**：507 passed / 5 skipped（5 项既有跳过：3 项依赖旧 Python 种子/归档模块，2 项缺 Node 环境）。
- **参数与一致性**：PARITY_CONTRACT 2 通过/20 deselected，RUST_PARITY 0 discrepancies，参数 52/52 匹配。

---

## 三、生产机无需额外授权的只读核实（截至 2026-10-24 15:19:00 UTC）

1. **核心进程与二进制**：
   - `xnlh-real.service`: active (running)，Main PID `2827129`，已稳定运行 6 小时（自 09:18:06 UTC 起）。
   - 运行中进程 SHA256 (`/proc/2827129/exe`): `d50485aa9cf4952a5b3fd43d75001c924cab235e8298f58a78911d6e4be0252b`
   - 磁盘文件 SHA256 (`/opt/xnlh/bin/xnlh-real`): `d50485aa9cf4952a5b3fd43d75001c924cab235e8298f58a78911d6e4be0252b`（运行与磁盘完全一致）
   - 云端 `xnlh-ops` SHA256: `d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`
2. **关联服务与进程**：
   - `market_collector` (PID `1755712`): 正常运行。
   - `dashboard` (PID `2637525`): 正常运行。
   - 系统负载: load average: 0.08, 0.02, 0.01，连续运行 58 天 14 小时。
3. **日志心跳与业务打点**：
   - `trading.log` 节拍正常（约 30 秒一打点，最新 15:18:54 UTC）：`Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`。
   - 后台 `Collector` 正常运行，`userFillsByTime`、`userFunding`、`userNonFundingLedgerUpdates` 三源有序轮转采集，无报错无未决积压。
   - 巡检日志 `heartbeat.log`: 最近一次打点 `[OK] 2026-10-24 15:15:01`，监控池 5 标的（`CRWV, GME, HIMS, SAMSUNG, SOXL`）锁定正常。

---

## 四、精确发布范围与守卫回滚设计

1. **发布范围（单文件）**：
   - 仅原子替换云端 `/opt/xnlh/bin/xnlh-real`。
   - `xnlh-ops`、`dashboard`、`market_collector`、配置文件、cron、Gate 状态均不在此次发布范围之内。
2. **备份与留底计划**：
   - 远端备份路径：`/opt/xnlh/backup/risk-audit-20261024-b5afa4e/`
   - 备份旧 real（`d50485aa`）、当前 ops（`d8df08e5`）以及对应版本 manifest 与守卫回滚脚本。
3. **守卫回滚脚本（本地已设计，待部署执行时传入）**：
   - 回滚命令：`sudo -n bash /opt/xnlh/backup/risk-audit-20261024-b5afa4e/rollback.sh`
   - 回滚目标：精确还原为当前运行的 `d50485aa` 版本，不回滚更早的历史版本，不污染数据库。

---

## 五、明确保留的边界与未知项

1. **数据库与部署授权未就绪**：
   - 本次检查严格只读，未直连或读取生产 SQLite 数据库，未取得 `.backup` 授权；
   - 尚未取得正式发布切换授权，未向生产上传产物或触发重启。
2. **代码逻辑边界**：
   - 普通平仓退出仍沿用既有的分步写入（`LegacySeparateWrites`），崩溃窗口客观存在，未人为扩大事务；外部平仓退出与原事务原子提交；
   - 资金费（Funding）继续保留为“未分配”，净 PnL 与现金流中性 NAV 口径本批未作切换；
   - 审计表单条上限 1MiB，极端超长大载荷保留拒绝逻辑。

---

## 六、下一步需要用户明确批准的动作清单

按照发布规范，下一步需用户分别明确批准：
1. **数据库基线核查授权**：
   - 允许在发布前、发布后各执行一次只读 `sqlite3 ... ".backup ..."`，下载至本地通过两级 SHA 核验资金/持仓/风控字段一致性，并清理远端临时 `.backup` 文件。
2. **部署执行授权**：
   - 待发布前基线核对无误并报备完整来源、二进制摘要及回滚命令后，收到用户“执行本批 real 部署”口令方可执行实际替换与重启。
