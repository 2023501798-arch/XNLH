# U1/U2/U3共享底座：合入与发布预检（2026-10-29，codex）

状态：U1/U2/U3已合入并完成17件生产部署；本地Go已采用；三服务启动及前后副本验证通过，远端暂存已清，回退原件保留。部署记录仍在独立分支。
本批使用者批准原话为“合入 部署”；批准人user，日期2026-10-29，原消息无精确秒数，不补造。
user随后明确“允许本批前后取副本核查并清理”，已授权本批backup导出/下载/核查/临时目录清理；随后user明确“执行本批共享底座部署”，按固定范围完成切换。原消息无可核实精确秒数，不把执行时刻冒作批准时刻。

## 1. 来源与验证

- main由9513ef0474e20558fa184e92b8cc6f00469abcc1快进到02defae029543373289d80b304c9014b42d94b31。原候选独有15项提交，311文件、15643新增/508删除（含归档证据）。
- 合入明确包含U2 hl-client反向名字语义和U3 config.rs常量来源；正向寻址、常量类型/值与独立C-09保持。
- 固定完整门禁2e6156ea9bc89435ff4f31cdacc46c77e9b1a681：13/13 PASS，769通过/5跳过，直接退出0。归档原始日志SHA256 23bcb4aaa0e1be37babfb10617818d637eddf58af310474b634548d308560a3d。
- 构建源码fbe4a2c7d80ee7e6aa02d1a295b3c28bc4167776，仅较main增加发布开工台账。构建前后完整git diff该来源为空、门禁业务指纹逐项相符，证明见build/artifacts.json及命令收据。后续本分支只增加预检记录，不将文档差异声称为当前完整diff为空。
- Rust使用offline/locked release构建real和ops；Go本地工具使用当前toolchain、trimpath/buildvcs=false。均直接退出0。
- 断网namespace内real once/dry-run、ops help、Go version/calendar均退出0；C-09仍为bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85。未调用交易所或生产凭据。
- 私有Python载荷核对实际导入文件来自临时包，36项别名、三profile费用、冬令时11月2日14:30 UTC开盘及21:00 UTC收盘通过；数据库/网络入口阻断。沿用未变的backtest/__init__.py仅作私有依赖夹具，不增加发布范围。
- 原有模型仍fixed_utc。共享日历到位不表示纽约相对模型时钟B已实现，不改变池、阈值、资金费/NAV政策。

## 2. 本地Go采用

quant-go/bin/xnlh-ctl已在2026-10-29 08:23:23 UTC同目录暂存并原子替换：
旧ea914351794e03d6266299437149baf842fb95675d07442da8edb1ed0aef7a39；
新023a23381896fbe1b880a07700cbf0e15a495fa4e48631e3a0d4bf693f4b5ec6。
旧件留quant-go/bin/xnlh-ctl.bak-shared-foundation-20261029-ea914351，采用后隔离version退出0。
这是本地CLI，不新建或部署Go网页服务。见local-go-adoption.json。

## 3. 生产只读现场

观测2026-10-29 08:05:43 UTC，三服务active/running、NRestarts均0：
real2855416，dashboard2955182，market-collector2955183。
real运行/proc与磁盘均为ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e；
ops磁盘d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f。
七件既有Python/JS均与上一main9513ef0对应Git blob一致，新增contracts及generated模块不存在；
unit和静态ExecStart argv摘要已记录。未认证静态资源401。
日志08:05:36显示权益785.76/0仓；08:00:02同步AMD/CRWV/KORU/NBIS/NET各360bars；
07:00:03记录Gate ON（计算日2026-10-28、b_now0.5）。这是日志事实，不能替代账本或交易所当前挂单证明。

**初次服务/日志观测时尚无财务前基线。** 其后获批backup核查结果见第8节，以新副本为准。
未读取.env。只读服务连接与原文见readonly-baseline/，获批backup及其本地核查见db-pre/。

## 4. 固定载荷

生产仅以下17件；保留原uid/gid/mode，新JSON与generated模块1000:1000/0644。
旧位置的两件日历JSON保留作回退依赖，不删除，不更改unit/cron/环境或池。
二进制只更新real/ops。共享源码使dashboard、market-collector、real均需协调停启。
本地Go不在这17件内。

| 生产相对路径（/opt/xnlh） | 前SHA256 | 目标SHA256 |
|---|---|---|
| contracts/manifest.json | 此前不存在 | 13feadf7e5bdac2ad639daec2fd766997eea9b49178b26bc71e9ab390db5a29f |
| contracts/market-calendar.rules.json | 此前不存在 | ccd6b2b2e70f40969bd2bb841bc987916e35c67f703843f9c01c1b12d337110b |
| contracts/market-calendar.sessions.json | 此前不存在 | 82e316fe2bf21585ff47f8cf418725dba4df79633529debb12b7a32cc74c0ee3 |
| contracts/asset-identity.rules.json | 此前不存在 | 3634ff77d31c209f245afdf24bace2713fbfae8a9650dc608671453df2ecfcab |
| contracts/asset-identity.cases.json | 此前不存在 | 58f82ef57d5e5c7167a76c50596af0072ecc2bcaae73fb0748e7c9b2a78c408d |
| contracts/strategy-profiles.rules.json | 此前不存在 | 2723b32349bccc2882bfb13e5bafb447ebb51eaecdb7e3e6daceef4f94fca9ab |
| contracts/strategy-profiles.cases.json | 此前不存在 | bbc20cc371dadc61b504d71dd2ed24c68afecd7cae209733f9bdb9aa303249eb |
| quant/config/market_calendar.py | c4f5ba00eb2435ed83d2c17c890c82bb014aeaa6807a3fd70b6c5f9b662a86a4 | 6ac6053d683b20a8387534323ce57fcfe071feba875da57bd4289e9ace252275 |
| quant/hl/symbols.py | d3b4610b321eac729ca9da38f5173c430429c2e30abb91e2a00c341e4ae5aca0 | 5d5cd1fa35470d180aa1991ba92438a46642a5c3b13c91d3966888359fbbc255 |
| quant/backtest/presets.py | dc4e44af0b0d1603e70a898c43fc64b58b6ae3033e3901d190077183b6376661 | 8fe9881aad67af28e456c7846460ba3fbc8c7e76046828eaa0e4eee2589f0ac0 |
| quant/backtest/strategy_profiles_generated.py | 此前不存在 | 22aba23d58c789e7536a65b0a3d7d70dc15846322de7a03173bc9a7c4d2d08bc |
| quant/universe/rolling_engine.py | 3c55f5646e1e67b222fe612e494f4e9f7b547fb6e18c55627748b7c95db64377 | 8dd6a8474d0d3e01d6aeb8abdbd65c10d8b42630476dd10b6f2530bc0e8e22d6 |
| quant/trading/strategy_config.py | 28202e882caecc2cc8d912cc530d41ec3225f6857b12b452bab7c71e29f34373 | b7475f8a28a73b73992135f2fc65a7428771683d7b7b66fb238604226a80c92f |
| quant/dashboard/app.py | 2f230ad2e92e9d0d7462827ebc27480794e290faac3e43c6391d6c9b5b854fa9 | 8536ae140a2559b28a7421c489d7bd64f89bfe42ff87717602207c72adb84127 |
| quant/dashboard/static/js/panel.js | 57def7d201f1b1becbde5e0700b6a29e68f1e90c1754f893a98e0b1ef6f8a952 | 35d4f3a5f04c629d93759e7c4f73dd67fe02ca0f5c0ffaccae64e8ce98d2f665 |
| bin/xnlh-real | ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e | aa8644abb9639f3d0d1b4b0a3b7ee7cd3c9794c743513ba81f41a852a20799e1 |
| bin/xnlh-ops | d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f | a7068e7c4bb78587cc84bcb6581c462a6ee9f69f9d23ed09779ff9c8b4001249 |

gzip SHA256：121d736916db5c23f8e4496d6197da767e49fc5f784946c84dce51f81c227543，6965978字节。
解压tar SHA256：191cba31673b697281c522bc51788fffb4e598bc3e14d943bfb4148e55a2418d，15011840字节。
19个严格普通成员：17件payload、manifest.json、rollback.py；没有链接/重复/额外成员。
完整元数据见manifest.json，包留scratch/deploy-shared-foundation-fbe4a2c-20261029/payload.tar.gz。

## 5. 执行前固定步骤与停止条件

本节保留执行前固定计划；本次已获准完成，实际回执见第9节，不将计划措辞当作尚未执行。

1. 已取得本批生产读库授权并完成前副本核查；执行前仍刷新：源mode=ro创建trading_log.db的一致.backup，gzip/SCP下载、两级SHA/字节数、本地integrity_check及资金/完整持仓/Gate/未决队列核对。
2. 取得账面空仓、未决队列为空等准入事实后，报备完整前基线、来源/新旧摘要/停启/回退，收到user“执行”后再做生产写入。
3. 专属/tmp/xnlh-shared-foundation-fbe4a2c-20261029上传；两层摘要/严格成员/逐件SHA/AST核验。固化manifest、rollback与原件到/opt/xnlh/backup/shared-foundation-fbe4a2c-20261029；核验备份；同目录stage。
4. 停服前刷新三服务、unit/argv、real运行与磁盘SHA、17件前状态、无run_daily/ops任务及账面准入。任何漂移中断，不拿已存在备份绕过检查。新stage real仅--help核对ABI/C-09；不在云端执行会加载.env的dry-run。
5. 依次停止dashboard、collector、real，按既有超时等待；逐一确认inactive/MainPID=0/cgroup为空。失败停下报告，不手动强杀、不继续替换。
6. 在获批范围取得停服副本并核查；全体停止且基线通过后同目录逐件原子替换。文件组本身不是跨文件原子事务，因此三消费者全部停下直到全体SHA/元数据核验完成。
7. real、collector、dashboard依次启动，核对active/PID、运行/磁盘新SHA、unit/argv未漂移、C-09/锁/新日志、采集器样本新写入和未认证401。不手工开Gate或试单。
8. 获批部署后backup核实资金/持仓/风控与持久化；成功后清理本批远端暂存与stage，保留回退原件和本地证据。遇错保留现场说明，不自动回滚。

## 6. 回退

回退需user另行明确授权；辅助脚本已随原件留底于云端，以下命令未执行：

```bash
sudo -n python3 -B /opt/xnlh/backup/shared-foundation-fbe4a2c-20261029/rollback.py --execute-approved --rollback-approved
```

回退固定17件白名单，先核验所有当前/备份SHA与元数据，再停止三消费者、恢复原件并按反序启动；
仅删除“原先不存在且仍为本次目标摘要”的新件，不覆盖数据库/参数/unit/cron。
真实restore/validate辅助函数在私有old/new/mixed、目标漂移/备份漂移/符号链/越界/元数据漂移8项通过。
首轮夹具因DrvFS实际0777不接受请求0775而失败，原记录保留；后轮仅私有夹具采用观测元数据，
生产manifest/校验未放宽。local-fixture-metadata.json记录实测权限差异。
这是离线文件恢复验证，不是线上回滚演练。

## 7. 当前交付

- main已合02defae，Go本地已采用；生产17件已发布并核验。
- 本地17件包、双SHA、原件清单、回退辅助与隔离冒烟已完成。
- user已明确执行；三服务完成停启、前后backup通过、临时目录清理，回退原件保留；本批记录待合入。
- 不启用子代理，不扩展新标的/市场时钟B/新模型或新面板。
- 全部证据位于[本批目录](shared-foundation-release-20261029/)；历史记录按各自时点保留。

## 8. 已授权backup前基线（2026-10-29）

用户明确“允许本批前后取副本核查并清理”，批准人user，日期2026-10-29，消息无精确秒数。
本批仅以源mode=ro打开trading_log.db并调用SQLite backup API，未对原库执行业务SQL；
不以immutable读取正在写入的源库。下载后本地mode=ro&immutable=1核查，副本前后SHA不变。

### 8.1 传输与完整性

- 备份完成：2026-10-29 08:31:47 UTC；远端专属目录/tmp/xnlh-shared-foundation-fbe4a2c-db-20261029-pre。
- 原件：23,142,400字节；SHA256 26476ce2ce3a83222354507085571df5aca817bfecf25df4da4fc22037ee6ae5。
- gzip：3,499,657字节；SHA256 ac02b05c544137b13e39b5ea85dff1e2106a919b935b4087c5d45573e3789e57。
- SCP -O -C下载后两级摘要/大小逐项一致；本地PRAGMA integrity_check为ok。
- 清理前核对远端目录仅含两件预期文件且摘要保持，再逐件unlink/rmdir并验证不存在；没有递归删除未知内容。
- 本地原件保留scratch/deploy-shared-foundation-fbe4a2c-20261029/baseline/trading_log_pre.db；
  原始副本不入Git，核查与命令回执在db-pre/，一次性脚本已归档文本并清理。

### 8.2 当前财务事实

| 项 | 本批副本结果 |
|---|---|
| 最新equity/capital | 2026-10-29 08:31:16 UTC；均785.76031 |
| 权益最近节拍 | 08:29:09至08:31:16，最近4个间隔33/30/34/30秒 |
| 最新完整持仓批次 | 08:31:16，唯一行id110447，__FLAT__，size/notional均0 |
| shadow capital/日初权益 | 785.76031 / 785.76031；daily_anchor_day=2026-10-29 |
| peak_equity | 805.651642 |
| kill_switch | stopped=0，reason为空 |
| consecutive_losses / exposure_pct | 0 / 0 |
| 广度门禁落盘 | **OFF**；asof=2026-10-29 06:00:00，b_now=0.3714，drop_pp=-1.4，needs_human=false |
| 未决/在途/残留持仓键 | entry_inflight、sl_inflight、pending_sl_cancel、sl_cloid、pending_fill及持仓元数据前缀核查为空 |
| trades | 共20笔；最新仍2026-09-28 06:00:00 KORU/eod |

Gate OFF是最新落盘事实；早前07:00:03日志仍显示上日Gate ON，不能拿该旧行作为当前门禁结论，
也不从数据库单独断言运行引擎已经重读新门禁。停止前以新backup复核实际账面空仓和未决为空；
**不要求或修改Gate为ON**，不人工开门或试单。此处不证明交易所实时挂单为空。
重新启动后按既有策略/门禁运行，可能在真实条件满足时自动开仓，不能把OFF视为强制下单。

### 8.3 服务与来源复查

08:34:02 UTC重新只读检查：三服务active、PID及unit/argv摘要与08:05:43基线一致；
17件前状态、real运行/磁盘旧SHA均无漂移，未见run_daily/ops任务，未认证静态请求401。
08:33:59心跳785.76/0仓；最近同步池仍AMD/CRWV/KORU/NBIS/NET，本批不修改它。
流水/服务/日志具有各自时间点；本次快照不是未来切换时的无限期准入，执行前必须重核。

### 8.4 报备的固定范围

来源fbe4a2c7d80ee7e6aa02d1a295b3c28bc4167776，构建前后clean证明见第1节；
目标real aa8644abb9639f3d0d1b4b0a3b7ee7cd3c9794c743513ba81f41a852a20799e1，
ops a7068e7c4bb78587cc84bcb6581c462a6ee9f69f9d23ed09779ff9c8b4001249。
仅第4节17件白名单；上传gzip、解压核验、同目录stage，保留原件与manifest/rollback，
协调停启dashboard/market-collector/real；停服中backup核验后逐件替换，全件复核后启动与后检。
失败停止并保留现场，不自动回滚。具体回退命令及另行授权边界见第6节。
本批backup/清理授权已取得，不再重复请求；user随后已明确“执行本批共享底座部署”，执行见第9节。

## 9. 生产部署执行收据

批准：user明确“执行本批共享底座部署”；日期2026-10-29，消息无精确秒数。
本节记录实际执行时间，不将其冒作授权时间。codex独立执行，未启用子代理。

### 9.1 暂存、停止与替换

- 所有固定业务源码仍与fbe4a2c一致；本地后续变动仅发布文档/收据。
- 首次init SSH在banner阶段超时；随后两路只读探测均成功，并确认/tmp目录不存在，再执行init。
  该超时未停服或替换；原始失败收据保留。
- 初始backup、停服前额外backup均核查通过。额外prestop标签首次被控制器白名单拒绝，尚未创建该副本或停服；
  修正仅增加本批额外快照标签，原失败回执保留；修正后副本核验通过。
- 上传gzip与tar双SHA严格匹配原包，19普通成员白名单与17件SHA/AST逐项匹配。
  原件按manifest备份至固定backup目录，原件/同目录stage校验通过。
- 08:41:57 UTC stage real --help直接0，ABI可执行、C-09与原值一致，未加载生产.env执行dry-run。
- 停服前原件、备份、stage、三服务PID/unit/静态argv、运行real摘要及无run_daily/ops任务再次通过。
- dashboard→collector→real依次正常停止，MainPID=0、inactive、cgroup为空，Result=success，无手工强杀或超时强杀。
- 停服一致backup核查通过后，17件逐一os.replace并fsync父目录；全部目标SHA/uid/gid/mode复核后启动。
  这是停掉所有消费者后的逐文件原子替换，不冒称文件组整体原子事务。

### 9.2 启动与后检

| 服务 | MainPID | 启动UTC | 清理后状态 |
|---|---|---|---|
| xnlh-real | 2976505 | 2026-10-29 08:44:53 | active/running，NRestarts=0，Result=success |
| xnlh-market-collector | 2976573 | 2026-10-29 08:45:00 | active/running，NRestarts=0，Result=success |
| xnlh-dashboard | 2976648 | 2026-10-29 08:45:05 | active/running，NRestarts=0，Result=success |

- real运行/proc与磁盘均aa8644abb9639f3d0d1b4b0a3b7ee7cd3c9794c743513ba81f41a852a20799e1；
  ops磁盘a7068e7c4bb78587cc84bcb6581c462a6ee9f69f9d23ed09779ff9c8b4001249。
- 原unit和静态ExecStart argv摘要保持；17件目标与保留的旧日历副本逐项验证。
- 启动成功取得real_engine.lock，C-09保持bd92ed9d…，10个DEX持仓聚合已初始化，
  WS Connected/AllMids成功，5标的各同步360bar并落5条信号；不是新增标的或试单。
- 引擎正常启动代码还按原有策略为5标的设置2x isolated，并归档9条旧event_log、清理11678条超30日持仓快照。
  这是既有启动流程的持久化副作用，不是部署脚本手工修改或恢复数据库；前后备份均保留。
- 08:46:32只读后检：线上Python从新contracts读取日历、36项别名、三profile和C-09通过，
  探针阻断SQLite/网络入口，不读取.env或调用认证财务API。
- market_data/trades各20个分片在采集器启动后更新，最新mtime分别08:46:22/08:46:32 UTC；
  只是写入元数据和有限启动窗口证明，不宣称逐条行情完整。
- 未认证静态请求401；首轮/最终日志无匹配的panic/ERROR/证书校验错误。
  清理后08:47:59独立后检仍三服务active，最新08:47:46心跳785.76/0仓。

### 9.3 一致副本与财务对比

以下四份均source mode=ro backup、gzip/SCP双层SHA/字节数核验、本地只读integrity_check=ok，
核查后本地副本摘要不变。原始前副本另见第8节。

| 阶段 | backup完成UTC | 最新equity时间UTC | equity / positions | 原件SHA256 |
|---|---|---|---|---|
| before | 2026-10-29 08:40:51 | 2026-10-29 08:40:23 | 785.76031 / 0 | b45d12df024c12dc9e49d036269721c647ea5a7adc4380f58b4dfb19b0185f36 |
| prestop | 2026-10-29 08:42:57 | 2026-10-29 08:42:33 | 785.76031 / 0 | 590042655989a48b9a206184cbbec5c72f767600263191042bbce4200f0b4c26 |
| stopped | 2026-10-29 08:44:11 | 2026-10-29 08:43:38 | 785.76031 / 0 | eacd285d7bbfcc4dc04c4684e61e56206f4b4828ab7816f3a6fcbb402751dfb9 |
| after | 2026-10-29 08:45:53 | 2026-10-29 08:45:35 | 785.76031 / 0 | 898c13f1f6f8d22287704556f55e8d438cd4a531bfef4c9a6606008bdcd2cca6 |

- 四份required shadow_state逐字段相同：peak805.651642、capital/day_start785.76031、
  kill_switch_stopped0/reason空、consecutive_losses0、exposure0、anchor2026-10-29；
  breadth Gate OFF/asof06:00:00/b_now0.3714/drop-1.4/needs_human=false保持。
- 最新完整持仓批次均仅__FLAT__、size/notional0；未决/在途/残留持仓键空；
  trades仍20笔、最新9月28日；pool_symbols整表保持。
- 账面事实不宣称交易所实时挂单或新真实成交验收；未强开Gate、未手工下单、未改费用归属/连亏/NAV政策。

### 9.4 留底与清理

- 清理前再次确认目标17件、三服务active、无stage残留、manifest/rollback及全部旧原件摘要与元数据保持。
- /tmp/xnlh-shared-foundation-fbe4a2c-20261029已删除；早前DB专属目录亦已清理。
- /opt/xnlh/backup/shared-foundation-fbe4a2c-20261029保留；第6节回退命令可供另行授权使用，未执行回滚。
- 本地副本和固定发布物保留在本批scratch包；控制器按临时脚本纪律归档为execution/controller.py.txt后删除。
- 逐命令直接退出码、失败原文、载荷/源与备份守卫、财务检查及只读后检见execution/；
  汇总verification.json。没有覆盖失败收据以冒充首轮成功。
- 本次是部署启动窗口验收。自然开仓/止损、长期运行、模型相对纽约时钟B继续按各自范围验证。
