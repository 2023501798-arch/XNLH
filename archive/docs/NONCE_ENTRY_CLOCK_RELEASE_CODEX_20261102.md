# nonce、触发身份与时窗联合发布（codex，2026-11-02）

状态：业务源已随24dcfbc合入；用户最终明确“执行 real 部署”，本次仅real已于2026-11-02 08:25:59 UTC替换启动，08:35:12 UTC完成后检与远端清理。面板两件已合未发布，dashboard/collector保持。前文三件方案作为原计划保留，实际收据和有效回退命令见最后一节。

## 来源与授权

- 联合分支：`codex/T-REL-20261102-nonce-entry-clock`。
- 本轮最新远程基点：`1b78581ceff64bf6533327ca3c39befaec5b9373`。
- 原 nonce 候选 `a81e6a0`、时窗/入场候选 `482aef8`，已归集到业务源码 `8b434e9a9e5cae9684a0c061b26e6ae6530fce61`。只解决TASK_BOARD冲突并保留两项；纠正nonce旧板中对已上线前端仍写待合的状态，没有新增业务修复。
- 授权人：user；授权依据为本轮原聊天指令。报告和机器收据时间使用UTC；不虚构用户消息的精确UTC时刻。
- 新nonce当次即返回已保留的当前序号，不加自动重试；新开仓仅消费原始突破且刚闭合的小时。原信号构建公式、持仓退出、未决单消歧与保护规则保留。

## 联合验证

- 同一联合源码运行 SDK 15、hl-client 60+3、信号构建14、引擎338，共430项Rust测试，全部通过。
- 重新编译 release：`xnlh-real`、`xnlh-ops`、`backtest-cli`，后两件只作为本次真实门禁后端，不发布到生产。
- 本地已有行情截止10-25，超过原数据门禁7天要求。通过现有 `refresh_stock_perp(db_path=私有副本, listed=副本全量标的)` 从HL公开candleSnapshot更新212标的，返回失败列表为空；没有连接生产库或改原库/基准/日期。私有alpha/hyper沿用原本同一物理库的别名关系，封存基准另复制并设只读。
- 完整命令 `python quant/scripts/code_check.py --full`：**13/13 PASS，直接子进程退出0，总耗时115.07s**。TESTS 798 passed / 5 skipped；RUST_PARITY 0 discrepancies；OPS_PARITY 100% Match；BLIND +14.55%、U-1 guard ON。收益只属于该既有门禁输入与范围，不代表生产收益预测。
- 收据的受测前后源码均为8b434e9、工作树干净；本报告只补档，不改受测业务源码。
- 原单项候选报告中的全目标clippy/历史fmt边界仍按原记录保留；本轮没有放宽断言、修改门禁或用旧结果替代本次联合结果。内部5项pytest跳过不升格为全部能力验证。

[原始收据](nonce-entry-clock-release-20261102/receipt.json) · [构建/包摘要](nonce-entry-clock-release-20261102/release-manifest.json) · [输入指纹](nonce-entry-clock-release-20261102/input-manifest.json)。日志与运行入口一并保留。

## 原三件定点发布计划（最终仅执行real）

| 目标 | 新SHA256 | 原件SHA256（07:25:16 UTC只读取证） |
|---|---|---|
| `/opt/xnlh/bin/xnlh-real` | `6cfdbae3cae1289506c6574a1d23ad4773abf935e9a00ab8dd5a1e65d553e189` | `f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56` |
| `/opt/xnlh/quant/dashboard/static/js/panel.js` | `60bc1d5aca5133c1a024f27399698e210121cd3c36e0928615875204f6e6f888` | `9fbae3aa1fefb859fc8dd98e3eefd977d193cd542c0238241835c9306c5697fc` |
| `/opt/xnlh/quant/dashboard/templates/terminal_v6.html` | `6bda85ff87798da3ef49ef3e3090daeab5d5628f301a4aa7f01a8f954489f755` | `8d06b5a5349f69158d5127e24eaf839e0c853fb3899f6eb2afa3107208cdaba2` |

发布包：`release.tar.gz`（SHA256 `7fb0ec4c78a6d5035c0406729abd35e1f239cb78a9f14f73e3a39797999b6fd4`），内层tar SHA256 `dfd564ca2341410a04353e71ebfac957f0d3e04640cba392305bd6e53e529d85`；严格三普通文件，无软硬链接。

1. 获本批单独读库同意后，仅以只读源连接取trading_log.db的.backup；gzip/scp两层摘要复核，本地只读核对峰值、熔断、连亏、权益/本金、完整持仓批次、Gate与在途/外部平仓/费用侧账状态。记录07:25服务检查只是旧件锚点，不能冒充财务前基线。
2. 完整报备来源、干净源码、发布物摘要、财务基线与具体回退命令，用户确认执行后上传本包、两层摘要和成员复核、备份旧三件，同目录stage。
3. 仅停启 `xnlh-real` 与 `xnlh-dashboard`；停止前再次硬断言运行/磁盘与面板旧SHA。确认real inactive、MainPID=0和无残留后，同目录原子替换三件；不动采集器、cron、配置、数据库内容、Go运维二进制或Gate。
4. 启动后核运行/proc与磁盘新SHA、服务节拍、REST/WS/行情与TLS错误、面板401与新静态件；前后副本对照，不把自然采集时间和新心跳误认资金漂移。精确清理本批远端临时目录，保留旧件回退。失败保留现场，不自动撤单/回滚。
5. 拟用回退目录 `/opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/`，分别保留三件旧文件和SHA清单。若后续获单独回滚同意，停对应服务，把核对旧SHA的备份复制到目标同目录stage，再原子rename并启动验证。实际完整命令在财务基线齐备时一起报备；本目录尚未在生产创建。

## 已知未决事实

07:25只读核查：real PID2994416、dashboard PID3059329、collector PID2976573，均active/running、NRestarts0；real运行/磁盘旧SHA一致。最近心跳0仓、权益约762.74，但不是数据库财务验收。

KORU手动平仓后日志仍反复提示 `reduceOnlyCanceled` 状态未识别且没有更新trade/streak。该问题未包含在用户此次明确要求合并的nonce与入场/面板时窗两项中；本批不清除其记录、不伪造已平账。部署前后须保留同一未决身份，不声称“所有交易问题已修好”。

本轮不启用子代理、不读取凭据、不手动补单，不把用户批准合入/部署扩大成未明示的生产读库或自动回滚权。


## 已授权副本核查与最终执行清单

用户明确“允许本批前后取副本核查并清理”。本轮仅源库mode=ro连接执行SQLite backup；没有直接查询原库，没有上传发布包、停启或替换生产文件。

[副本校验结果](nonce-entry-clock-release-20261102/baseline/verified-baseline.json) / [远端哈希与服务元数据](nonce-entry-clock-release-20261102/baseline/remote-manifest.json) / [远端清理回执](nonce-entry-clock-release-20261102/baseline/cleanup-result.json)。原库/压缩副本均保留在本批本地scratch用于发布后核对，不进Git。

- RAW：26,632,192 bytes，SHA256 `114f4b67815e60e14be422539c29a537fc13692896ad618d3b4d7dc09f119f19`。
- GZIP：4,084,455 bytes，SHA256 `8d5f899ddef8f66c4ba2e9048444d2539e6aadd99f1301c50d91e3529f250322`。本地两层逐项一致，PRAGMA integrity_check=ok。
- 副本权益/仓位同拍 `2026-11-02 07:51:19 UTC`：equity=capital=762.743071，持仓批次仅一行 `__FLAT__` / 0，exposure_pct=0。
- peak_equity=805.651642；kill_switch_stopped=0、reason空；consecutive_losses=0；day_start_equity=762.25447、daily_anchor_day=2026-11-02。
- Gate OFF，B=0.2571，asof=2026-11-02 06:00:00，needs_human=false；仅表示该门禁状态，不表示所有开仓条件放行。
- 在途开仓、止损inflight、pending_sl_cancel、sl_cloid键均0项；外部平仓未决恰1项 `external_close_pending_KORU`，原始quantity25.5、entry11.918、risk_streak_before0、risk_row_before28；最新trade仍10-30 AMD，总28行。未决记录反映先前手动平仓待补账，不能声称交易账已完整。
- real仍PID2994416，运行/proc与磁盘SHA均 `f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56`；dashboard PID3059329、collector PID2976573，均active/running、NRestarts0。
- 连接初次在SSH banner阶段超时，未执行远端命令；显式HTTP CONNECT 7897恢复。首轮SCP 90s超时、不完整文件不验收；同一远端快照重传成功，未为重试重新读取源库。失败记录与重传0退出码保留。临时目录 `/tmp/xnlh-nonce-entry-clock-20261102-8b434e9-baseline` 已精确清理，返回CLEAN。

### 原三件执行草案（实际范围以文末real-only收据为准）

1. 用本批已获准的只读副本授权刷新部署前基线，确认完整批次仍空仓、资金/风控无异常变更；KORU未决只允许last_query等查询节拍变化，原有订单/持仓/风险归属不能消失或被重置。实际仓位、风险或旧文件发生不符合基线的漂移则停下，不清状态、不下单。
2. 上传本批三件包到专属目录 `/tmp/xnlh-deploy-nonce-entry-clock-8b434e9`；复核gzip与tar及成员SHA/字节数/普通文件身份，禁止多余成员和链接。先读取得到实际UID/GID/mode，备份三件至 `/opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/` 并核原件SHA；real保持root:root 0755，面板两件保持原admin:admin 0775，不借本批改权限政策。
3. 分别创建各目标同目录stage，逐件核新SHA。停服前刷新MainPID，再断言/proc与磁盘real和面板两件旧SHA均与上表相同。仅停止real与dashboard，确认real inactive、MainPID=0、无残留，再逐件同目录原子替换。
4. 启动real与dashboard，核active、real运行/proc与磁盘新SHA、参数签名bd92ed9d、独占锁、行情与REST/WS、首个及后续心跳、面板401与静态新件SHA；collector不停止、不重启。取发布后只读副本下载，与刷新前基线比较资金、风控、完整持仓批次及未决身份；KORU问题仍须作为已知未决记录，而非伪造成已结账。
5. 核验通过后清理本批专属上传/副本目录和残留stage，保留回退件；失败保留现场，不自动回滚。真实部署与批准时刻写DECISIONS和看板，本轮尚未执行本步骤。

<details>
<summary>原三件回退草案（未执行；本批real-only实际回退见文末）</summary>

### 原三件回退命令

回退前刷新服务与三件文件状态；若已换新，则停real与dashboard，将核实旧SHA的备份恢复到同目录stage再原子rename。命令须按成功部署时实际备份位置执行，任何哈希不符立即中断：

```bash
set -euo pipefail
b=/opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9
sudo -n systemctl stop xnlh-real xnlh-dashboard
sudo -n install -o root -g root -m 0755 "$b/bin/xnlh-real" /opt/xnlh/bin/.xnlh-real.rollback-8b434e9
sudo -n install -o admin -g admin -m 0775 "$b/quant/dashboard/static/js/panel.js" /opt/xnlh/quant/dashboard/static/js/.panel.js.rollback-8b434e9
sudo -n install -o admin -g admin -m 0775 "$b/quant/dashboard/templates/terminal_v6.html" /opt/xnlh/quant/dashboard/templates/.terminal_v6.html.rollback-8b434e9
printf '%s\n' \
 'f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56  /opt/xnlh/bin/.xnlh-real.rollback-8b434e9' \
 '9fbae3aa1fefb859fc8dd98e3eefd977d193cd542c0238241835c9306c5697fc  /opt/xnlh/quant/dashboard/static/js/.panel.js.rollback-8b434e9' \
 '8d06b5a5349f69158d5127e24eaf839e0c853fb3899f6eb2afa3107208cdaba2  /opt/xnlh/quant/dashboard/templates/.terminal_v6.html.rollback-8b434e9' | sudo -n sha256sum -c -
sudo -n mv -T /opt/xnlh/bin/.xnlh-real.rollback-8b434e9 /opt/xnlh/bin/xnlh-real
sudo -n mv -T /opt/xnlh/quant/dashboard/static/js/.panel.js.rollback-8b434e9 /opt/xnlh/quant/dashboard/static/js/panel.js
sudo -n mv -T /opt/xnlh/quant/dashboard/templates/.terminal_v6.html.rollback-8b434e9 /opt/xnlh/quant/dashboard/templates/terminal_v6.html
sudo -n systemctl start xnlh-real xnlh-dashboard
```

随后再次核服务状态、新PID实际/proc旧SHA、心跳、参数签名、前后副本与collector未变；systemctl命令0退出不替代服务验收。上述回退目录目前尚未创建，也未运行任何sudo或停启。

</details>


## real-only实际部署完成收据

- 批准人user，原文“执行 real 部署”；授权留底时间 `2026-11-02 08:23:30 UTC`（机器记录时间，非臆造用户消息发送时间）。生产副本授权沿用本批“允许本批前后取副本核查并清理”。实际只上传/替换real，未上传面板包、未停启dashboard或collector，未修改参数/Gate/cron、未补单或回滚。
- 来源 `8b434e9a9e5cae9684a0c061b26e6ae6530fce61`，已随main@24dcfbc合入；构建时干净，联合13/13与Rust430项通过。前后记录仅文档，业务源码与8b434e9无差分。
- 单件RAW SHA256 `6cfdbae3cae1289506c6574a1d23ad4773abf935e9a00ab8dd5a1e65d553e189` / 7,611,512 bytes；GZIP SHA256 `66fc40e74d02d9476cf10cdecba82aadecf9102016193cc1886ec57b4927b498` / 3,574,576 bytes。gzip和解压stage两层均核实。
- 停服前两次刷新PID并硬断言运行/proc和磁盘旧SHA `f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56`；旧件已按相同SHA备份至 `/opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/bin/xnlh-real`。
- 已验证root:root 0755的目标同目录stage、同一文件系统；systemctl stop之后实测inactive/dead、MainPID=0、pgrep无残留，再mv -T原子替换，仅启动real一次。未手工强杀、未自动回滚。
- `2026-11-02 08:25:59 UTC` 新real启动，PID **3068210**；08:26:11与08:34:51运行/proc和磁盘SHA均为6cfdbae3…，active/running、NRestarts0。独占进程锁成功，5标的载入，Hyperliquid WS连接并订阅AllMids；REST状态/行情同步后产生08:26:11首个及08:33:43/08:34:17/08:34:50连续心跳；参数签名仍 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`。所检新启动日志无panic/[ERROR]/Invalid nonce；没有通过手动试单验收未来订单。
- dashboard保持PID3059329/原启动时间/NRestarts0，collector保持PID2976573/原启动时间/NRestarts0；面板JS仍9fbae3aa…、HTML仍8d06b5a5…，前后SHA相同。因此面板时窗文案修复仍待另发，本批不把整个前后端任务写成全上线。
- 初次切换阶段直接退出0；后检两次SSH banner超时都发生在远端命令执行之前，保留255退出收据。通过既有10808 SOCKS入口继续只读后检/副本下载/清理，未再次停启或替换real。

### 实际前后副本

| 项目 | 切换前下载核查 | 部署后下载核查 |
|---|---|---|
| 最新权益/仓位同拍 | 2026-11-02 08:22:58 UTC | 2026-11-02 08:34:47 UTC |
| equity / capital | 762.743071 / 762.743071 | 762.743071 / 762.743071 |
| 完整持仓批次 | FLAT / 0 | FLAT / 0 |
| peak_equity | 805.651642 | 805.651642 |
| 熔断 / 连亏 | 0 / 0 | 0 / 0 |
| day_start / anchor | 762.25447 / 2026-11-02 | 相同 |
| Gate | OFF / B0.2571 / asof06:00 UTC | 相同 |
| trades记录数 | 28 | 28 |
| 外部平仓未决 | KORU 1项 | 同一项，原归属不变，仅last_query自然推进 |
| RAW SHA256 | `82439a0495a2584ccf1650fcf3d7938ff5ec4baf9ec6b9f74b415402fcc48129` | `de2ff44f898e647ccdf75ea0439b77f1398c411e591424176964793c1c5f4ba7` |
| GZIP SHA256 | `588e6b65f3748f1324b4b817f0c13a0bc23307000ee1e648290058b89197fc84` | `db41ff713de190165cf3676a9fb90790c5bebcf0824bfa311930a5b63c6c05ea` |

前后下载、两层摘要、本地immutable只读复查及integrity_check通过。替换前还在远端只读副本中进行即时cutover状态断言，不能因先前副本较早而跳过。上述资金数是数据库/账户权益快照，不等于KORU交易已结账；`reduceOnlyCanceled`未知对账仍保留，未擅自补账或改连亏。

`2026-11-02 08:35:12 UTC` 专属 `/tmp/xnlh-deploy-nonce-entry-clock-8b434e9-real` 七件允许文件精确清理、目录删除且无stage残留，返回CLEAN；/opt旧real回退保留。本地前后副本为本批核查证据，保留在scratch，未入Git。

[执行授权](nonce-entry-clock-release-20261102/real-only/execution-authorization.json) · [前检](nonce-entry-clock-release-20261102/real-only/before.json) · [实际切换](nonce-entry-clock-release-20261102/real-only/switch.json) · [后检](nonce-entry-clock-release-20261102/real-only/after.json) · [下载后本地复核](nonce-entry-clock-release-20261102/real-only/download-after-verified.json) · [清理](nonce-entry-clock-release-20261102/real-only/cleanup.json)。重试失败与原始进程输出压缩件、执行入口同时归档。

### 本次有效回退（只回退real，需用户另行明确授权）

以下命令仅报备，未执行。回退前核备份SHA与当前运行/磁盘版本，停real后确认PID=0、无残留，再按同目录stage核旧SHA后原子替换；dashboard/collector不在本次回退范围：

```bash
set -euo pipefail
sudo -n test "$(sudo -n sha256sum /opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/bin/xnlh-real | cut -d' ' -f1)" = f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56
sudo -n systemctl stop xnlh-real
test "$(systemctl show xnlh-real -p MainPID --value)" = 0
! pgrep -x xnlh-real
sudo -n install -o root -g root -m 0755 /opt/xnlh/backup/deploy-nonce-entry-clock-8b434e9/bin/xnlh-real /opt/xnlh/bin/.xnlh-real.rollback-8b434e9
printf '%s\n' 'f288a940c2136f6b49a4da1a72ecf992911d0e93264bfe57401c8e2a0d403b56  /opt/xnlh/bin/.xnlh-real.rollback-8b434e9' | sudo -n sha256sum -c -
sudo -n mv -T /opt/xnlh/bin/.xnlh-real.rollback-8b434e9 /opt/xnlh/bin/xnlh-real
sudo -n systemctl start xnlh-real
```

命令后仍须验证/proc与磁盘旧SHA、服务心跳、参数签名和获准副本基线。回退至旧real会重新带入nonce与延续信号入场缺陷，应按当时事件再决定，不能自动执行。
