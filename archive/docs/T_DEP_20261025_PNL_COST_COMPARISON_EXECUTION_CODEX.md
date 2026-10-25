# 退出风险与费用只读差异：生产部署执行收据

- 负责人：codex；北京时间任务日2026-10-25，以下精确时间均UTC。
- 授权：user先明确“部署”，后明确“允许本批前后取副本核查并清理”，最终明确“执行本批 real 部署”。最终指令早于本批执行前检03:56:00；无可靠消息时间戳，不伪造批准精确秒。执行阶段时间均由远端日志和本地直捕收据记录。
- 已合源码`156e2fa5d3ff5621341602cec5e8b5cf6d1769cc`；业务构建源`6d0b06a7d83cb1e803effd8f821ad68bd0089e32`。发布分支仅文档/收据，相关业务目录差分为空；复用固定源全量13/13和离线启动直接0。

## 替换与运行核验

- 新real SHA256 `5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c`，7,583,288字节；gzip SHA256 `e66610b2e03510e3629ccf8f081c06475b20e9d3be95a65709ae64f7b06c4804`，3,559,671字节。
- 03:56:00刷新运行/磁盘旧SHA、三服务、原始cmdline摘要及无run_daily；即时只读副本通过后才上传。
- gzip+scp -O -C传输，压缩/解压两级校验及长度断言通过；旧real备份到 `/opt/xnlh/backup/pnl-comparison-20261025-156e2fa/xnlh-real`，SHA `065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558`。备份与stage核验通过，不清理历史备份。
- 03:57:36确认原real停服且MainPID=0；停服中再取副本、下载校验空仓与风控后，复核旧件/备份/stage，才执行同目录mv -T原子替换；保留admin:admin/775。
- 03:58:10启动成功，PID **2852486**，active/running、NRestarts0；运行 `/proc/2852486/exe` 与磁盘real均新完整SHA。计划停服窗口约34秒。
- ops磁盘SHA仍 `d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`；dashboard PID2637525、collector PID1755712及其启动时间保持不变。
- cmdline原始摘要前后均 `208b67044d4cec9a75f7aa75e76d2be61f46fe22f962791c808ec6ca9d535c5d`；启动参数签名仍 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`，不混比两种算法。
- 启动成功获取real_engine.lock；REST加载138 HIP-2与10 HIP-3 DEX、5标的；WS连接并订阅AllMids；03:58:22同步360 bars、Gate CLOSED拦新仓、写5条信号，退出监控运行。03:58:21/03:58:54/03:59:25心跳连续，权益785.76/0仓。

## 前、中、后只读副本

均源库mode=ro执行backup、gzip+scp下载后两级摘要复核，再本地mode=ro&immutable=1只读校验，核查前后文件SHA不变、完整性ok。

| 副本 | 最新权益/持仓时间UTC | raw SHA256 | gzip SHA256 |
|---|---|---|---|
| immediate-pre | 2026-10-25 03:55:50 | `d260eedf6c792695745af6e04aa43b054435e3cd02fda2d04acb726a4b1f6069` | `76e379c69d66e5b8dbb98d22217f93580a426f12cd3f237a193f30a01274ab85` |
| stopped | 2026-10-25 03:57:26 | `7803b5d2a2622ac7c4de8fb5f6188bfdfeeaead365e81e08c7c670efccb0e88c` | `d3410c6e144defdc3a3221c8d6f976a69988db02bcd0070b2d68e36f2ebd9ab6` |
| post | 2026-10-25 03:58:18 | `5d63c40284e0366f05159af9ba2a7fbac3936e151fcfd5a36758322ae5e47c59` | `ab181cc46036207450f8e7c96b5506988551bef290bffefc833931d91fd52fda` |
| final-post | 2026-10-25 03:58:52 | `937e6629c1acb9f1354edbf96e3ebff2295e35c5b3bb2fb0ff4f1b994614fd44` | `23db175ea06ee35a404d3537c4d6be287f90a877e957a0977cf07d6a596e4098` |

- 上述副本资金/equity均785.76031、完整持仓批次唯一__FLAT__且size/notional0；峰值805.651642、日初785.76031、anchor day10-25、连亏0、kill0/reason空、exposure0、在途/SL键0。
- Gate原始JSON逐字一致：ON、asof10-24 06:00:00、b_now0.1429、drop_pp-8.6、needs_human=true。未强开或重新计算。
- 20笔trades、253条费用revision及claims0逐表内容摘要前后完全一致；439→441批证据变化发生在即时前副本以前，正常后台追加，不是此次切换回写。当前证据events0；资金费/最终性未知仍保留。
- real启动日志如实报告归档6条过30日事件（event_log15→9、archive5517→5523），清理1428条过期持仓快照，并继续追加正常新快照。不能把“金融基线不变”写成“所有数据库内容零变化”。完整对账数字见snapshot-comparison.json。
- 风险决定审计表仍未创建；无真实退出，此次无权冒称真实PnL差异/风险决定已实盘验收。未查交易所实时挂单，账面无在途不升级为交易所绝对无挂单。

## 恢复路径与边界

- 本地守卫回滚命令：`wsl -d Ubuntu-24.04 bash /mnt/d/XNLH/scratch/deploy-pnl-comparison-20261025/rollback-real.sh --execute-approved`；脚本检查新旧SHA与进程身份，只恢复本批旧real并停启real，不改ops或数据库。模板已归档，未执行；回滚另需用户授权。
- 此次仅替换并重启real。引擎按既有启动路径设置5标的2x isolated、归档/同步/记录信号；并非人工试单或人为参数切换。无其他服务/配置/cron变更，无凭据读取/输出，无回滚，无手动开门或试单。
- 原始阶段日志、Python子进程数字退出码、各副本分析、执行脚本和回滚模板随执行收据包归档；生产数据库副本仅留本地scratch，不入Git。

## 最终观察与清理

- 等待原5分钟节拍首轮后，**04:03:41 UTC** 首次输出source=userFillsByTime、revision254，并附新版 `risk comparison unavailable: "context unavailable: no uniquely owned lifecycle; account costs/funding unallocated"`；04:04:12再次同输入输出。缺证据明确不可用，不作零损益或真实退出验收。
- 04:00:01自然整点周期同步360 bars、记录信号并按Gate CLOSED跳过新开仓；截至04:04:15心跳持续、资金785.76/0仓，无本轮panic、ERROR或TLS/证书异常日志。
- 后台采集后补充副本：最新账本/持仓04:04:46 UTC，仍785.76031/空仓与同一风控Gate；证据批次442、事件0、费用revision254。原253条费用revision完整前缀保留、20条trades逐行相同、claims仍0。新增revision属于后台自然采集后的追加，不回写原决定。
- 后台副本raw SHA256 `057bc490bf8ebc0e1424e8650d427510fc1fee3b673892ac55f6776bc8dcca0c`，gzip SHA256 `c4d2554ea5ea05185ae7e6094025afc4de1c8bac4ab639ba1984849998e7ced2`，两级核对/完整性/只读文件摘要均通过。
- 曾一次只读SSH握手超时，保存失败轮255；重试只读检查后恢复，未重复执行部署、未额外重启。04:04:42仍原新PID2852486/NRestarts0。
- 04:05:42 UTC清理前再次断言运行/磁盘新SHA、旧备份SHA、ops原SHA与无stage残留；仅逐件删除本批临时文件并rmdir，返回 `CLEAN_AND_FINAL_SHA_VERIFIED`。三服务active、其余PID/启动时间不变。旧备份保留，未回滚。
- **部署状态：deployed_verified_pending_docs_merge**。观察覆盖启动、自然整点、持续心跳和首轮后台采集；真实成交/真实风险差异仍待市场事件，不人为制造。

[执行收据索引](PNL_COMPARISON_DEPLOY_20261025/execution-index.json)｜[原始收据包](PNL_COMPARISON_DEPLOY_20261025/execution-receipts.tar.gz)。
