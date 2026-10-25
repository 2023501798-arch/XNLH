# 本金候选只读评估：生产部署执行收据（codex；2026-10-25）

## 批准、来源与边界

user依次明确“合入 部署”“允许本批前后取副本核查并清理”“执行本批 real 部署”。批准原话见本会话，执行前检实际05:06:49 UTC；无可核实消息精确秒数不伪造。以下全部精确时点为UTC。

来源已合4ec4fa36bf0a6a233aa3db2084d3d896dc030c77；业务测试源4839c14376ba862c34db20fda4e1f365c1e5454f。同源业务目录差分为空、构建时完整源干净。复用同源最终13/13/数字0与584 Rust、13新增测试；本轮只部署，不重复门禁或改源码。

仅替换并停启real：旧5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c → 新ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e；新件7,606,840字节、gzip 3,572,250字节/79a0e1cc85fdb2acf3065b4f3ec9c56bb725cd6014dbd01d4310f0e251665c0c。不动ops、其他服务、service配置、cron、Gate或策略/阈值，不启用NAV/本金消费。

## 实际阶段与身份

- 05:06:49核原real active/PID2852486/NRestarts0，运行磁盘旧SHA一致，原cmdline与ops一致、无run_daily。刷新即时授权副本并验证空仓/风险后才上传。
- gzip+scp -O -C上传，压缩/解压双SHA及新件大小断言通过；同目录stage775/admin:admin。旧件备份 `/opt/xnlh/backup/principal-candidates-20261025-4ec4fa3/xnlh-real`，完整旧SHA复核通过，未清历史备份。
- 05:09:07确认停服inactive/MainPID0；停服中又取授权backup、下载本地双层摘要及空仓/风险核对后，复核旧件/备份/stage再同目录mv -T替换。
- **05:09:37启动新real，PID2855416**，active/running/NRestarts0；运行/proc/PID/exe与磁盘严格同新ad5ec661。stop→start约30秒。
- ops始终d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f；dashboard2637525与collector1755712未重启。
- 原始cmdline摘要前后同208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d；启动参数签名仍bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85。两种算法不混比。
- 独占real_engine.lock取得成功；REST元数据138 HIP-2/10 HIP-3 DEX/5池标的载入，WS连接并订阅AllMids；按既有启动路径设置5标的2x isolated。05:09:48同步360 bars并落5条信号，Gate CLOSED/ON拦新仓；不是人工试单或新调参。
- 已见05:09:48、05:10:21、05:10:52连续心跳785.76/0仓。后台starting是现行5分钟启动间隔，不改调度加速验收。

## 即时前、停服中、部署后副本

均源库mode=ro的SQLite backup、gzip+scp下载，两层SHA一致、完整性ok；本地mode=ro&immutable=1检查前后原副本SHA不变。

| 副本 | 最新权益/完整持仓时间UTC | raw SHA256 | gzip SHA256 |
|---|---|---|---|
| immediate-pre | 2026-10-25 05:06:47 | `c2feeff3fc6518408981a35ea07357b21b15429f68f1ffbd1b0803455e2ddcf4` | `ed12ff76d097779765bd8f2ee2bd650b8f5fa9abd768f02dad5c7f673bf48019` |
| stopped | 2026-10-25 05:08:55 | `d26b43620d25199114cac8c64740ddc4a142c386802277301239776e6b4355c8` | `30c08f713255d591bbd3db2afd1a71a015e66e09da96edb4d88e77e3bca0ab7c` |
| post | 2026-10-25 05:10:18 | `ad917dc637c65a6748e6426488f14b3ab963e7882ce13f9dbe711f4e2beb39ac` | `37b41485293fb91f2bc5eb763f1e9492e903c04b3de55a0978208a21affdb385` |

- 各副本equity=capital785.76031、positions0、完整同批唯一__FLAT__/size与notional0；peak805.651642、day_start785.76031、anchor day2026-10-25、连亏0、kill0/reason空、exposure0、在途/SL键0。
- Gate原始JSON逐字未变：ON、实际asof2026-10-24 06:00:00 UTC、b_now0.1429、drop_pp-8.6、needs_human=true。没有强开或重新计算。
- trades20条未新增，停服→部署后逐行内容一致；已存在267条cost revisions与claims0逐行一致。即时前266→停服267是旧后台自然轮转在停服前追加，不是本金投影改写。
- 启动原有维护清理137条过30日持仓快照，event_log/archive行数9/5523未变，并继续写入新快照/行情/信号；不能把资金风控不变等同整库无写入。
- 未见nav_/cashflow_/peak_nav/day_start_nav键，risk_decision_audit表仍未创建；无真实退出，不补造审计。账面无在途不升级为交易所实时绝对无挂单。

## 自然后台与最终核查

- 05:15:06 UTC首轮自然NonFunding摘要已出现：`principal=observations=0 kinds={} directions={} assets={} gaps=[]`，并明确 `counts are observations, not unique events; no financial coverage/totals; risk_eligible=false; NAV inactive`。本轮空窗口不包装为本金为0或全部历史无本金事件；未启用NAV。
- 摘要batch `1306575d35206e4aebb173560be5d92cc1b41521d4cebee6459a41c81822b90a` 与部署后授权副本中唯一保存行内容SHA、source、window及collected_ms完全一致；该实际raw页为[]、unifiedAccount、QueryComplete。只核该有限观察窗口，不授予财务最终性或本金消费资格。
- 05:15:06最新账本/持仓仍785.76031/空仓，前后风险/Gate/无NAV键一致；副本总证据456、events0、cost revision268/claims0。此前267条revision完整前缀与20笔trades逐行保留；新增revision来自后台自然采集，不是本金投影回写。
- 最终副本原件SHA256 `559f2254e08126bc78a30106f82011b0e0f14f34b9178dc1011b28290bd5486a`，gzip `0a241b059af096933049145a7882ee879da26ac7b54e32a6210f85dbcda19d48`，双层核验/完整性/只读不变性通过。无真实非空本金事件及新成交，相关验收继续待自然事件。
- 05:17:19 UTC最终清理前再次核新运行/磁盘SHA、775/admin:admin、ops旧SHA与旧备份sha256 -c通过，无stage残留。只逐件删本批临时副本和上传物再rmdir，返回CLEAN_AND_FINAL_SHA_VERIFIED。real仍PID2855416/NRestarts0，dashboard2637525/collector1755712与启动时间未变。
- 覆盖本次启动周期/行情同步、持续心跳、首轮自然NonFunding及前后账本；没有等待下一自然整点，不冒称新真实入出金或成交路径已验。此取证窗口未见panic/ERROR/TLS或证书错误。
- **状态：deployed_verified_pending_docs_merge**。旧real备份保留；执行记录已在独立分支留档，未自行合main。

[执行收据索引](PRINCIPAL_DEPLOY_20261025/execution-index.json)｜[原始收据与脚本](PRINCIPAL_DEPLOY_20261025/execution-receipts.tar.gz)。

## 回滚留底

旧real备份保留；本地守卫模板已bash -n验证但未执行。命令：`wsl -d Ubuntu-24.04 bash /mnt/d/XNLH/scratch/deploy-principal-candidates-20261025/rollback-real.sh --execute-approved`。只有备份旧SHA正确、线上仍本批新SHA才恢复旧real并停启该服务，不恢复数据库/ops。回滚另需用户明确授权，不自动执行。

执行入口复用上一已归档单件发布脚本，做本批固定路径/哈希/新日志起点绑定，AST检查后本地执行；源码摘要与绑定元数据均留档。没有往服务器放脚本、没有在云端git pull或修改配置。

生产数据库仅本地scratch留存，不入Git；最终归档含阶段原始日志/直接退出码、去账户化副本分析、执行源码/回滚模板。无手动开门、转账或试单，没有执行回滚。
