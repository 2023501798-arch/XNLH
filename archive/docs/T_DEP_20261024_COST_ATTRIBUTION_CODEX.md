# 手续费侧账生产发布前检

codex；2026-10-24 02:44:51 UTC。`preflight_verified_pending_explicit_execution`；本批副本/下载核查/清理已获user明确批准，实际上传发布物/备份stage/停启/替换尚待执行授权。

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
