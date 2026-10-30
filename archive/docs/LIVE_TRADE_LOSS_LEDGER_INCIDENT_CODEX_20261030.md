# 2026-10-30 实盘止损成交漏记修复

执行者 codex；事故分支 codex/T-FIX-20261030-live-trade-loss-ledger，基于 origin/main@02defae029543373289d80b304c9014b42d94b31。M3 已暂停，未带入本批。
用户要求核查昨晚实盘与缺失亏损详情并修复，并在本次副本核查问题中明确要求直接执行。只读备份、下载核对和临时目录清理已按本次授权完成；合入和生产替换仍未执行。

## 1. 真实事故

2026-10-29 16:00 UTC 开仓 AMD、CRWV、NBIS 多头；三笔交易所止损随后均真实成交。
服务未宕机，错误为已成交止损单查询使用入场校验，遇 reduceOnly=true 返回：
owned stop status unknown: entry order cannot be reduceOnly，继而 No trade/streak update。
每约30秒重试；18:00起日志确认未决外部平仓阻止新开仓。

| 标的 | 数量 | 开仓价 | 真实平仓均价 | 平仓时间 UTC | 毛盈亏 | 实际开平手续费 | 扣实际手续费后金额* |
|---|---:|---:|---:|---|---:|---:|---:|
| NBIS | 1.76 | 177.9 | 173.61 | 2026-10-29 17:14:36 | -7.550400 | 0.053450 | -7.603850 |
| AMD | 0.546 | 574.93 | 565.93 | 2026-10-29 17:15:42 | -4.914000 | 0.053818 | -4.967818 |
| CRWV | 4.91 | 63.975 | 62.287 | 2026-10-29 17:41:12 | -8.288080 | 0.053562 | -8.341642 |

*仅列成交与手续费，不把未分配资金费伪造为零。实际手续费来自7条稳定成交ID的账户证据；NBIS止损同毫秒分为0.35与1.41两笔。金额为USDC。
三笔毛亏合计20.752480，实际手续费0.160830。账户权益从785.760310到764.841172，差额20.919138；与上述金额差0.005828，未将差额未经核实定性为某项费用。

23:58:13 UTC账本：持仓完整批次为 __FLAT__，权益764.841172，连亏仍0；trades最新行仍是9月28日；3个 external_close_pending 键留存。Gate OFF、b_now=0.3714、asof 2026-10-29 06:00:00。入场未绕过Gate。
服务观测：real active、PID2976505、NRestarts0，运行/磁盘SHA aa8644abb9639f3d0d1b4b0a3b7ee7cd3c9794c743513ba81f41a852a20799e1。
日志另证挂单扫描遭429后仍继续遍历其他DEX。

## 2. 根因与修复范围

生产业务只改3个文件：
- hl-client/models.rs：订单查询增加强类型用途 Entry / ReduceOnly，兼容缺字段时默认 Entry。
- hl-client/client.rs：入场继续拒绝 reduce-only；自有保护退出必须明确 reduceOnly=true，坏类型和缺失标记拒绝。保持coin/cloid/oid/方向/数量、真实成交聚合、分页和去重校验。已触发止损的 isTrigger=false/triggerPx=0 合法；不把委托限价当成交均价。
- xnlh-real/engine.rs：入场恢复显式 Entry，自有止损核对显式 ReduceOnly；不改落账事务、风险尾部重放公式、参数、模型或门禁。
- 同一客户端挂单扫描遇强类型429即停止剩余DEX扫描，并复用5秒共享退避；拒绝把部分挂单列表当完整保护证据。

不手工写生产trades，不改连亏阈值，不从迟到费用重写即时风险口径。正常恢复仍由引擎已有原子事务写成交/风险审计/连亏并清理待核对游标。

## 3. 验证

正式回归位于既有客户端测试模块和 external_close_evidence_tests.rs：
- 已触发的多/空止损、同毫秒拆单及重复tid、真正成交价；入场误用、reduceOnly缺失/假值/坏类型、错coin/cloid/oid/方向/数量、不完整成交均拦截。
- 真正 HlClient::query_order_by_cloid → loopback HTTP orderStatus + userFillsByTime → 真实解析器，确认两次只读请求与since边界。
- 真正挂单HTTP扫描：主DEX成功、xyz遇429，只发2次；剩余DEX不再请求，退避内不再次发HTTP。
- 真正引擎+SQLite+生产解析器：三笔待核对，坏用途保留全部游标且不落账；正确回报补3条，连亏0→3；不同返回顺序仍按执行时间重放；再次运行和重启不重复，恢复不发新订单。

已对本次下载副本的独立复制件执行相同恢复：20→23条成交、连亏3、三个pending清零，原始副本摘要不变；正常UTC跨日初始化按实际权益运行，事务前后的权益/峰值/熔断/Gate基线不变。
恢复后的真实Flask /api/trades 返回三笔完整亏损与手续费，HTTP200；接口前后复制件摘要不变。面板源码不需更改。

保留现行风险费用约定：恢复行使用配置taker估算，净盈亏/手续费分别为：
NBIS -7.60360455 / 0.05320455；AMD -4.96757022 / 0.05357022；CRWV -8.34139539 / 0.05331539。
这与上表真实手续费口径区分，不将两者说成完全相等。

初次全套Rust回归为客户端60+3通过、引擎334通过/1失败（既有 principal_real_worker_reports_candidate_boundary，后台收据显示principal batch incomplete）；同源码该节点单独复跑通过。后续工作区验证保留真实完整结果，不覆盖这次失败。

## 4. 取证与交付边界

原始SQLite副本23154688字节，SHA256 38e8c387d119459385ae1bb1497b93d933b7a199623c4288f0bd876152eea36d；
gzip 4288784字节，SHA256 73c6374690e75f89a6ba566dc44fe6504939e2d5e7aeeb1ff782cc319a73fe2d。
远端两级摘要与下载一致，integrity_check=ok，远端本批目录已删且确认CLEAN。
原始日志、三份免签订单回报、本地副本、离线恢复复制件在ignored scratch/incident-20261030-trades，仅归档脱敏总结。
没有连接生产写账、下单、停启服务或替换产物；本地恢复不能冒充线上已经补记。
## 5. 最终验证与待执行上线清单

固定业务提交 3d5803b1194e375932ca2f63971ba5382fdbf07a；标准完整命令 python quant/scripts/code_check.py --full。
13/13 PASS、真实 proc_returncode=0、236.38秒（外部单调见[直接收据](live-trade-loss-ledger-20261030/full-gate-receipt.json)）；TESTS 769 passed / 5 skipped。5项分别是3个既有种子/归档cleanup依赖和2个Node不可用的双端渲染测试，不写成覆盖通过。
Rust整个工作区593项通过；check/clippy/fmt均通过。三个当前源码release重建通过，未把M3缓存当主干修复产物。
[原始完整摘要](live-trade-loss-ledger-20261030/full-gate.log.gz)、[工作区验证](live-trade-loss-ledger-20261030/rust-validation.json)、[Flask离线验收](live-trade-loss-ledger-20261030/offline-dashboard-verification.json)已归档。
受测业务指纹无变化，现用Go工具恢复到门禁前摘要；门禁源码/断言未改。
源码按Rust评审清单集中复核，未新增契约豁免；未启用子代理，不冒充独立审阅。

发布物仅计划替换 xnlh-real：
- [发布清单](live-trade-loss-ledger-20261030/release-manifest.json)，原件7609656字节，SHA256 a12c54b225efcdf3fc613033df0cb83173adc4f71369a1ce5a7cb92e4c5d0cb9。
- gzip3573737字节，SHA256 a198653f6900fee9b5ab9d48f079f2c4a48723171f0145287ba1cb1a4b6d5a11，解压回环一致。
- 本地 --help 通过，并执行了启动前参数哈希断言；新包仍在本地，未上传。

同一事故授权范围内另取未覆盖初始证据的新副本；远端临时目录再度清理确认CLEAN。
[新前基线](live-trade-loss-ledger-20261030/predeploy-baseline.json)：最新权益 2026-10-30 00:28:42 UTC，capital/equity764.841172、完整批次FLAT0仓；peak805.651642、kill0/空reason、consecutive_losses0；正常UTC跨日后day_start764.841172、anchor2026-10-30；Gate OFF/asof2026-10-29 06:00；pending仍3、trade仍20。
00:26:36 UTC另核real active/running、PID2976505、NRestarts0，磁盘与运行摘要均 aa8644abb9639f3d0d1b4b0a3b7ee7cd3c9794c743513ba81f41a852a20799e1。

待用户一并明确批准核心查询触点、快进合入及本清单执行：
1. 合入已验收修复分支，不混入M3；执行前再断言工作树干净及业务源与上述构建一致。
2. gzip+scp上传单个real；两层SHA和文件属性核验，同目录暂存并核验，先备份当前 aa8644ab 版本与manifest。
3. 仅停止 xnlh-real；确认MainPID0和无残留实例，停服后复核旧摘要/资金/持仓/待核对游标，无漂移才原子替换并启动；不改unit、参数、cron，不停启面板/采集器。
4. 验证新PID运行与磁盘摘要一致；观察既有游标自动恢复到3条exchange_sl，20→23、连亏3、pending0；核对交易时间/价/量/账本权益/风险审计、不重复、不产生手工订单。若出现新真实交易，按真实时间增量核验，不机械覆盖计数。
5. 部署后仍用授权只读backup下载核查；日志无原entry-only错误、正常心跳；对照现有Flask只读接口（凭据未提供则不伪造认证在线核验），不手动更改生产数据库。
6. 保留旧二进制、三份证据和回退；清理本批暂存，DECISIONS登记批准人与实际执行时刻。

计划备份路径 /opt/xnlh/backup/deploy-live-ledger-3d5803b/；准备后的回滚入口为 bash /opt/xnlh/backup/deploy-live-ledger-3d5803b/rollback.sh。
回滚脚本须先验备份旧SHA、同目录stage原子替换并只停启real；不覆盖或还原数据库。该文件尚未在服务器创建，回滚需单独授权，不能把本计划写成已部署。

## 6. 已授权生产部署与真实恢复（2026-10-30）

用户在已报备清单后明确回复“部署”。批准人 user；原消息未提供可核实的精确秒数，不补造；本轮接令取证时刻00:39:46 UTC，实际切换见下表。
执行的是明确批准的生产发布；没有据此自行合入main，修复与本次记录仍在同一独立分支。

| 环节 | 实测 |
|---|---|
| 来源 | ee879633947aa8a29be9848b6d37d055dae01f3e工作树干净；与通过完整门禁/构建的3d5803b的quant-rs差分为空 |
| 暂存 | tar/gzip及内含binary gzip/raw两层均核验；旧件备份与stage逐项复核 |
| 停服 | 00:44:16 UTC，旧PID2976505退出，MainPID0、inactive、cgroup为空 |
| 停服副本 | 最新权益00:43:57 UTC，764.841172/FLAT0，20笔、连亏0、pending3；仅允许正常last_query重试时间变化，执行身份/风险边界保持 |
| 切换/启动 | 00:44:41 UTC同目录mv -T，PID2989310，active/running；磁盘与/proc/PID/exe均a12c54b225efcdf3fc613033df0cb83173adc4f71369a1ce5a7cb92e4c5d0cb9 |
| 首轮恢复 | 00:44:53 UTC CRWV/NBIS/AMD分别Confirmed external execution、inserted=true；独占锁、bd92ed9d参数签名、行情WS连接及360 bars同步均有日志 |
| 首次后检 | 00:45:24 UTC副本23笔、连亏3、pending0；3条风险审计摘要逐一核验，价格/数量/真实退出时间/费用约定与离线恢复一致 |
| 重复周期后检 | 00:46:28 UTC仍23笔、连亏3、pending0；截至00:47:02 UTC心跳正常，启动后每标的只出现一次inserted=true，无原entry-only错误 |
| 资金与风险 | 前后capital/equity764.841172、peak805.651642、day_start764.841172、anchor2026-10-30、kill0/空reason、Gate OFF原JSON逐字段保持；无重复扣减权益 |
| 隔离范围 | dashboard2976648、collector2976573没有停启；ops/app.py/panel.js摘要及三服务命令行签名保持；real NRestarts0 |
| 留底与清理 | 旧二进制/manifest/rollback保留 /opt/xnlh/backup/deploy-live-ledger-3d5803b/；本批/tmp专属目录清理确认CLEAN |
| 文件属性 | 旧real为uid/gid1000、0775，备份保留旧属性；新stage按已报备install为root:root、0755，切换后属性复核 |

[切换收据](live-trade-loss-ledger-20261030/deployment/activated.json)、[最终副本核验](live-trade-loss-ledger-20261030/deployment/state-after-confirm.json)、[首轮至后检日志](live-trade-loss-ledger-20261030/deployment/post-start-trading.log.gz)与四份backup双层摘要已归档。
四份原始DB及压缩包仅在ignored scratch留存，不提交账户数据库；下载层与远端摘要一致，所有副本integrity_check=ok。

真实恢复行：
- NBIS：2026-10-29 17:14:36 UTC，177.9→173.61，净额-7.60360455、配置手续费0.05320455。
- AMD：2026-10-29 17:15:42 UTC，574.93→565.93，净额-4.96757022、配置手续费0.05357022。
- CRWV：2026-10-29 17:41:12 UTC，63.975→62.287，净额-8.34139539、配置手续费0.05331539。
以上为现行即时风险口径，真实费与资金费边界仍见第一节，不追溯替换费用政策。

面板验证：线上未认证/API返回401，保留认证边界；源app.py与本地整文件摘要一致。部署后真实DB副本接入原Flask /api/trades与/api/positions均200，三笔详情/零仓正确、接口前后副本摘要不变；_get_breaker_state读取连亏3。
没有读取生产凭据或执行线上认证API，未把本地test_client当线上浏览器验证。
额外risk_status请求因下载副本已超过实时新鲜度窗口返回503，原样记录；没有修改时间戳或绕过新鲜度，也不据此判定线上实时库故障。
前置核验最初在停服前因旧库尚无risk_decision_audit停下；已显式记录其不存在，部署后该表3条真实审计逐项验证，没有在旧库伪造默认表或数据。

本批未手工下单、未更改Gate/风控阈值、未覆盖业务数据库、未执行回滚；实际回滚仍须另获授权。只读副本由生产SQLite backup正常生成，业务落账全部由新引擎的已有事务完成。

## 7. 用户批准主干收尾

用户在部署验证完成后明确“合入吧”。本批快进合入范围为3d5803b修复、ee87963终验、5a91441部署记录及本次状态更新；M3未混入。业务源码与通过13/13的提交一致，当前只补文档状态，不重复生产操作或耗时门禁。
