# 日历A批：合入与五件Python发布准备

codex独立执行，2026-10-28；当前状态 **python_deployed_verified_records_pending_merge**。此前传输中断记录保留，恢复后的执行收据见末节。

## 来源与合入

用户原话“合入 部署”。源commit：`9513ef0474e20558fa184e92b8cc6f00469abcc1`，原分支`codex/T-FIX-20261028-market-calendar`。`git diff 9513ef0`为空后执行快进推送，远程main由`ed3de3447fecc0413bb365d179e52d60ccc720a0`前进至9513ef0；本地主干ff-only同步，本次发布材料在`codex/T-DEP-20261028-calendar-a`独立提交，不直接追加main。

合入差分25文件，2712新增/354删除。完整前SHA以[合入收据](market-clock-a-release-20261028/merge.json)中的`before`为准。默认Git代理超时后，单次命令显式使用本机10808 SOCKS代理成功；未改SSH/代理配置，失败推送未改远端。

本次合入A底座与此前Python显示候选，不代表B纽约相对信号/执行、选股/回测新模型或Shadow验收已完成。Rust新查询模块尚未接入实盘守卫；云端不为未接线模块替换Rust二进制。现用本地Go工具由门禁包装器恢复ea914351，未采用新calendar二进制。

## 全量门禁及失败边界

所有原始失败记录保留，不手工修改退出码、测试断言或输入时间戳。

| 轮次 | 受测来源/命令 | 结果 |
|---|---|---|
| [v1](market-clock-a-release-20261028/gate-v1/receipt.json) | 9513ef0标准完整命令；错误沿用旧scratch/fresh_data | DATA输入过期，phase1终止，直接1；纠正目录而非修改数据时间 |
| [v2](market-clock-a-release-20261028/gate-v2/receipt.json) | 同源标准命令，XNLH_DATA_DIR=/mnt/d/XNLH/data | 12/13，TESTS两项初始化失败，689通过/5跳过，直接1 |
| [v3](market-clock-a-release-20261028/gate-v3/receipt.json) | 同源同标准命令 | 同样两项失败，12/13，直接1 |
| [v4](market-clock-a-release-20261028/gate-v4/receipt.json) | runpy诊断launcher，只捕获原sh()返回输出，不改变命令/断言 | 13/13，691通过/5跳过，直接0；只作诊断证据 |
| [v5](market-clock-a-release-20261028/gate-v5/receipt.json) | **原标准命令** `/home/man_shan_ji/xnlh-venv/bin/python quant/scripts/code_check.py --full` | **13/13，691通过/5跳过，直接0**；外部单调95.58秒 |

最终标准日志SHA256：`964180891c19ee6d2238ec5cac4aa0355f84df2e2a53bdd1ba644bb8fb9723f8`。[压缩原始日志](market-clock-a-release-20261028/gate-v5/full.log.gz)解压后与收据摘要吻合。收据pass_records中的`ALL`来自OPS详情文本正则，不是第十四道门禁；按原输出13项核对。

失败项是`test_engine_exchange_switch.py`的两个构造/模式测试。独立两项、完整pytest独跑、镜像内两项及完整pytest均通过，重型并发门禁前两轮失败。诊断加入输出采集后通过，后续标准原命令也通过；**根因未证明，不声称已修复偶发失败**。测试/门禁源码未改。相关独跑日志压缩归档在同目录，不重复追加理论缺陷工程。

## 固定五件发布物

每件载荷取自固定Git blob，和受测源码逐字节一致；Python AST/JSON解析通过。包只包含下面五件、manifest及release.py，拒绝软硬链、重复/额外成员与越界路径。两层摘要与完整旧/新字段见[包清单](market-clock-a-release-20261028/package.json)。

| 路径（/opt/xnlh/下） | 当前SHA前缀 | 目标完整SHA256 |
|---|---|---|
| quant/dashboard/app.py | 085bd52e | 2f230ad2e92e9d0d7462827ebc27480794e290faac3e43c6391d6c9b5b854fa9 |
| quant/config/market_calendar.py | df1bd41c | c4f5ba00eb2435ed83d2c17c890c82bb014aeaa6807a3fd70b6c5f9b662a86a4 |
| quant/config/market_calendar.rules.json | 原不存在 | ccd6b2b2e70f40969bd2bb841bc987916e35c67f703843f9c01c1b12d337110b |
| quant/config/market_calendar.sessions.json | 原不存在 | 82e316fe2bf21585ff47f8cf418725dba4df79633529debb12b7a32cc74c0ee3 |
| quant/dashboard/static/js/panel.js | 712a7497 | 57def7d201f1b1becbde5e0700b6a29e68f1e90c1754f893a98e0b1ef6f8a952 |

- gzip SHA：`b99ef86ee26e0182512aaba50eddd5122ac694192b12501b2694f37de3a5a08f`；解压tar SHA：`818634d7485cfdf68cca0283779299c24da496d15dde9fbe48f52057f2e00430`。
- 临时目录：`/tmp/xnlh-calendar-a-9513ef0-20261028/`。
- 留底目录：`/opt/xnlh/backup/calendar-a-9513ef0-20261028/`，包含三件原文件、manifest、前检和受守卫保护的release.py。

## 前基线与具体待执行动作

[只读前检](market-clock-a-release-20261028/baseline.json)：2026-10-28 10:20:12 UTC。

- real PID2855416、dashboard2934780、collector2903448，均active/running，NRestarts0。
- real磁盘`ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e`；ops磁盘`d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`。本批执行前另断言real进程/proc/exe与磁盘一致且PID未变。
- 日志10:19:49 UTC记载权益785.76、0仓。这是日志观察，**不是本次数据库财务核验**；peak_equity/kill switch/连亏/Gate未从库刷新，本次不替换交易二进制，不拿旧账本数值冒充当前基线。
- 本次不读生产数据库、凭据或认证财务API，不需要借用前批读库授权。

按AGENTS §3 Ask First 2，最后请求用户确认以下具体动作后才执行：

1. 创建上述专属临时目录，gzip+scp -O -C上传，两层SHA和严格普通成员核验；不修改全局代理配置。
2. 对五件旧目标/不存在状态、三个服务与real/ops做漂移检查，确认无run_daily；备份旧源，生成同目录stage并校验，保留原权限/属主，新JSON为0644/1000:1000。
3. 只用`sudo -n systemctl stop/start`停启`xnlh-dashboard`和`xnlh-market-collector`。共享Python日历需两服务一起重新加载，停止结果必须success、MainPID0、cgroup为空；超时或漂移则停止操作，不强杀、不自动回滚。
4. 停止确认后五件逐文件原子rename；直接按文件加载日历，校验11-02开盘14:30/收盘21:00、11-27正股18:00提前收盘但现役引擎EOD仍21:00，策略时钟fixed_utc。
5. 启动并检查两服务新PID、NRestarts0、未认证API401、collector日志；real PID/进程与磁盘SHA/旁路源保持；不新增原面板运行区、不重排布局、不改unit/cron/Rust/Go二进制或策略阈值。
6. 成功后只清理已点名临时目录，保留回退；将执行结果补入本报告与DECISIONS/TASK_BOARD，再申请记录合入。

本地[11项回退/停止/日历检查](market-clock-a-release-20261028/rollback-local-tests.json)：旧、新、混合可恢复；旧/新增目标漂移、坏备份、软链在目标写入前拒绝；非零PID、超时结果、仍active停止拒绝。没有执行真实回滚。

执行入口已准备在[run_release.py.txt](market-clock-a-release-20261028/run_release.py.txt)，阶段为stage/activate/cleanup，均要求`--execute-approved`。它只是可复核材料，不代表用户批准或已经运行。

## 回退与当前停止点

真实回滚另需用户明确批准。命令：

```bash
python3 -B /opt/xnlh/backup/calendar-a-9513ef0-20261028/release.py rollback --execute-approved --rollback-approved
```

只停启两Python服务、恢复原三件文件并删除内容仍匹配本次目标SHA的新增JSON；所有目标/备份先整体校验，不恢复数据库、不触碰real/ops。

上述为执行前固定清单，实际执行断点见下节。后续B模型/执行接线与研究验证继续按已批准调查顺序单独推进。

## 已授权执行及传输中断（历史断点，本次已恢复）

用户随后明确文字回复“执行本批面板与采集器部署”。相同五件/两服务/清理范围已经授权，无需以后重复询问；实际回滚仍不在授权内。

1. 固定临时目录创建成功：[原始输出](market-clock-a-release-20261028/create-temp.stdout)。
2. 第一轮SCP失败，控制器直接退出1，错误为banner exchange超时；保留[原始stderr](market-clock-a-release-20261028/upload-attempt1.stderr)。没有继续解包或执行stage。
3. 通过SSH仅核对临时目录隔离条件（0700/属主1000、至多有payload.tar.gz、备份尚不存在），[恢复前守卫](market-clock-a-release-20261028/resume-upload-guard.stdout)通过。仅将客户端连接超时从12秒改为45秒；未改系统/SSH/代理配置，不涉及业务代码或发布包变化。
4. 第二轮SCP仍超时（server not responding），控制器直接退出1；[stderr](market-clock-a-release-20261028/upload.stderr)。后续10808只读包核对、7897 HTTP代理核对及直连2222均超时，不能证明包完整，不能继续解包/切换。
5. GitHub默认/代理路径也出现超时；单次命令绕过代理后GitHub SSH443直连成功，发布准备分支9a11b43已推送。这不代表生产2222也恢复，不改持久配置。

**本次没有执行解包、备份、同目录stage、目标替换、stop/start或回滚。** 仅专属/tmp目录已创建；可能存在部分压缩包，未能核实或清理。没有新的生产服务健康结论，前文状态只对应前检时点。

续行先恢复连接、核对临时目录内容与压缩/解压两层SHA，若需重传仅覆盖本批未采用压缩包，再重新核对旧五件/服务/real进程身份。不得跳过校验或把超时写成成功。`resume-upload`入口仅允许目录中至多有payload.tar.gz且备份不存在，不能拿它覆盖已stage的现场。生产授权保留，本次不因网络失败扩大范围。

## 本次恢复与发布完成

用户本次再次明确“部署”，延续已经逐项批准的五件文件、两个Python服务和本批清理范围。codex独立执行，没有启用子代理。此段更新早前断点，不覆盖任何失败输出。

### 恢复前核对与发布

- 2026-10-28 **11:38:59 UTC**，10808 SOCKS路由读取成功：[当前前检](market-clock-a-release-20261028/resume-20261028/current.json)。五个目标路径仍为已报备旧状态；三服务PID/NRestarts不变；real进程与磁盘ad5ec661一致。临时目录仅有0字节payload.tar.gz，backup不存在。另两条路由的失败结果一并保留，不将其解释为服务器宕机。
- 从固定9513ef0再次逐件核对Git blob与本地源码，再重传同一gzip；gzip/tar完整SHA保持前表。严格七普通成员、AST/JSON和载荷SHA通过，[解包收据](market-clock-a-release-20261028/resume-20261028/unpack.stdout)。
- 备份三件原文件、manifest、执行/回退脚本与服务守卫到既定backup目录；五件同目录stage摘要通过。旁路源码/二进制守卫和服务基线见[stage](market-clock-a-release-20261028/resume-20261028/stage.stdout)。
- 两Python服务停止返回success，MainPID0、cgroup为空后，五件逐文件原子rename；没有强杀、换unit、改cron或自动回滚。**2026-10-28 11:42:39 UTC（北京时间19:42:39）** 两服务启动。
- [切换结果](market-clock-a-release-20261028/resume-20261028/activate.stdout)：dashboard新PID**2955182**、collector新PID**2955183**；均active/running/NRestarts0。real仍PID**2855416**、启动时点10-25 05:09:37 UTC；运行/磁盘SHA和ops摘要保持。

### 后检、清理和未覆盖内容

[11:44:46 UTC后检](market-clock-a-release-20261028/resume-20261028/postcheck.json)：

- 五件目标SHA、字节数、权限与属主符合manifest，无同名stage残留；旁路文件保持原摘要。
- Gunicorn有1个worker，5002未认证/api/system_status返回401；新进程启动日志无本次Python导入错误。历史浏览器访问行不入归档，只保留本次启动/本地401相关日志摘录；原始stdout留本地临时证据，不把摘录标成完整日志。
- `/opt/xnlh/data/market_data`与`trades`最近样本文件在**11:44:41 UTC**有新mtime且非零字节，晚于新进程启动，确认两类文件恢复更新。只读文件元数据，不读取采样内容或生产数据库；这不代表完整行情覆盖/无丢包证明。
- 直接按文件加载新日历模块，11-02开盘14:30/收盘21:00 UTC；11-27正股提前18:00收盘，但旧引擎EOD仍21:00。`strategy_clock=fixed_utc`，没有把B模型接线或交易时窗变更写成完成。
- 引擎日志11:44:23记录权益785.76、0仓；仅作日志观察，未读库核验资金/持仓/Gate，不将其升级为交易所/财务完整核验。
- [清理收据](market-clock-a-release-20261028/resume-20261028/cleanup.stdout)：专属/tmp目录已删除，既定backup保留；未执行真实回滚。源文件/Python服务更新已完成，不再停在早前传输断点。

三个阶段的客户端真实完成收据：[续传/stage](market-clock-a-release-20261028/resume-20261028/resume-upload-receipt.json)、[切换](market-clock-a-release-20261028/resume-20261028/activate-receipt.json)、[清理](market-clock-a-release-20261028/resume-20261028/cleanup-receipt.json)，均returncode0。实际命令路由/显式2222选项见同目录resume.py.txt，未改持久SSH/代理配置。没有新业务源码改动，沿用固定9513ef0已通过的13项完整门禁；发布记录只做文档/收据检查，不重复跑耗时门禁。

生产日历/Python发布已经完成；本次记录仍在codex/T-DEP-20261028-calendar-a，未自行合入main。Rust/Go生产二进制未更换，本地Go工具仍ea914351；B模型/执行接线及后续研究验证待独立推进。
