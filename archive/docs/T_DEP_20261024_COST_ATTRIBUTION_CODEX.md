# 手续费侧账生产发布前检

codex；2026-10-24 UTC。`deployed_core_verified_cost_sidecar_blocked`：user明确执行后，real切换与核心运行验证完成；费用侧账因旧schema缺列未通过验收。下文来源/前基线/拟批准清单保留执行前记录，最新执行结果与P1工单见末节。

## 固定来源与产物

- 来源commit `b8e366e5a5f364bcdd3e87628668fd247dcb9e93`，独立固定来源工作树 `git diff <commit>` 为空、status为空；与最终受测71cd09d的quant-rs全树差分为空。文档分支仅承接已存在的状态回写，不把该文字差分声称为固定来源空差分。
- real：7427384字节，SHA256 `a172ce8ffceaab77a76931c23ef4b43e19c774339a8cfeca11bd2df1e5b774bf`；gzip SHA256 `dc216941d2687034e0e7f72f80eca8fbcc201aa878ea21bc425fb43d0064f0bb`。复用已留存精确release，不从可能漂移的共享缓存取件。
- 正式全量13/13、直接0、156.8秒原收据已核；源码相同不重复门禁。隔离无网络/空环境/私有数据的--once --dry-run直接0；该模式禁用collector，不冒称验证后台真实运行。

## 服务器实际前基线（2026-10-24 02:37:06–02:37:08 UTC）

- real active/running，PID2706248/NRestarts0，启动2026-10-23 15:01:39 UTC；运行/proc与磁盘均 `6a128e35a20e68ce78320f83b67535ed61d344149cd95398b4c215af2b7a8a29`。
- ops `d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`；dashboard PID2637525、collector PID1755712均active/NRestarts0。
- 最新账本 `2026-10-24 02:36:37 UTC`：equity/capital `785.76031`，完整持仓批次__FLAT__，近三次心跳间隔33/33秒。
- peak `805.651642`；kill `0`/reason空；连亏 `0`；day_start `785.76031`、anchor `2026-10-24`；exposure0，未决/在途/止损键0。成交20笔，最后仍2026-09-28 KORU。
- Gate `ON`，asof `2026-10-23 06:00:00 UTC`，b_now `0.0857`，needs_human true；这是持久化计算时点，不声称刚刚重算或可强开门。
- 既有账户证据：139 batches/139 jobs、3 checkpoint/3 collection_state、events0；新account_cost三表尚不存在。未核交易所实时挂单，不以账面空仓推断无挂单。
- 原库mode=ro做.backup，下载gzip/原件两级字节/SHA匹配，本地immutable只读完整性ok。远端专属前检目录已精确清理；副本留存本地。preflight目录与未来切换目录不同。
- unit SHA ec96015e…、cmdline SHA208b6704…已留存；无run_daily进程输出。实际执行第一步必须刷新PID/旧SHA及副本时效，漂移或持仓变化即停止，不沿用过期许可猜测状态。

## 拟批准的固定清单

1. 刷新运行PID/磁盘旧SHA、ops、unit/cmdline、其他服务和即时只读副本；账户基线、空仓及Gate/未决状态必须一致且新鲜；异常退出非0。
2. gzip+scp -O -C传入唯一临时目录 `/tmp/xnlh-cost-20261024-b8e366e`；外层gzip/tar与内层gzip/二进制全部摘要复核，严格普通成员清单。
3. 创建 `/opt/xnlh/backup/cost-attribution-20261024-b8e366e`，留存旧real、与当前相同字节的ops、manifest及固定SHA守卫rollback.sh；同目录暂存real，复核新SHA；这一阶段不停止旧服务。
4. 停real并确认inactive/MainPID0/无残留；取停服副本、下载核查原财务与风控状态。
5. 仅real同目录原子替换并启动；核新PID、运行/磁盘双SHA、参数指纹、锁、REST/WS和心跳；ops与另两服务保持原版本/状态。
6. 取后副本对比资金/风控/池/成交；正常心跳/维护和新侧账变化单列。观察至少一个自然后台周期：新三表与可证/未分配head/日志可追溯；没有新真实成交时不把手续费正确性写成生产事件验收。
7. 验证后清理本批临时目录/stage，一次性脚本归档后删除；旧件/回滚锚点留存。异常停止报告，不自行回滚。

前向仅real；不替换ops、不改unit/env/cron/模型/Gate。新引擎将在原成交事件附加订单归属，后台初始化account_cost_heads/revisions/claims并写侧账；未知保持未分配，旧trades/PnL/权益/连亏口径不切换。SQLite与宿主I/O仍共享，不承诺零竞争。

## 回滚报备（未执行，需另批）

```bash
sudo -n bash /opt/xnlh/backup/cost-attribution-20261024-b8e366e/rollback.sh
```

生成器来自现役deploy_rust_binary.py，bash -n已通过；恢复本次旧real6a128e35（保留已验TLS安全依赖），同时核验并恢复同字节ops备份。只停启real，不覆盖生产数据库。脚本尚仅存本地，待实际部署授权后留底生产；不得退到更早旧TLS产物。

## 权限与证据

固定执行驱动增加缺少本批明确批准即在SSH前退出的守卫，实测返回非0且未产生远端阶段日志；AST与rollback语法检查通过。不会调用通用helper完整cutover（其额外ops/unit/主库查询副作用超本批），仅复用纯回滚生成器与已审分段驱动。

本轮未上传发布物、未stage、未停服/替换/重启、未合main或执行回滚。初始文档差分/冒烟路径及可选查询字段更正的真实边界写入JSON，不改业务代码迁就。完整脚本、manifest、双层副本身份、只读实测、原始日志和烟测收据见同名JSON；本地留存 `/mnt/d/XNLH/scratch/deploy-cost-attribution-20261024/`。

## 已授权执行与结果（2026-10-24 UTC）

- user明确“执行本批 real 部署”，批准登记时刻见JSON execution.authorization；同批前后只读副本已单独授权，未获回滚授权也未执行回滚。
- 即时pre/readiness/停服副本核查后，仅real按固定清单替换停启；2026-10-24 02:58:01 UTC启动，新PID2815171/NRestarts0。运行/proc与磁盘均a172ce8f全SHA（见清单/JSON）；截至03:08:00仍active。ops d8df08e5、dashboard PID2637525、collector PID1755712未变。
- 首轮启动锁、参数bd92ed9d、五标的、REST360 bars与WS连接及连续785.76/0仓心跳正常；自然巡检03:00/03:05观察记录留存，严格按JSON实际heartbeat_tail判定，不把时间戳缺席行当新的成功证据。
- 执行期pre、pre-recheck、ready、stopped、post、sidecar六份只读副本均gzip/原件两层SHA/大小核对。资金785.76031/账面0仓、peak805.651642/kill0/连亏0/Gate ON/未决0；stopped→sidecar的trades、pool_symbols、全shadow逐行一致。
- 启动维护删除1379条快照，全部超过30天，共同快照未改；3条老事件在归档共享列逐字段完整保留。旧archive表原本没有timestamp，不能声称原事件时间完整归档；前版比较脚本直接SELECT *比较两表不同列集而失败，改为明确共享字段投影核验，不抹去旧表缺失信息。
- 本地pre比较最初被Gate对象/字符串适配差异拦住；实际Gate与前基线完全相同，修正类型后重新取pre-recheck再继续，服务当时未停止/发布物未上传。初始观察脚本转义语法错误发生在执行SSH前，修正后才采样；相关日志和脚本边界保留。
- 远端本批临时目录与stage于03:08:00确认清理；旧件、manifest、固定SHA守卫回滚脚本留底。没有在服务器手改代码/迁移schema，没有自动回滚。

## 已确认P1：费用侧账不兼容生产历史归档表

- **状态**：部署物已切换、核心运行验收通过；费用侧账功能验收失败，不标本批全通过。
- **触发/影响版本**：生产event_log_archive旧DDL无timestamp列；新建库夹具有该列。新cost模块COST_JOURNAL无条件在archive查询timestamp，导致每个成本任务SQL解析失败。影响仓内main b8e366e/成本实现793964c起及新生产real a172ce8f；旧real6a128e35没有该成本消费者。
- **位置/证据**：db.rs的COST_JOURNAL（约617–619行）及prepare_cost_work候选查询；授权副本sidecar.db精确执行同一UNION SQL得到no such column: timestamp。03:03:34起自然后台日志明确cost=unavailable/retry。新三表已创建，但heads/revisions/claims全0；不能把空表当零手续费或侧账成功。
- **隔离效果**：原始证据仍成功提交，费用计算失败未阻断心跳与核心账本；资金/风控未漂移。已验证当时空仓，未声称新真实持仓/退出已经生产验收。
- **漏测原因**：现有回归使用新建库结构，没有将实际旧archive DDL纳入真实入口回归；这是本轮codex验收遗漏。后续发布前检必须核对消费者涉及的历史schema，不能仅看table counts与完整性ok。
- **最小后继范围**：建议仅db.rs（含同文件正式测试），按实际schema构造兼容的只读journal；缺真实原事件时刻的归档记录保持未知，不能拿created_at伪造成交时间。当前完整新生命周期仍应能归因；旧记录/旧head的缺证据重核不能被跳过而保留假可信结论。不在生产直接ALTER TABLE或补造历史时间。
- **验收用例**：原生产旧DDL＋新开仓/平仓流水可正常归因；旧归档缺原时间明确未分配；旧可信head移入缺时间归档后应撤回可信结论并保留claims/审计；新建schema原有正反例保持；原始流水/风控/旧PnL仍不变。旧实现先复现失败，再修复与最终门禁。
- **审批动作**：后继代码合入及新产物重新部署仍须明确批准；本批授权固定为当前a172ce8f，不扩成任意修复发布。当前仅取证与登记，业务代码未再修改。
