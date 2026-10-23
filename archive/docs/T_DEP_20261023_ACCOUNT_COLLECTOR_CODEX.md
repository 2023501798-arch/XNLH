# 账户证据自动采集发布前检

- codex；2026-10-23 14:57:28 UTC；preflight_verified_pending_execution。
- user已批准“部署”及本批前后只读backup/下载核查/远端临时目录清理；最终切换待执行，未上传、停服、替换、重启。
- 来源 b9a2ba8813cde5dc04d108eba2e1b75c2159920f，固定来源工作树差分为空；quant-rs对正式受测a515078无差分。real SHA256 6a128e35a20e68ce78320f83b67535ed61d344149cd95398b4c215af2b7a8a29，7,224,344字节；gzip SHA256 e19001818235921b86d5a7c045bd943356df4fe0df04b51cd1a178d234a0f0f3，3,412,476字节。
- 正式全量13/13、直接0、188.871秒复用；禁网隔离 --once --dry-run 直接0。后者不测试后台采集。
- 现场14:53:52–14:53:54 UTC：real active/PID2699039/NRestarts0，运行与磁盘 395f09b0ea4b6abd7758b54fb0ee76264d5f4d904c4ca5d17610eb382c82fea1；ops d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f；另外两服务active。
- 最新账本14:53:35 UTC：equity/capital785.76031，完整批次__FLAT__；间隔33/30秒。peak805.651642、连亏0、kill0/reason空、day_start785.76031；Gate ON/asof06:00/b_now0.0857；未决影子键0、成交20。交易所实时挂单未核。
- 副本完整性ok，源mode=ro backup、下载双层字节/SHA相符、本地immutable只读；远端前检目录清理成功。完整基线与脚本见同名JSON。
- 范围仅real同目录stage、原件备份、原子替换、停启；创建本批临时/备份目录并传入发布物、manifest、守卫回滚脚本。ops仅备份不替换，其他服务/unit/配置/cron/Gate不改。
- 新运行行为：无签名器后台账户证据采集，首次等待300秒、每300秒至多一任务、三源轮转；初始化证据/采集任务表。独立100ms写锁等待、有界HTTP及分页预算。证据采集不授予费用归账或资金风控可信性。仍共享宿主资源/SQLite锁，不承诺零竞争。
- 执行顺序：刷新PID与运行磁盘旧SHA/服务/最新副本→gzip传输两层SHA核验→原件及manifest/回滚留底→停real确认无进程→停服副本下载核查→仅real原子替换→启动校验新SHA/锁/WS与REST/心跳→后副本对比→至少观察首个5分钟后台任务，优先覆盖三源15分钟→清理暂存。异常停止报告，不自行回滚。
- 回滚另批：sudo -n bash /opt/xnlh/backup/account-collector-20261023-b9a2ba8/rollback.sh。仅本地准备，备份/脚本尚未写生产；恢复旧real395f09b0，ops备份与当前完全相同；不恢复数据库，不退到更老TLS产物。
- 不直接调用通用helper完整cutover（其ops/unit/直查主库超本批）；复用deploy_rust_binary.py纯守卫回滚生成器，分段执行驱动沿用前批固定身份核验/副本比较方式，在执行前复核。


## 已授权执行与验收

- **批准人及范围**：user明确“执行本批 real 部署”；授权动作与记录时刻见JSON execution.authorization。前后副本/下载核查/清理同批已单独批准；回滚未获授权也未执行。
- **切换**：旧PID2699039/运行磁盘395f09b0硬核验，原件与ops相同字节备份/manifest/守卫脚本已存本批backup。gzip及tar双层、成员与单件摘要全部核对；停real确认inactive/MainPID0/无残留，停服副本核查后仅real原子替换。
- **新运行版本**：2026-10-23 15:01:39 UTC启动，PID2706248/NRestarts0；截至15:09:02 UTC仍active，运行/磁盘均6a128e35。opsd8df08e5及dashboard2637525/collector1755712的PID/启动时间/状态未改。
- **启动链路**：独占锁、参数签名bd92ed9d、五标的、现有2x isolated启动设置、REST 360 bars同步、WS及连续资金心跳通过；15:05:01自然巡检OK。仅新启动后带UTC时间戳的日志用于归因，不将混合缓冲旧行冒称新错误。
- **账本核查**：前检、即时pre、ready、stopped、post、first-source共六份只读副本，全部下载gzip/原件两层SHA/字节核对、完整性及只读核查。资金785.76031/账面空仓/peak805.651642/连亏0/kill0/Gate ON/未决键0；成交、池和全shadow逐行不变。575条维护删除均超过30天，共同快照未改，event归档0。
- **实际采集首轮**：15:06:52 UTC userFillsByTime得到QueryComplete、issues空、failure null、records空。1原始批次/1任务/1证据checkpoint/3观察状态；首次窗口从启动前24h锚点起的一小时，事件0。原始批次、任务与进度已同事务落库。不是整天历史完整或实际费用正确性的证明。
- **证据边界**：Funding与NonFunding首轮尚未到本次观察窗口，随正常五分钟轮转继续；明确保留未验证，不为赶进度手动触发/改间隔。实际非空流水身份/费用分配/资金风控政策仍未启用或验证，不计作已完成。
- **清理与回滚**：15:09:02 UTC远端专属暂存与stage确认无残留，原件及守卫脚本保留。本地一次性执行脚本在全文归档后删除；发布物、原始日志及副本保留scratch用于追溯。未实际回滚。
