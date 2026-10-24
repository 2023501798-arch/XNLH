# 旧归档兼容补发布准备（codex）

2026-10-24 UTC；用户明确“合入，并且发布”。main与origin/main已快进4cfc2babd09cd31ce71e0717b8902cb6bf181463。复核受测业务06c8080与候选quant-rs零差异、全量13/13直捕0及日志SHA、产物SHA，未重复全量。

## 发布物与隔离验证

仅发布real；SHA256 `8e07f7e930d2402642ed456d98f828f67d4966cfdbd9fcfc8251c71173db0601`，7429624字节；gzip SHA256 `317c74b1b6af08dc31a2113f7565eb6302be3592db3810383c4cc360d0956eab`，3500993字节。干净固定源码worktree核对git diff为空后移除；禁网、屏蔽.env、私有数据目录--once --dry-run退出0，预期取数未知触发fail-closed，不冒称真实账户验证。

## 当前现场（只读服务与日志）

06:33:52 UTC real active/PID2815171/NRestarts0，运行磁盘同a172ce8f；ops d8df08e5，dashboard/collector原PID与启动时间不变。最新日志06:33:49资金785.76/0仓，06:30巡检OK；费用SQL缺timestamp错误仍持续。此处来自日志，不是新数据库财务基线。

## 待批边界与后续

新一轮生产数据库.backup/下载/核查/清理单独授权尚未收到，未读新生产数据库，未上传、stage、备份远端程序、停启或替换。授权后核查完整基线并报备固定清单，再按AGENTS §3 Ask First 3取得执行确认。计划仅real，回滚锚点为当前a172ce8f；新备份目录拟/opt/xnlh/backup/cost-legacy-20261024-4cfc2ba，rollback.sh尚未安装或执行。

发布验收必须看到后台真实周期成功落费用head且不再报旧SQL错误，原资金/风控/池/成交与legacy schema无漂移。空仓未分配通过不等于非空真实成交费用验收。主仓用户原有两项删除保留。

## 新前基线取证完成（2026-10-24 06:37:56–06:37:58 UTC）

user明确“允许本批前后取副本核查并清理”。原库mode=ro .backup、gzip+scp -O -C；原件17584128B/SHA9a0f9df5f46f851c3733e9b6eed8dd13e95e5b93e85d82ead23ec207d4e629a3，压缩2652167B/SHA4419cfc556444de0e06b3e9bc8cae9809707cab7fd528b541c5956e8fb68498d。两级远端/本地一致、integrity ok，原副本只读核查后SHA未变。远端专属preflight目录已清理并返回CLEAN。

最新equity/完整持仓批次06:37:32 UTC：capital/equity785.76031/账面0仓，连续equity间隔34/30秒；peak805.651642，kill0/reason空，连亏0，当日基准785.76031，anchor2026-10-24，敞口0，未决键0。Gate ON/asof2026-10-23 06:00:00/b_now0.0857/needs_human true；成交20笔，池5标的未变。三张费用表0行、原始证据186批/0events；旧archive schema六列无timestamp，保留实证缺口。

服务real旧PID2815171/运行磁盘a172ce8f同SHA/NRestarts0；ops d8df08e5、unit ec96015e、参数cmdline208b6704均未漂移，其他两服务原PID保持。资金与挂单仅为账面副本结论，不冒称交易所实时全量。

### 固定执行清单（尚未执行）

1. 切换前刷新旧PID/运行与磁盘SHA、unit/cmdline、无run_daily及新副本；任何漂移退出中止。
2. gzip+scp上传固定普通成员载荷，逐层SHA校验；备份当前real和byte-identical ops与manifest/守卫rollback.sh到/opt/xnlh/backup/cost-legacy-20261024-4cfc2ba/。
3. 同目录stage校验；新副本无漂移后仅stop real，确认inactive/MainPID0无残进程，核 stopped副本后mv -T替换并start real；双通道新SHA及其他服务不变核验。
4. 首周期/新心跳/自然后台费用head与SQL错误消除验收；前后副本财务/风险/池/成交/旧schema比较，临时目录/stage精确清理。失败保留现场，不自行回滚。

回滚命令：`sudo -n bash /opt/xnlh/backup/cost-legacy-20261024-4cfc2ba/rollback.sh`，恢复本批旧a172ce8f/byte-identical ops并仅重启real、不恢复数据库；回滚尚未授权，脚本仅本地渲染/语法检查，SHA097ce9c1b4649947151b9b857d578e763319835fca1b98f45d75af5e0b3ed728。

当前前基线与固定清单齐备；待用户“执行本批 real 部署”才上传/stage/停启/替换。执行时仍强制复查即时基线，不能把本条较早副本当实时保证。

## 生产切换与验收完成（2026-10-24T06:55:03.381583+00:00）

user在完整报备后明确“执行本批 real 部署”，授权按固定源4cfc2ba/新real8e07f7e9执行；批准记录见JSON，回滚未获批亦未执行。切换前即时pre/ready/stopped副本/旧PID/运行磁盘SHA/unit/cmdline复核通过，gzip+scp载荷两层校验、三普通成员/逐件SHA、旧real及byte-identical ops备份、守卫rollback与同目录stage验证后，仅停止real并确认MainPID0及无残进程，再mv -T替换与启动。

- 新real启动 **2026-10-24 06:47:25 UTC**，PID **2822659**；运行与磁盘SHA均为`8e07f7e930d2402642ed456d98f828f67d4966cfdbd9fcfc8251c71173db0601`。末次核验2026-10-24 06:54:23 UTC active/NRestarts0，ops/其他两服务PID与启动状态未变。
- 参数签名bd92ed9d不变，独占锁、5标的、REST360 bars、WebSocket与785.76/0仓心跳正常，Gate仍ON拦新开仓；启动后自然cron已见OK。严格UTC前缀日志筛选无panic/ERROR，不把旧日志算新验收。
- 原始账户证据增至 **189批**，事件仍0；自然后台写入 **1个head / 1个revision**，当前空账户明确Unallocated。旧`no such column: timestamp`和cost unavailable/retry错误在新启动后的日志中未再出现。旧六列archive schema未迁移或补造时间。
- 前/停服/后/自然侧账副本两层摘要及integrity通过。资金785.76031/空仓/峰值805.651642/kill0/连亏0/Gate ON及全shadow、池、成交逐行一致；启动清理440条快照，逐条均过30天，共同快照未变，归档新增0。
- 暂存目录和stage精确清理，旧real a172ce8f/ops d8df08e5及manifest/守卫rollback保留在`/opt/xnlh/backup/cost-legacy-20261024-4cfc2ba`。未下测试单、未开Gate、未改参数/配置，不回滚数据库。

这是费用侧账旧结构阻塞的上线修复验收；无真实非空成交，不能写成实际成交手续费全流程已验。资金费、迟到最终性、净PnL消费与现金流风险政策保持后续，EF-03/04总项不自动勾完。最初本地可选查询误用trades.id已纠正，预检/验证日志保留；本轮无业务改动，无需重复全量门禁。操作器与收据全文归档后删除临时脚本。
