# DECISIONS.md — 设计决策记录

> 记录"为什么"，而不是"是什么"
> 最后更新: 2026-10-21（Rust运维目录与日报边界候选验证，codex）





## 2026-10-22（EF-01 发布准备；UTC记录2026-10-21 16:45:15 UTC）

### [DEC-20261022-01] 已批准合入与限定real部署，数据库副本另待授权（codex）

- **背景/批准**：用户明确“合入，部署”，承接已报备核心候选111b761，13/13与engine220通过；授权消息精确时刻宿主未提供。
- **决策/影响**：已快进合main111b761。只构建并计划更新real、旧件留底/同目录原子替换/停启real/两层及运行SHA/前后基线核查和临时清理；不改ops、其他服务、配置/cron/Gate，不下单。数据库读库与回滚按AGENTS须单独授权，当前没有。
- **验证**：111b761干净源offline/locked release退出0，SHA37570f0c3bc9d6da2a6e6332ff48e04211f7de038dd9d18036895951bb829160；禁网单周期smoke退出0。16:41:56 UTC现场real2641443，运行/磁盘736f77fa，三服务active；仅日志785.76/0仓，不冒称完整账本或交易所证明。
- **部署**：尚未执行生产写入或读库；待本批 .backup/下载/前后核查/专属临时清理单独许可后再实施已授权部署；回滚另批。详见[清单与证据](../../archive/docs/T_DEP_20261022_EXTERNAL_CLOSE_CODEX.md)。

## 2026-10-21（EF-01 外部全平成交证据）

### [DEC-20261021-07] 不以估值改变连亏，未知持久化并保持退出（codex）

- **背景/批准**：用户明确“开始修复”，承接已报备EF-01范围；用户此前明确本轮不启用子Agent，本轮自审。批准精确时刻宿主未提供；记录2026-10-21 16:26:03 UTC，不冒充授权时间。
- **决策/影响**：仅engine.rs、Broker只读get_my_trades转发及正式Rust测试，不改模型/阈值、协议/DB schema。实际SL汇总或完整手工生命周期才能原子记成交与连亏；未知/写失败/损坏跨重启拦新入场，存量退出保护继续。迟到事实按共享风险边界重放，早于边界/同秒歧义/独立风险重置留待核，不自动改历史或解熔断。
- **验证**：旧源3反向测试失败后修复；最终engine220通过（16新增），生产fmt/clippy与契约ERROR0通过；固定b78cb7f全量13/13，450passed/6skipped、数字退出0。首轮隔离库别名遗漏12/13保留；client27通过/8测试网初始化失败单列证据缺口。未委派，不声称独立审阅/独立release构建。详见[修复收据](../../archive/docs/EXTERNAL_CLOSE_FIX_CODEX_20261021.md)。
- **边界/部署**：手续费配置taker/funding未归集，EF02/EF03/SD01另单。不连生产/读库/通知/部署，核心main合入与生产动作另批；前次待合发布与核查文档纳入本后继候选，旧分支不重复合。

## 2026-10-21（EXIT-RESIDUAL 剩仓传递修复）

### [DEC-20261021-06] 两文件实现与自审边界（codex）

- **背景/批准**：用户明确“修复”，对应已报备engine.rs与position_protection_tests.rs范围；随后明确“本轮不启用子Agent”。按用户选择不委派、不把自审写成独立审阅。批准消息精确时刻宿主未提供。
- **决策/影响**：外层先保留全平过滤，再仅将原positions成员替换为evaluate_exits已更新的cache剩仓；不追加cache-only标的，不新增交易所请求，不改变降级合并、门禁/熔断、已有足额SL换防政策、模型/阈值、接口或状态键。
- **验证**：先12正式回归在旧引擎上8失败/4通过；最小13行业务插入后，完整xnlh-real单测204通过，覆盖多空/权益拍开关/多仓/已有SL/reduce-only再核/零成交/429/重启/降级缓存隔离。生产目标clippy与fmt通过；额外all-targets严格lint14条与原基线同code/message/file，新增0，未扩改旧测试风格。
- **自审**：逐分支核对成功/部分/零成交/错误/全平与reduce-only可信复核的缓存变化；后续视图只覆盖本轮成员，不把降级缺失标的当成新事实。固定业务87427ac最终全量13/13、数字退出0（450passed/6skipped、148.774s），受测前后tracked diff为空，原三个输入主文件SHA不变；跳过/缓存后端边界保留。详见[修复与验证](../../archive/docs/EXIT_RESIDUAL_FIX_CODEX_20261021.md)。
- **部署**：未合入、未连接生产/读库/通知/部署；核心engine合入与生产操作仍需用户另批。前次部署/本次核查文档已纳入统一后继候选，不重复合旧分支。

## 2026-10-21（旧仓退出状态组合核查）

### [DEC-20261021-05] 确认剩仓传递缺陷，限定下一批修复范围（codex）

- **背景/授权**：用户“嗯 继续吧”承接已报备本地组合核查；基线cc8e36f。业务源码零修改、没有生产连接/库读取/通知或部署。
- **核查**：原engine126项通过；换池后的旧仓在Gate/Breaker关闭组合下仍按止损/超时/止盈/EOD退出，429后重试及重启时长恢复通过。确认完整风险周期部分减仓后未把cache新量回传外层positions，导致补SL用旧量，记录权益时同ts快照/敞口也被旧量覆盖。
- **决策/影响**：登记T-FIX-20261021-EXIT-RESIDUAL为P1正确性问题，拟仅engine.rs与position_protection_tests.rs；不改模型/参数/门禁或订单协议，不把reduce-only超额保护直接说成已发生资损。当前生产源码来源受影响，真实触发未观察；不是本轮Python/ops路径部署引入。
- **验证/边界**：私有Git导出加测试include，真实引擎/SQLite、mock Broker、禁网清凭据；4数量边界反例成立；夹具复用警告排除后用新夹具复核，原收据保留。业务修复待明确范围，核心合入/生产操作另批。详见[核查/工单](../../archive/docs/EXIT_STATE_COMBINATIONS_CODEX_20261021.md)。
- **部署**：本轮未执行；前次路径发布收据已纳入本后继候选，旧文档分支不重复合。

## 2026-10-21（T-DEP-20261021-PATHS 执行授权）

### [DEC-20261021-04] 路径批次限定部署（codex）

- **背景**：统一候选cc8e36f已获用户批准并纯快进合main，已验证业务7561796全量13/13；本次不重编、不改业务。
- **决策/授权**：用户明确“允许取生产数据库 .backup 副本，下载核查部署基线并清理远端临时目录，并且部署 跟重启”。承接已报备9 Python+ops、本地Go独立更新、仅dashboard停启；包括备份、同目录stage与必要sudo、校验、专属临时目录清理。real/collector不重启，配置/cron/Gate不改。批准消息精确时刻宿主未提供；记录时间不冒充批准时间。
- **影响**：按cc8e36f准备清单部署；单文件rename不声称十文件事务。回滚须另批，绝不恢复生产库或自行开门/下单。
- **验证前基线**：2026-10-21 10:50:22 UTC现场服务/10旧文件核对，副本最新权益10:49:52；785.76031/0仓、peak805.651642、kill0、连亏0、Gate ON(asof06:00)、在途键0、5标的、20成交；源库mode=ro backup，远端/本地gzip与raw两层SHA核对且副本integrity ok。真实交易所挂单未核，账面结论不升格为交易所证明。
- **部署**：用户授权后已执行；10:54:30仅停启dashboard，新PID2637525；real2581079/collector1755712及运行exe未变，云端10文件新SHA/权限、401拒绝、四组backup前后状态与10:55自然巡检通过；10:57专属临时目录和stage已清。本地Go1c9b4e33已独立安装，旧件保留；认证业务API/交易所实时/通知送达仍未验证，未回滚。完整[实施收据](../../archive/docs/T_DEP_20261021_PATHS_EXECUTION_CODEX.md)。新ops SHA2105c0846a38bab52439c10189ca6a0792ad868d098ffccda81ae0dcab083f59；旧38756e4a。旧文件备份与rollback模板拟保存在/opt/xnlh/backup/paths-20261021-7561796；当批证据scratch/path-release-execution-20261021。本条已追加执行收据；文档待后续批准合main。

## 2026-10-21（T-OPS-32 发布准备）

### [DEC-20261021-03] 只读现场与本地发布材料（codex）

- **背景/授权**：用户“还是继续吧”后推进发布准备；没有合入、生产写入/读库批准。
- **范围**：云端9 Python+ops，仅dashboard拟停启；real/collector保持进程。Go为本机WSL ELF独立更新，尚未安装。打包与受测7561796相同，Go组件与已验证33d2dd0同源，复用产物/全量证据。
- **验证**：只读三服务/文件/运行exe；collector字节差异归因CRLF/LF。10普通载荷成员、两层SHA/9 AST、私有help/version与回滚bash语法通过。财务/Gate基线未取，不用日志/旧记录代替。
- **部署**：未执行。先合统一候选，再取生产backup及逐项部署授权。回滚独立批准，不恢复生产库。详见[发布准备](../../archive/docs/T_DEP_20261021_PATHS_PREFLIGHT_CODEX.md)。

## 2026-10-21（T-OPS-32 路径尾项核查）

### [DEC-20261021-02] 私有核查范围与下一批候选边界（codex）

- **背景**：前三批已合，剩余导入副作用、Universe/监控池回退及本地实体关系需要收口。
- **授权演进**：用户先以“开始吧”授权本地核查，随后明确“开始修复吧”，批准08161ea的6业务文件范围及正式测试；不包含合main、生产数据库、部署或真实通知。
- **范围补充批准**：独立私有对照确认state直连与默认历史刷新依赖导入建目录，用户明确“允许追加 state.py 的目录准备”；范围现为7业务文件，仅给state原有可写连接补父目录准备，不改键/值/timeout/提交回滚/风控语义。
- **候选实施验证**：七业务文件及正式回归已修；Python60、Rust94+19CLI、clippy/fmt/契约审计与两位独立复核通过。原冷启动清单漏项及修复中测试错误均保留原始记录，固定业务7561796全量13/13、数字退出0，450passed/6skip；新ops2105c084绑定；仍无合入/生产授权。见[修复报告](../../archive/docs/T_OPS_32_PATH_TAIL_FIX_CODEX_20261021.md)。
- **核查结论**：真实ops与私有Python确认PT-01监控池证据缺失仍可OK、PT-02导入建目录、PT-03查询造空库；私有删除mkdir反证trading与alpha首次写入依赖，故候选范围包括写入方迁移。Universe当前角色与本地同inode软链关系分开记录，不自行统一或拔链。
- **下一批建议**：heartbeat.rs/main.rs、config/paths.py、trading/db.py、universe/data_refresh.py、trading/pool_bridge.py及正式回归；待用户明确确认最小计划后实施。缺证据/停用不得借候选池冒充健康，保留合法旧池兼容、计数/告警生命周期与写入冷启动。不改模型/风控/交易引擎或物理布局。
- **验证/部署**：仅私有导出与合成SQLite、真实固定ops禁网CLI；没有生产连接或通知；纯文档检查，不跑全量门禁。详见[核查与计划](../../archive/docs/T_OPS_32_PATH_TAIL_PLAN_CODEX_20261021.md)。

## 2026-10-21（Rust 运维显式目录与日报失败边界）

### [DEC-20261021-01] RP-01/02 两业务文件修复授权（codex）

- **背景**：12场景私有CLI/源码探针确认缺目录回退旧库/旧状态位置，以及坏库日报仍报零资金/正常/空仓。
- **决策与批准**：用户在本会话明确“开始修复吧”，对应已报备6b757a4计划，授权main.rs、heartbeat.rs及正式测试；真实CLI反向用例先行。批准消息精确时刻未提供，不以提交/记录时间代替。
- **影响**：仅ops目录选择/错误传播与日报可信数据展示，保持未配置兼容、各角色CLI覆盖、universe实体、pool回退、模型/风险参数/轮换算法与通知策略。不改生产交易引擎或共享crate。
- **验证**：先旧实现反例，再定向xnlh-ops测试、该包静态检查/契约审计和独立审查；最终含代码候选仍须全量13/13。
- **部署**：未授权合main、生产读库、部署/回滚或真实通知；所有测试仅私有夹具。主工作树既存CLAUDE.md及.claude/settings.json删除不属于本批，保留用户修改。
- **计划依据**：[第三批最小范围与原始证据](../../archive/docs/T_OPS_32_RUST_PATH_PLAN_CODEX_20261021.md)。

- **最终验证追加**：固定业务4533c22，新ops82b92561；93单测+14真实CLI与独立复核通过，全量13/13、数字退出0（436passed/6skipped）。收据/source绑定见修复报告；main/部署尚未批准，主工作树两项外部规则文件删除未动。

- **合入事实追加**（2026-10-21 05:31:25 UTC记录）：用户明确“合入”，codex将已验收1635bf98e626a7fcc704685bd7bc326e5b5e3c1f纯快进推送refs/heads/main，并以ff-only同步本地主干；两端SHA一致。已核对受测4533c22到合入候选Rust差分为空；未部署，未读取生产库，原有两项用户删除逐字节保留。本状态在独立文档分支提交，留下一批纳入。

## 2026-10-20（T-OPS-32 第二批 Go 配置与同步目标）

### [DEC-20261020-04] 两文件本地修复授权（codex）

- **背景**：真实Go入口证明显式账本缺库回退旧库、配置文件目录被忽略；同步本地目标另行硬编码。
- **决策与批准**：用户当次会话明确“按这两文件范围修”，确认a817832计划；仅paths.go/sync.go和正式回归，不修改universe职责。批准消息精确时刻未提供，记录时间不冒充批准时间。
- **影响**：数据目录按环境变量>文件>未配置兼容解析；trading/alpha同步落点对齐读取Config。不更改SSH来源、选池、策略、Rust/风控或公开规则。
- **验证**：旧源码配最终回归直接退出1，新实现真实配置→同步→诊断读回通过；Go race/vet及独立审查通过，固定业务33d2dd0全量13/13、数字退出0（436pass/6skip）；最终全量证据见[修复报告](../../archive/docs/T_OPS_32_GO_CONFIG_SYNC_FIX_CODEX_20261020.md)。
- **部署**：仅本地私有fixture执行，不连接生产/读生产库/真实同步；main合入和部署另批。

## 2026-10-20（T-OPS-32 首批非回测显式目录边界）

### [DEC-20261020-03] 首批五文件路径修复范围（codex；候选实施，未合入）

- **背景**：私有源码/SQLite与真实Go诊断入口证明显式A缺库仍能改读旧B；不统一角色会混入错误数据。
- **决策与批准**：用户当次会话明确“按这个范围修”，确认64da25f计划的五业务文件及回归；只修Universe/Flask行情边界、Feed/Auditor默认路径和Go诊断HL角色，保留未配置兼容。宿主未提供消息精确时刻，不以记录时间代替批准时间。
- **影响**：不搬库拔链、不拆模块改import名称、不改_DB_PATH及桥接选池实体、不改Go配置.env加载、Rust交易/风控/模型。合main与生产操作另批。
- **验证**：旧实现反例、45项Python定向、Go ops race/vet及独立审阅已完成；dotenv时序反例已修。同一业务SHA9240897最终全量13/13、直接数字退出0、436passed/6skipped；首次网络隔离环境11/13及修正环境证据均保留，详见修复报告。
- **部署**：未批准、未执行本批上线，不继承告警工具发布权限。
- **后续合入事实**：用户随后明确“合入”，codex已快进推送c2c7fd37d13099a9d4e80ffcf7e066f4c4b368d4并核对main/origin一致；本批仍未部署。后续Go配置与同步计划尚未确认，不视为继承首批修复授权。
- **证据**：[批准计划](../../archive/docs/T_OPS_32_NON_BACKTEST_PLAN_CODEX_20261020.md)、[实施与收据](../../archive/docs/T_OPS_32_NON_BACKTEST_FIX_CODEX_20261020.md)。

## 2026-10-20（ALERT-DELIVERY 运维工具单文件发布）

### [DEC-20261020-02] 告警工具单文件发布（codex；已部署限定核验）

- **背景**：告警诊断去URL令牌及动态HTML转义修复已合main@2a0ac36；业务69b66a1全量13/13通过，ops92项、20次CLI重载证据已归档，真实Telegram收件未验证。
- **决策**：复用干净业务来源`69b66a195305d7c4dcf71ae95b11d99dd4b3cab0`构建并已绑定收据的ops；合入版本`2a0ac36aaa06c11776ee5f52747fa6ef0422d9ac`的Rust源码与其一致。main全树diff为空，不重新编译或重复门禁。新SHA256 `38756e4a2cc546f3113d6169c00507592696b12e402cdd3f4f9e3a8bb9c82e33`；预期旧SHA `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`。
- **影响**：仅上传/两层核验/备份/stage/原子替换`/opt/xnlh/bin/xnlh-ops`（必要sudo安装与属主维护），三服务均不重启。获准发布前即时与发布后mode=ro backup副本核查、自然cron观察及当批临时目录清理。不改配置、cron、Gate、策略或凭据，不试单、不人工触发通知，不自行回滚。
- **验证**：09:20只读副本基线：账面785.76031/空仓、peak805.651642、熔断0、连亏0、Gate ON、未决键0，交易所实时状态未知。实际写入前刷新副本与服务/文件身份；任一未知或漂移停止。保留本地原始收据和远端备份，实际执行与前后副本比较见下项；不宣称交易所实时状态已核。
- **部署**：09:26:56 UTC发布前即时backup核查通过；09:27:51旧ops d6141b1f备份至`/opt/xnlh/backup/alert-delivery-20261020-69b66a1/`，manifest SHA5ca757cf54b21ddf3ed611608c67f8e0d90d07cffa738c79484d723dcd74259e，新gzip与stage两层核验；09:28:26再次硬断言旧SHA/三服务身份/备份，原子替换ops并核新38756e4a、0755/root:root。real2581079、dashboard2613783、collector1755712及原启动时点/NRestarts0均不变，运行realSHA80fb4cf1未变。09:28:51部署后backup校验通过，完整资金/风控/Gate/未决键/成交/池业务字典与前副本一致；09:30:01自然heartbeat OK、09:30:24引擎心跳新鲜；09:30:40精确清理当批temp/stage，旧备份及收据保留。实际Telegram收件与交易所实时账户未验证，不用正常cron提升证明。未回滚，文档待批准合main。
- **批准人与时刻**：用户当次会话明确回复“执行部署”，对应此前报备的ops单文件范围、无服务重启及前后backup核查。宿主未提供消息精确时刻；本条记录写入于2026-10-20 09:25:05 UTC，不把记录时间冒充批准时间。
- **证据**：[前基线及完整授权范围](../../archive/docs/T_DEP_20261020_ALERT_BASELINE_CODEX.md)、[实施与发布准备](../../archive/docs/T_FIX_20261020_ALERT_DELIVERY_CODEX.md)。

## 2026-10-20（MONITOR 监控与共用面板资源限定发布）

### [DEC-20261020-01] 来源ab3693a的ops与两份面板资源部署（codex；已部署限定核验）

- **背景**：MON01–03、GO-CONFIG及GO-HEARTBEAT均已验收合main，云端尚未更新相关文件。本地Go工具已更新，现役云端面板为Python，因此仅发布ops与共用JS/HTML，不部署Go服务或改动交易引擎。
- **决策**：以干净业务来源`ab3693ab4ed3e2dc33bd74a7ba2793634cc9b632`固化的三文件包为唯一发布物。新ops SHA256 `d6141b1f11356c55b2c7b19e7e1bf7f5671ed3f8590324a49e652f104ebea062`；JS `95e7296f8d89d1ce39392480a1d9ec752258867231ba9cece0fc628a9df90e15`；HTML `5bdc9b9ac3da5691e20d165b455ac1332347a17b5c1f98b485562f06894b4a96`。app.py与CSS不替换，权限属主沿用旧目标。
- **影响**：仅上传、备份、stage与原子替换三文件，并停启`xnlh-dashboard`；不替换/停启`xnlh-real`或collector，不修改配置/cron/Gate/策略，不试单、不读凭据。回滚未获本次授权，不自动执行。
- **验证**：来源构建时git diff/status为空；既有全量13/13及本轮Rust心跳9项、Go巡检定向、双端前端/Flask只读24项已通过。2026-10-20 08:06:12 UTC重新导出backup，两级摘要/完整性/本地只读不变性通过：最新08:05:46 UTC账面equity/capital785.76031、空仓；peak805.651642、熔断0、连亏0、Gate ON/asof06:00、未决键0。真实交易所挂单未核查，不把账面空仓升格。
- **部署**：2026-10-20 08:08:09 UTC上传/双层及3文件校验/原件备份/同目录stage完成；08:08:37 UTC再次核身份、只停dashboard并原子替换3文件；08:08:40 UTC确认新dashboard PID2613783/active。real PID2581079及运行/磁盘SHA80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471、collector PID1755712/NRestarts0/启动时间均未变化。新ops d6141b1f、JS95e7296f、HTML5bdc9b9a逐字节核验与元数据通过，app.py/CSS未变。原件3/3已核对留`/opt/xnlh/backup/monitor-20261020-ab3693a/`，manifest SHA9df121fc0e72e1c594c89c7338e8f80afd063c6d2e5998e9aead5923b7172d89；无stage残留。
- **部署后验证**：08:09:13 UTC源库mode=ro backup，两级摘要/完整性/本地只读不变性通过，08:08:57最新账面资金/权益785.76031、空仓、风控/Gate完整字段/未决键/成交与池与前副本逐字段一致；未以文件SHA相等代替业务比较。08:10:01自然cron心跳OK；回环未认证三路HTTP401，未核认证后页面或交易所实时挂单。08:10:40精确清理临时目录，保留备份/本地证据；无回滚，文档尚未合main。
- **批准人与时刻**：用户在本会话对具体“上传、备份并替换运维工具与两份面板资源，仅重启面板并取部署前后副本核对”的请求回复“允许”，授权codex执行该批次；包含必要的sudo安装/属主维护与dashboard控制。宿主未提供批准消息精确时间；不以08:06取副本时间代替批准时间。先前单独“允许”仅授权07:52账本取证，本条记录后一次部署授权，两者不混用。
- **证据入口**：[发布清单及执行收据](../../archive/docs/T_DEP_20261020_MONITOR_PREFLIGHT_CODEX.md)。具体回滚命令已列该文档，仅另获明确授权后使用。

## 2026-10-18（OPEN-01 核心交易引擎与运维工具生产部署与前后基线验证）

### [DEC-20261018-03] 生产发布 99cd4a6 核心引擎 xnlh-real 与运维工具 xnlh-ops (OPEN-01 开仓生命周期与未决订单恢复) 部署与前后基线验证登记 (执行人 agy)

- **背景 / 决策 / 影响 / 验证 / 部署**
  - **背景**: 针对开仓生命周期与未决订单恢复缺陷（OPEN-01），在完成 R1-R6 重构、B1-B4 成交集合与持仓归属校验、C1-C4 事务解耦与方向核验、D1-D3 状态矛盾校验与 HTTP 分页截断拦截、E1 有符号字段解析修复及只读 DTO 契约误报消除后，代码通过全量门禁 13/13 PASS 并快进合入 `main@99cd4a6`。在完成本地 release 构建（未独立验证跨环境重建一致性）（real SHA256 `80fb4cf1...`，ops SHA256 `03370ad0...`）、两级哈希留底、隔离 dry-run 冒烟测试及前置数据库只读副本取证核对（$785.76031 / 0 仓 / 连亏 0 / Gate ON / 0 影子单）后，用户在会话中明确回复“执行部署”，授权本次部署 real 与 ops，包含上传、备份、暂存、停启服务、停服后及部署后副本核查和清理（未授权二进制回滚）。agy 按照预检清单及第 5 节严格硬断言执行生产部署与全量验证。
  - **决策**:
    - 发布生产二进制 `/opt/xnlh/bin/xnlh-real`（8,140,760 字节，SHA256 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`）与 `/opt/xnlh/bin/xnlh-ops`（8,211,032 字节，SHA256 `03370ad06f88799d7173b72a9044581ee5cb51b05ba48748b11ac19e01765e2d`）；
    - 不改动 Go 工具、配置、参数或任何策略代码；
    - 执行停服前动态读取运行 PID 2572245 的 `/proc/2572245/exe` 与磁盘旧 SHA（real `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`，ops `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14`）硬断言；
    - 独立创建全新备份目录 `/opt/xnlh/backup/deploy-open01-20261018-99cd4a6/` 保存旧版原件并生成 `manifest.sha256` 校验；
    - 在同目录 `/opt/xnlh/bin/` 创建 stage 文件设置 755 root:root 并核验新 SHA；
    - 停服硬断言确认 `inactive`、`MainPID=0`，无残留 real 进程；
    - 停服瞬间导出第二份 mode=ro backup `trading_log_stopped.db` 下载核验空仓基线；
    - 同目录 `mv -T` 先替换 ops 后替换 real，每步硬断言新磁盘 SHA；启动 real 服务；
    - 启动后核验新 MainPID（2581079）、运行 `/proc/2581079/exe` 与磁盘新 SHA `80fb4cf1...`、参数签名 `bd92ed9d...` 零漂移、独占锁、标的池加载及连续新鲜心跳；
    - 导出第三份 mode=ro backup `trading_log_deployed.db` 下载比对前后基线一致性；
    - 物理清理远端专属临时目录 `/tmp/xnlh-deploy-open01-99cd4a6/`，确认 stage 文件已被原子消费，保留远端备份与本地三份副本及证据。
  - **影响**:
    - 替换并重启生产核心交易引擎 `xnlh-real`，升级运维工具 `xnlh-ops`；
    - 现役其他服务（`xnlh-dashboard`、`xnlh-market-collector`）不受影响，保持运行；
    - 部署边界账本相邻记录间隔 118 秒（16:33:32 → 16:35:30 UTC）；不据此声称精确停服时长。
  - **验证 (2026-10-18 16:33 ~ 16:38 UTC)**:
    - 停服前旧 SHA 断言：当前 PID 2572245 运行 `/proc/2572245/exe` 与磁盘 real SHA 均为 `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`，ops 磁盘 SHA 为 `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14`，无漂移；
    - 备份创建与校验：`/opt/xnlh/backup/deploy-open01-20261018-99cd4a6/` 下 `xnlh-real.bak-20b9bf18` 与 `xnlh-ops.bak-ff912e77` 经 `manifest.sha256` 校验全部 OK；
    - 同目录 stage 创建与核验：两文件位于 `/opt/xnlh/bin/` 同文件系统，权限 755 root:root，新 SHA 硬校验全部 OK；
    - 停服确认：`systemctl stop xnlh-real` 后，确认 `inactive`、`MainPID=0`，无残留 real 进程；
    - 停服后第二份 backup（16:33:32 UTC）：原件 SHA `0d2d7cb5f404fbbbf42cd26c47322300d0d5a2a8d1701f52b01e190f7f592050`，压缩包 SHA `94fa018b5d3fb464733e5d25397f072d165661f7842c6baadab98bacb1dc4ccb`；本地实测快照 `id=81785` 为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，未熔断，Gate ON，0 SL 影子单；
    - 原子替换与启动：`mv -T` 先替换 ops 后替换 real，每步硬断言新磁盘 SHA；启动 real 服务，状态 `active`，新 MainPID `2581079`，运行 `/proc/2581079/exe` SHA256 严格为 `80fb4cf155b9025840d9d0d94783d7be205f20be2d5b6edf40796a378e584471`；
    - 运行状态核实：参数签名 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85` 零漂移；独占锁 `/opt/xnlh/data/real_engine.lock` 成功获取；10 HIP-3 DEX 汇聚与 5 标的选池加载正常；持续产生新鲜心跳（16:35:32, 16:36:06, 16:36:37, 16:37:11 等）；
    - 部署后第三份 backup（16:35:30 UTC）：原件 SHA `0048958f244f533e0c93d738b19968a1507a40708a966a52f28c82049129f110`，压缩包 SHA `82faef4c3e8fc55ca7055a1e98deafad539c0b78689da0bf984399539b40aec9`；本地实测快照 `id=81786` 严格为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，Gate ON，无任何 SL 影子键，前后基线零异常漂移；
    - 远端清理：stage 文件已被原子消费，专属临时目录 `/tmp/xnlh-deploy-open01-99cd4a6` 已彻底删除（返回 `CLEAN`）。
  - **批准人与时刻**: 用户在会话中明确回复“执行部署”，授权本批 real 与 ops 的生产部署、暂存、备份、停启服务及三份副本验证（未授权二进制回滚）；实际执行完成于 2026-10-18 16:38 UTC；批准消息的精确时刻未随本报告提供，不以执行完成时刻代替批准时刻。

- **codex 独立验收补记（2026-10-18 17:03:07 UTC）**：服务、运行/磁盘双摘要、ops 摘要、旧备份、manifest 和清理状态只读核实通过；已有三份副本的全部 shadow_state、选池、20 笔成交计数及账面资金/空仓状态一致。重启后所见 52 次心跳最大间隔 34 秒，窗口未见 panic/ERROR/SL-Guard Warning。部署账本间隔 118 秒；首次执行中断原因及完整操作时序缺原始步骤输出，未独立还原。交易所实时账户、自然成交/保护行为未验证。统一候选等待用户批准，详见部署报告第十节。

## 2026-10-18（STOP-03 核心交易引擎生产部署与前后基线验证）

### [DEC-20261018-02] 生产发布 426eaa7 核心引擎 xnlh-real (STOP-03 撤单结果不确定追踪、重试与重启恢复) 部署与前后基线验证登记 (执行人 agy)

- **背景 / 决策 / 影响 / 验证 / 部署**
  - **背景**: 针对撤单结果不确定时的追踪、重试与重启恢复缺陷（STOP-03），在完成 C1 剥离恢复函数节拍、C2 转存原子事务化与失败保护、C3 严格保护约束公共收口与降级隔离，全量发布门禁 13/13 PASS，代码合入 `main@426eaa7` 之后；在完成本地 release 构建（未独立验证跨环境重建一致性）（SHA256 `20b9bf18...`）、两级哈希留底、隔离 dry-run 冒烟测试及前置数据库副本取证（`75dce1d7...`，账面持仓 `__FLAT__` 0 仓，权益 `$785.76031`，Gate ON，影子单队列空）后，用户在会话中明确回复“执行部署”，授权本次部署 real，包含上传、备份、暂存、停启服务、停服后及部署后副本核查和清理（未授权二进制回滚）。agy 按照预检清单及第 4 节严格硬断言执行生产部署与全量验证。
  - **决策**:
    - 发布生产二进制 `/opt/xnlh/bin/xnlh-real`（7,972,888 字节，SHA256 `20b9bf18e7a173c8def40f623376430703ed40622912bdf5911a5906f5cf0a60`）；
    - 不更新 `xnlh-ops`、不改动 Go 工具、配置、参数或任何策略代码；
    - 执行停服前运行与磁盘旧 SHA（real `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2`，PID 2565941）硬断言；
    - 独立创建全新备份目录 `/opt/xnlh/backup/deploy-stop03-20261018-426eaa7/` 保存旧版 `xnlh-real.bak-fdac59eb` 并生成 `manifest.sha256` 校验；
    - 在同目录 `/opt/xnlh/bin/` 创建 stage 文件 `/opt/xnlh/bin/xnlh-real.stage-426eaa7`（755 root:root）并核验新 SHA；
    - 停服硬断言确认 `inactive`、`MainPID=0`，无残留 real 进程；停服瞬间导出第二份 mode=ro backup 下载核验空仓基线；
    - 同目录 `mv -T` 原子替换 real，硬断言磁盘新 SHA；启动 real 服务；
    - 启动后核验新 MainPID（2572245）、运行 `/proc/2572245/exe` 与磁盘新 SHA `20b9bf18...`、参数签名 `bd92ed9d...` 零漂移、独占锁、标的池加载及连续新鲜心跳；
    - 导出第三份 mode=ro backup 下载比对前后基线一致性；
    - 清理远端专属临时目录 `/tmp/xnlh-deploy-stop03-426eaa7/`，确认 stage 文件已被原子消费，保留远端备份与本地三份副本及证据。
  - **影响**:
    - 替换并重启生产核心交易引擎 `xnlh-real`；
    - 现役其他服务（`xnlh-dashboard`、`xnlh-market-collector`）不受影响，保持运行；
    - 服务停服中断窗口约 3 分钟（含停服瞬间第二份只读 backup 导出、压缩下载与本地硬断言核验）。
  - **验证 (2026-10-18 09:04 ~ 09:13 UTC)**:
    - 停服前旧 SHA 断言：当前 PID 2565941 运行 `/proc/2565941/exe` 与磁盘 SHA 均为 `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2`，无漂移；
    - 备份创建与校验：`/opt/xnlh/backup/deploy-stop03-20261018-426eaa7/` 下 `xnlh-real.bak-fdac59eb` 经 `manifest.sha256` 校验全部 OK；
    - 同目录 stage 创建与核验：`/opt/xnlh/bin/xnlh-real.stage-426eaa7` 权限 755 root:root，新 SHA `20b9bf18...` 及大小 7,972,888 字节硬校验 OK；
    - 停服确认：`systemctl stop xnlh-real` 后，确认 `inactive`、`MainPID=0`，无残留 real 进程；
    - 停服后第二份 backup（09:06:18 UTC）：原件 SHA `0822d6bc9f055d44a5e88de62961039623f19a74614f4dab36bb2c7c0cf0172b`，压缩包 SHA `4473bead2ef0b12b327edc921e16411df0407b9eaa3004161c5de637e997330d`；本地核验实测快照为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，未熔断，Gate ON，0 SL 影子单；
    - 原子替换与启动：`mv -T` 原子替换 real，立即断言磁盘新 SHA；启动 real 服务，状态 `active`，新 MainPID `2572245`，运行 `/proc/2572245/exe` SHA256 严格为 `20b9bf18...`；
    - 运行状态核实：参数签名 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85` 零漂移；独占锁 `/opt/xnlh/data/real_engine.lock` 成功获取；10 HIP-3 DEX 汇聚与 5 标的选池加载正常；持续产生新鲜心跳（09:09:31, 09:10:04 等）；
    - 部署后第三份 backup（09:11:30 UTC）：原件 SHA `65b09057deeed9cb3af8e08a3d08f07ef7b51c2c2ba69e9e3ace0ed740594507`，压缩包 SHA `3f0f32db86d62682982ac7ca2b87af5ab8fb172e8d8e543f7cc237e89e7fb16a`；本地核验实测快照严格为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，Gate ON，无任何 SL 影子键，前后基线零异常漂移；
    - 远端清理：stage 文件已被原子消费，专属临时目录 `/tmp/xnlh-deploy-stop03-426eaa7` 已彻底删除（返回 `CLEAN`）。
  - **批准人与时刻**: 用户在会话中明确回复“执行部署”，授权仅更新 real 的生产部署、暂存、备份、停启服务及三份副本验证（未授权二进制回滚）；实际执行完成于 2026-10-18 09:13 UTC。

## 2026-10-18（已合入修复统一发布生产部署与前后基线验证）

### [DEC-20261018-01] 生产发布 17dd3c4 核心引擎 xnlh-real 与运维工具 xnlh-ops 部署与前后基线验证登记 (执行人 agy)

- **背景 / 决策 / 影响 / 验证 / 部署**
  - **背景**: 针对 Go 止损对账、Rust 运维对账及 hl-client 持仓解析输入与未决 DEX 跨轮恢复三项已合入主干（基线 `origin/main@17dd3c4`）的修复，在完成本地 release 构建（未独立验证跨环境重建一致性）、两级哈希留底、生产只读取证及阶段一数据库副本取证后，用户对 codex 列出的阶段二部署范围回复“是”，明确授权本次部署及约定的中止恢复（未授权二进制回滚）。agy 按照预检清单及第 8 节严格硬断言执行生产部署与全量验证。
  - **决策**:
    - 发布生产二进制 `/opt/xnlh/bin/xnlh-real`（7,882,968 字节，SHA256 `fdac59eb89c56d0804d9b4b28d95efd25ce317bae4248b0b132a7c02bfc163a2`）与 `/opt/xnlh/bin/xnlh-ops`（8,209,048 字节，SHA256 `ff912e777f2e73d97aaee8cc93ba205490de247ecd501c9e25e889e994682e14`）；
    - Go 工具仅本地更新，不上传生产；不修改业务配置、参数、策略或生产数据库；
    - 执行停服前运行与磁盘旧 SHA（real `123815cb...`，PID 2548010；ops `4b13d19b...`）硬断言；
    - 独立创建备份目录 `/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/` 保存原件 `xnlh-real.bak` 与 `xnlh-ops.bak`，写入 `manifest.sha256` 并校验；
    - 创建同目录精确 stage 文件 `/opt/xnlh/bin/xnlh-real.stage-17dd3c4` 与 `xnlh-ops.stage-17dd3c4`（755 root:root）并硬断言新 SHA；
    - 停服确认 `inactive`、`MainPID=0`，无残留进程；停服后导出第二份只读 backup 下载核验空仓基线；
    - 依次 `mv -T` 原子替换 ops、real，每步硬断言新 SHA；启动 real 服务；
    - 启动后核验新 MainPID、运行与磁盘新 SHA、参数签名、独占锁、池加载及新鲜心跳，导出第三份只读 backup 对比基线一致性；
    - 清理远端专属临时目录 `/tmp/xnlh-deploy-20261018-batch-17dd3c4`，保留本地三份完整副本、两层摘要与原始日志。
  - **影响**:
    - 替换并重启生产核心交易引擎 `xnlh-real`，升级运维工具 `xnlh-ops`；
    - 现役其他服务（`xnlh-dashboard`、`xnlh-market-collector`）不受影响，保持运行；
    - 服务停服中断窗口约 1 分 20 秒（含停服瞬间第二份只读 backup 导出、压缩下载与本地硬断言核验）。
  - **验证 (2026-10-18 04:21 ~ 04:30 UTC)**:
    - 停服前旧 SHA 断言：当前 PID 2548010 运行 `/proc/2548010/exe` 与磁盘 SHA 均为 `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06`，ops 磁盘 SHA 为 `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`，无漂移；
    - 备份文件创建完成：`/opt/xnlh/backup/deploy-batch-20261018-17dd3c4/` 下 `xnlh-real.bak` 与 `xnlh-ops.bak` 经 `manifest.sha256` 校验全部 OK；
    - 同目录 stage 创建与核验：两文件位于 `/opt/xnlh/bin/` 同文件系统，权限 755 root:root，新 SHA 硬校验全部 OK；
    - 停服确认：`systemctl stop xnlh-real` 后，确认 `inactive`、`MainPID=0`，无残留进程；
    - 停服后第二份 backup（04:23:52 UTC）：原件 SHA `800fb8ea2dcc595668003a8c5f4948e42a7e17c8a8f49853bb1607149eb3919d`，压缩包 SHA `4a381dbdd8020754956dff0b61a0a8df4613b882ce2c401b33cebe2ea161e18b`；本地实测快照 `id=80428` 为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，未熔断，Gate ON；
    - 原子替换与启动：`mv -T` 先替换 ops 后替换 real，每步硬断言新 SHA 匹配；启动 real 服务，状态 `active`，新 MainPID `2565941`，运行 `/proc/2565941/exe` SHA256 严格为 `fdac59eb...`；
    - 运行状态核实：参数签名 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85` 零漂移；独占锁 `/opt/xnlh/data/real_engine.lock` 成功获取；10 HIP-3 DEX 汇聚与 5 标的选池加载正常；持续产生新鲜心跳（04:25:27, 04:26:00, 04:26:31, 04:28:39, 04:29:12, 04:29:43）；
    - 部署后第三份 backup（04:26:30 UTC）：原件 SHA `80de8782835b3aab69a2be8d1f5883dc9c4a8d7624bad3c211ad03f204fe21ae`，压缩包 SHA `3d47edb3dca9f0ae84ff2ee541dc7986dbf98c826ff307d5c5a27fad7ef545a7`；本地实测快照 `id=80431` 严格为 `__FLAT__`，equity `$785.76031`，0 仓，连亏 0，Gate ON，前后基线零异常漂移；
    - 远端清理：stage 文件已被原子消费，专属临时目录 `/tmp/xnlh-deploy-20261018-batch-17dd3c4` 已彻底删除。
  - **批准人与时刻**: 用户对 codex 明确列出的部署范围回复“是”，授权本次部署及约定的中止恢复（未授权二进制回滚）；实际执行完成于 2026-10-18 04:30 UTC。授权消息未提供精确UTC时间，不编造批准时刻。agy交付f367e29；codex于04:34:43 UTC只读核验运行/磁盘新摘要、备份旧摘要、服务与清理，并独立比对三份本地副本，限定发布验收通过。统一候选 `codex/T-DEP-20261018-BATCH-acceptance`，未合入 main。完整证据与边界见[部署报告第9节](../../archive/docs/T_DEP_20261018_BATCH_PREFLIGHT.md#9-codex-独立验收2026-10-18-043443-utc)。

## 2026-10-17（STOP-01 核心交易引擎部署与验证）

### [DEC-20261017-01] 生产发布 e23f5db 核心引擎 xnlh-real (STOP-01) 部署与前后基线验证登记 (执行人 agy)

- **背景 / 决策 / 影响 / 验证 / 部署**
  - **背景**: 针对订单查询失败后旧 SL 存活缓存压制本地止损的缺陷（STOP-01），在完成离线复现、最小修复、返工预审、统一汇总及全量门禁 13/13 PASS（`e23f5db`）后，经方案返工与阶段一数据库副本取证，用户在会话中明确回复“执行部署”，授权 agy 按照预检清单执行生产二进制原子替换、前后 SQLite backup 对照及服务重启。
  - **决策**:
    - 仅发布生产二进制 `/opt/xnlh/bin/xnlh-real`（源码基线 `e23f5db941f0fa6e4de6dac6868b72073b4bc342`）；
    - 绝对不更新 `xnlh-ops`、Go 面板或任何 Python/Shell 脚本；
    - 执行停服前当前运行/磁盘旧 SHA 硬断言（`f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`，7,878,648 字节）；
    - 在同目录 `/opt/xnlh/bin/` 创建 stage 文件设置 755 root:root，备份旧版至 `/opt/xnlh/bin/xnlh-real.bak-f69dc785` 并核验 SHA；
    - 停服务确认 MainPID=0 后，同目录 `mv -T` 原子替换，启动服务；
    - 部署前后各取一次只读 SQLite backup，严格比对账面持仓、权益、连亏、熔断与 Gate；
    - 严禁线上人为试单、人为强开 Gate 或人为切网故障演练，保持系统在自然行情事件中持续观察。
  - **影响**:
    - 仅替换并重启生产核心交易引擎 `xnlh-real`；
    - 现役其他服务（`xnlh-dashboard`、`xnlh-market-collector`）不受影响，保持运行；
    - 服务中断仅限于原子替换与重启窗口（约 8 秒）。
  - **验证 (2026-10-17 04:52:08 ~ 04:55:06 UTC)**:
    - 部署前即时 backup 验证：SHA256 `e33f08622e49a62ebcc9c8a1edb55c31c8342b732cf61566bb219de2ffed2429`，账面持仓 `__FLAT__`，权益 `$785.76031`，连亏 0，熔断未触发，广度门禁 ON；
    - 发布物两级哈希核验：gzip `b2c1d0b199103ec1b1ca6db6d2764f7b1191388b9c8e0c80a9915cfe418c4c05` (3,774,137 字节)，未压缩 `123815cb76a20126b730185dab7e93a447f76dc695d86216cb0c704656ebde06` (7,881,848 字节) 严格吻合；
    - 停服前旧 SHA 断言：当前 PID 2349429 运行 `/proc/2349429/exe` 与磁盘 SHA 均为 `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`，大小 7,878,648 字节，无漂移；
    - 备份文件创建完成：`/opt/xnlh/bin/xnlh-real.bak-f69dc785` SHA256 匹配 `f69dc785...`；
    - 同目录 stage 与原子替换：`mv -T` 替换完成，替换后磁盘 SHA 严格为 `123815cb...`；
    - 启动后双通道交叉核验：服务状态 `active`，新 MainPID `2548010`，`/proc/2548010/exe` 与磁盘二进制 SHA256 均为 `123815cb...`；
    - 首周期 Boot 日志正常：独占锁获取成功，连接 Hyperliquid WS 订阅 AllMids，加载 5 标的，同步 360 bars，广度门禁 CLOSED (ON)，首心跳 `Equity: $785.76 | Margin: $0.00 | Positions: 0 | Exposure: 0.0%`；
    - 部署后即时 backup 验证：SHA256 `72485777fafa4f523b3b5e62a8c541540fae987686426b3542d479dde35e732d`，最新持仓快照 `__FLAT__`，equity `$785.76031`，无未决挂单，数据链写入正常；
    - 远端专属临时目录 `/tmp/xnlh-deploy-sl01-e23f5db` 已彻底清除。
  - **批准人与时刻**: 用户在会话中明确回复“执行部署”（记录时刻 2026-10-17 04:48:30 UTC）；实际部署与验证完成于 2026-10-17 04:55:06 UTC。本分支未合入 main，主干合入须单独审批；回滚须用户另行明确授权。

## 2026-10-15（后续运行正确性检查方向）

### [DEC-20261015-01] 以独立业务事实识别无报错的设计与运行缺陷

- **背景 / 用户意图**：用户担心Rust程序能够正常编译和持续运行，却存在不报错的设计漏洞，出了问题本人不知道；明确要求把讨论过的方向记入项目，供codex后续主审和安排任务。该意图延续DEC-20261014-04的分工与范围控制。
- **决策**：当前修复与验收完成后，运行维护优先验证业务关系、独立观测、异常发现及恢复能力；以“发现→核实→限制影响→恢复→留证”为目标。先核查仓位与止损保护，再检查请求结果不确定和重启恢复，其他风险按事实排序。进程存活、无ERROR或单测通过不单独作为业务正确的证明。
- **方向索引**：TASK_BOARD“后续运行正确性检查方向”保存十项问题：业务事实与保护、监控自身、多模块共同错误、结果不确定、中断恢复、状态交界、数据/数值、运行身份/版本、外部变化、资源退化与人工处置。每项都是待选检查方向，尚非已确认缺陷或已执行审计；保留原13项准则，不把它们替换成新标准。
- **原13项的定位**：用户追问Claude原13项是否仍有参考价值。保留其质量/执行/同源性基线作用及全部原指标，按版本、时间窗与证据状态使用，不把全勾当安全证明；新方向补足静默业务错误与恢复场景。门禁次数、无ERROR、样本数或传输哈希各有证明范围，不能互相替代或扩大成系统可靠/盈利保证；本次未重订阈值，也未自动生成十三项整改工程。
- **扩展目标补充（2026-10-15 08:36:32 UTC登记）**：用户要求各部分保留扩展余地，未来可在突破模型之外接入其他模型，提出震荡环境模型的设想。后续检查兼顾现有接口复用、模型/版本标识、资金预算、仓位/订单归属和独立启停；账户级风控共同约束，策略适用门禁分别界定，新增模型不能借旧模型停开仓而绕过现有保护。同标的净仓与保护单所有权先验证；新模型按既有回测/Shadow/实盘纪律推进。当前不研究或部署新模型，不承诺震荡期盈利，也不声称完整多模型生产架构已经实现。
- **准备范围与统一入口（2026-10-15 09:07:12 UTC登记）**：用户澄清“现在不搞，主要做预备，方便后面接入跟维护”，并要求与此前焦点放在一起。TASK_BOARD原十项运行检查方向增加“后续模型接入与维护准备”，统一关联[接口核查与复现](../../archive/docs/MODEL_INTERFACE_REVIEW_20261015.md)：保存接口输入输出/调用地图、可复用与突破绑定的区别、模型身份/预算/持仓和保护单归属及接入验证清单。现在到文档记录为止；真实模型规格确定后才按需要补最小适配，不启动第二模型、插件平台或预先重构。两项已发现问题保留独立状态，不能以未来扩展名义扩大当前工程。本统一候选汇总此前df18cc7与86824d7，旧候选留作追溯，无须再分别合入。
- **推进方式与停止条件**：codex按风险选择具体场景，优先复用现役运维/对账/告警工具；证据带版本与UTC时间窗，区分缺陷、缺证据、事件待观察与限定验证通过。检查失败或资料过期显示未知，不等同于正常/空仓；已有能力足够就结束，有缺陷再分发最小修复。不预设新平台、不启动研究，不因短期亏损反复改策略，也不把每次聊天升级为整改。
- **影响 / 验证**：当前统一候选仅更新TASK_BOARD、DECISIONS及复用此前接口核查归档报告，共三份Markdown；检查内容、链接、Markdown及差分，不跑全量门禁、不重复接口探针。报告内合成验证为此前86824d7留底，本次没有新增测试或运行结论。没有实施监控、故障演练或业务变更，没有读取生产数据库、连接生产或刷新运行结论。当前其他候选状态及生产锚点不据此升级。
- **授权与状态**：用户会话明确“把这些记录一下，当做后面检查的方向”；授权本地文档记录，不包含主干合入或新生产动作。codex登记2026-10-15 08:15:40 UTC（记录时间，不冒称用户发言的精确UTC时刻），分支codex/T-DOC-20261015-runtime-review-direction，基点origin/main@36d59e9，文档候选待批准；原有审批边界保持。
- **统一候选分支**：codex/T-DOC-20261015-review-focus，基于最新远程主干36d59e9；授权仍为本地记录，未取得本候选main合入或任何生产动作批准。登记时间为文档记录时间，不冒称用户消息的精确UTC时间。

## 2026-10-15（工单与审阅经验）

### [DEC-20261015-02] 用反向用例和关键差分预审减少重复返工

- **背景 / 用户意图**：用户认可codex规划验收、agy执行及问题返工的准确性，同时关心效率，并明确要求记录本轮经验。路径任务中，新增参数检查通过仍可能被真实消费者的默认回退绕开；17项通过或13/13门禁不能替代真实业务调用链核查。
- **主审责任**：codex分发前明确能区分对错的反向用例、真实入口/消费者、输入来源和停止条件；跨模块任务覆盖参数/环境/默认/缺失角色等相关组合。场景遗漏也要改进工单，不将返工全部归因于执行者；不为每个轻量任务机械扩展检查清单。
- **协作顺序**：旧实现失败复现→最小修复→定向与真实入口验证→提交/推送草稿供codex审关键差分→处理问题→最终全量门禁→codex最终验收。按SHA与输入/后端/原始日志绑定证据，减少完整门禁之后才发现调用链遗漏的往返。预审不替代含代码主干候选13/13要求、最终验收或用户合入/生产审批；新改动、失败或未解决疑点按需要追加验证。
- **范围与评价**：核对实际执行和skip；区分补丁回归、继承缺陷及证据不足，继承问题单列，紧迫资金/执行风险优先。以减少返工和用户负担、保留独立核查深度为目标，不承诺不再返工，不新增平台或把每次讨论变成整改。
- **影响 / 验证 / 授权**：只更新现有TASK_BOARD协作约定与本决策，检查内容、Markdown链接/围栏和差分；不跑全量门禁、不改业务、规则文件或生产。用户会话“有工作经验那就记下来”授权文档记录；codex登记2026-10-15 13:57:49 UTC（非用户消息精确时刻），分支codex/T-DOC-20261015-review-workflow，基于最新origin/main@2eb4818。待合入，原审批边界不变。

## 2026-10-14（协作分工与短上下文接力）

### [DEC-20261014-04] 固定 codex 主审、外部 Agent 执行及任务停止条件

- **背景 / 用户意图**：用户要求节省 codex 额度，尽量把执行交给其他 Agent，并要求 codex 当好工程修复与规划的“大脑”；短上下文下需把约定持久化。用户期待生活稳定、自由、有安全感，交流温和、直接、理性，情绪表达时先听，不承诺赚钱或系统无风险。
- **分工**：codex 负责定位、排序、取舍、限定范围、分发可复制工单及独立验收；agy 为主要执行者，step 保留给小任务；用户转发工单并批准具体合入/生产动作。轻量文档可由 codex 完成；默认不操作 agy 桌面或代发消息，改用用户复制转发。
- **规划与完成条件**：每张工单写明为什么现在做、完成后解决什么、验收证据和在哪里停止；优先资金/执行风险与结果正确性。区分确认缺陷、证据缺口、真实事件观察、历史阻塞和可选整理，不把清单缺口自动升级为工程。控制范围与同时开工数量，允许给出暂不改、结束该阶段的判断。
- **验收职责**：不能仅按执行 Agent 自报完成；按风险亲自检查关键代码/真实入口，必要时定向复现，核对版本和证据时间窗。判断质量看方向是否准确、返工是否减少、用户负担是否变轻。
- **当前交接**：三 Python 补发布及独立验收文档已合 main@50edd10。Q3 五条风控突变验证工单已给用户，由用户转发 agy，尚未收到报告，不冒称已启动或完成；其后按 Q3 → L3 → Q1 验收推进，T-OPS-32 仍为计划待确认。生产自然恢复/首笔成交及历史快照事项分别保留等待条件。
- **边界与登记**：本约定不改变 AGENTS.md 的分支、主干合入、核心风控、目录/路径或生产审批要求。用户要求“记住”授权本地交接文档登记，不包含主干合入。codex 登记 2026-10-14 08:59:46 UTC，分支 codex/T-DOC-20261014-brain-handoff，基点 origin/main@50edd10；仅两份现有 Markdown，文档检查，无业务修改或生产操作，待下批批准合入。

## 2026-10-14（三文件现役 Python 补发布部署与验收）

### [DEC-20261014-03] 生产发布 28f405b 三份现役 Python 补发布部署与验收登记 (执行人 agy)

- **背景 / 决策 / 影响 / 验证 / 部署**
  - **背景**: 用户在完成 Step 0 生产只读取证及清单报备后，于会话中明确回复“执行”，授权对三份现役 Python 文件执行补发布。业务源码固定为 `28f405b8528d5f470db1329098c606cdeb0f7510`（即当前主干 HEAD 在该三文件上零差异）。执行人由用户指定为 `agy`，按 codex 修订的预检清单执行分段部署。
  - **决策**: 仅替换生产 `/opt/xnlh/quant/hl/feed_watch.py`（429 阶梯退避）、`/opt/xnlh/quant/trading/db.py`（连接超时与 busy_timeout 5000ms）、`/opt/xnlh/quant/trading/pool_bridge.py`（显式 5000ms）；旧生产原件及 manifest、Step 0 基线 JSON 备份至 `/opt/xnlh/backup/T-CLOSE-20261014-python/`；仅重启 `xnlh-dashboard`，绝对不重启 `xnlh-real` 与 `xnlh-market-collector`；不访问生产数据库，不改动 Gate，不修改 cron/unit/凭据/策略阈值，不手动试单。
  - **影响**: 仅影响现役三 Python 源文件及 dashboard 运行时环境。`xnlh-real` 与 collector 的 PID/启动时间保持原值；限定心跳窗口未见 >90s 间隔，不将此写成采集数据全程零中断。
  - **验证 (2026-10-14 07:27:04 UTC)**:
    - Step 0~Step 5 逐段成功（退出码均为 0）；
    - GZ (`ecb6cbd6…`) / TAR (`9efb9757…`) 两层 SHA 及严格三普通成员、AST 检查通过；
    - 备份原件与 manifest / baseline 均落盘于 `/opt/xnlh/backup/T-CLOSE-20261014-python/` 并复核旧 SHA 一致；
    - 三源文件同目录暂存后 `mv -T` 原子替换，新 SHA 校验与固定源码逐字节一致；
    - 仅重启 `xnlh-dashboard`：新 MainPID `2358253`，ActiveState `active`，启动时间 `Wed 2026-10-14 07:26:15 UTC`；
    - `xnlh-real` (PID `2349429`) 与 `xnlh-market-collector` (PID `1755712`) PID、启动时间与 NRestarts 保持不变；运行 Rust /proc/PID/exe 文件与磁盘二进制 SHA256 保持 `f69dc785…`；
    - 心跳日志（07:23:04–07:26:49 UTC）正常新鲜落盘（$785.76 / 0 仓），无 panic/ERROR/SL-Guard Warning；
    - 面板 5002 端口未认证请求返回 `401 UNAUTHORIZED`（fail-closed）；
    - 远端任务暂存目录 `/tmp/xnlh-closeout-20261014` 已清理。
  - **批准人与时刻**: agy 记录用户会话明确指令“执行”（其登记时刻 2026-10-14 07:23 UTC，不当作消息独立 UTC 时间戳）；用户在 codex 本会话确认已让 agy 执行；实际部署与验证完成于 2026-10-14 07:27:04 UTC。本分支未合入 main，主干合入须单独审批；回滚脚本仅在本地，须单独批准后经 SSH stdin 执行。

- **codex 独立验收（2026-10-14 08:34:34 UTC）**: 对象 agy `739c5c11b0274a3715366b246f54305c56948c6d`；三新源码、三旧备份、manifest 与基线 JSON 均匹配，三服务逐项 active，real/collector PID/启动时间/NRestarts 与前后收据一致，dashboard 新启动一致，Rust 运行/磁盘 SHA 未变。日志 07:23:04–08:34:11 UTC 的 134 个心跳最大间隔 34s，>90s 为 0；08:00 五标的 360 bars 同步，Gate 日志更新 day10-14 仍 CLOSED/ON，B0.2143/drop-12.9pp。未认证 HTTP401、无任务暂存残留。未读生产数据库或凭据、未执行生产写入；资金仍沿用历史副本。补发布验收通过，文档待批准合入；不声称已验首笔开仓、429实效或既有Python模块热重载。详见[独立验收记录](../../archive/docs/T_DEP_20261014_PY_PREFLIGHT_AGY.md)。

## 2026-10-14（工作尾项收尾）

### [DEC-20261014-02] 核查尾项并限定后续动作（T-CLOSE-20261014）

- **背景 / 授权**：用户明确“这些工作收尾”；codex于2026-10-14 04:50:46 UTC登记。本地分支基于origin/main@28f405b；上次生产验收文档已按用户“合入吧”合入该SHA，旧待合状态分支无需再次合入。
- **决策**：补存完整历史审核及当前状态索引；三项已完成worktree在检查干净、无活动引用且收据保存后注销，保留追溯分支。T-OBS-26结束现有证据核查、不追加优化；T-BT-02明确历史证据阻塞；T-OPS-32形成具体计划，未经确认不拔链/改路径。
- **影响**：只有文档候选，无业务代码、策略或风控阈值变化。原13项准则保留版本/时间窗及缺口，不将历史资料缺失、自然Gate/成交事件或独立重建证据标成已完成。
- **验证**：三份已有主干Python源码AST及git show逐字节一致；四模块私有数据定向20 passed；模拟429等待5/10秒，三次耗尽报错；两个新SQLite入口实际busy_timeout为5000ms，旧bridge默认也5000ms。纯文档检查链接/围栏/diff，不重跑全量门禁。详细证据：[收尾报告](../../archive/docs/SYSTEM_CLOSEOUT_20261014.md)。
- **部署候选（未批准、未执行）**：固定源码28f405b的feed_watch.py、trading/db.py、trading/pool_bridge.py；gzip/tar及三文件SHA、原件备份、仅dashboard重启、回滚和验证清单已准备。01:18:07 UTC只读现场仍为旧SHA，三服务active，01:00实际同步当前五标的K线，Gate仍ON。此次未读生产库、不新增backup或脚本、不替换文件/重启服务。
- **批准人与时刻**：本地收尾为用户“这些工作收尾”，消息未提供独立UTC发送元数据；以上为登记时间，不冒称原消息时刻。main合入、三文件生产补发布、路径计划确认仍分别未批准；旧发布授权不扩展使用。回滚也未批准，不自动执行。

## 2026-10-14 (生产发布 1cb52f6 部署与验收登记 T-DEP-20261014)

### [DEC-20261014-01] 生产发布 1cb52f6 部署与验收登记 (执行人 omp)

- **背景 / 决策 / 影响 / 验证 / 部署**
  - **背景**: 用户先批准 codex 报备的发布范围，随后明确 "等等，你让 omp 执行吧"，将执行人改为 omp；codex 负责验收。业务来源固定为完整 commit `1cb52f6a319e0e4a891bc1480c90c926c17ef085`（该 commit 即当前 `origin/main`，本地主树 HEAD 与其一致，13 个目标文件与 `origin/main` 零差异）。授权范围：gzip + `scp -O -C` 暂存传输与压缩/解压两级 SHA 核验；保留原二进制/源码备份；替换两份 Rust 二进制与 11 个现役 Python/静态文件；停止并重启 `xnlh-real`、重启 `xnlh-dashboard`；部署后再取 SQLite backup 副本、下载只读核查并清理本次临时目录。不含 main 合入、回滚、调度/参数/凭据变更、试单、untrip 或手动 Gate 复位。
  - **执行人 / 分支 / 登记**: `omp`；分支 `omp/T-DEP-20261014-production-deploy`（基点 `origin/main=1cb52f6`，worktree `scratch/omp-T-DEP-20261014-deploy`）；登记时刻 2026-10-13 17:19 UTC（执行前）。
  - **部署前现场基线刷新 (17:19:23 UTC，未沿用 16:49 旧副本)**: `xnlh-real` active / MainPID **2244459** / NRestarts **0** / 启动 2026-10-09 05:44:08 UTC；磁盘与 `/proc/2244459/exe` 的 `xnlh-real` SHA 均 `bfdbcd48…`，`xnlh-ops` `bced62a2…`，unit `ec96015e…`（与本地一致，故不替换 unit、不 daemon-reload）；无 `run_daily` 进程；最近心跳 17:19:12（31s 前）Equity $785.76 / Positions 0；Gate 仍 ON（day 2026-10-13 / b_now 0.2143 / drop -25.7pp）。
  - **暂存核验（替换与停服前全部完成）**: 压缩层 `722e2488…`、解压层 `de0fa07f…` 与 manifest 一致；包内 13 个文件 SHA 逐项匹配 manifest（`bin/xnlh-real` `f69dc785…`、`bin/xnlh-ops` `4b13d19b…` 及 11 个 Python/静态文件），包内实际10个Python文件，omp原报告AST条数写9；codex本轮对相同SHA载荷独立AST核查10/10通过；生产侧 13 个目标文件 prior SHA **13/13 MATCH 零漂移**；再核运行 SHA、心跳 13s 前零持仓、无 `run_daily`。
  - **备份与替换**: 原两二进制与 11 文件备份至 `/opt/xnlh/backup/deploy-1cb52f6/`（含 `release-manifest.json`，共 14 个文件，逐项复核 SHA 与 prior 一致）；停服前 `install -m` 到同目录 `.stage-1cb52f6` 临时文件并逐个复核，再 `systemctl stop xnlh-real`（确认 MainPID=0）、`mv -T` 原子替换、逐文件复核新 SHA，最后重启两服务。跨文件发布不宣称原子事务；替换后无 `.stage-` 残留。
  - **部署后状态 (17:23:50 UTC部署后核验)**: `xnlh-real` active / MainPID **2349429** / NRestarts **0** / ActiveEnter 17:23:46 UTC；`xnlh-dashboard` active / MainPID **2349434**。运行 `/proc/2349429/exe` 与磁盘 `/opt/xnlh/bin/xnlh-real` SHA 均为 `f69dc7859eebb9d7b12ff4b3257c6ddea2b561d6f221fd962679b8ee4c0d65ad`；`/opt/xnlh/bin/xnlh-ops` `4b13d19b1592a1b9e57a7350b338512be5695e5ae5083f38d393360e161d3c01`。启动参数签名 `bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`；Baseline `body=0.55, wick=0.38, hold=3h | sl=3.0%, be=1.5%(buf=0.200%), trail=1.5%, tp=8.0% | fee=0.000086 | mdd=10%, dl=5%, consec=6, cool=12h`，与生产基线一致。`[Mode] REAL LIVE PRODUCTION MODE`，独占锁 `/opt/xnlh/data/real_engine.lock` 已获取。引擎加载 5 个池符号 `["CRWV","GME","HIMS","SAMSUNG","SOXL"]`，WS Feed 已连接，CRWV/GME 设 2x isolated。
  - **风控与资金前后对比（本地只读副本）**: `peak_equity` 805.651642、`capital`/`equity` 785.76031、`consecutive_losses` 0、`kill_switch_stopped` 0（reason 空）、`day_start_equity` 785.76031、`exposure_pct` 0 —— 与部署前副本逐字段一致；最新 equity 17:24:28 UTC / 0 仓 / 快照 `__FLAT__`；最新成交仍为 2026-09-28，**无新成交**。`pool_symbols` 5 标的 weight 均 0.2、updated_at 12:17:40 UTC（换池结果未被改动）。
  - **Gate 未被改动**: `breadth_gate_state` = `{"asof":"2026-10-13 11:00:00","day":"2026-10-13","n_elig":70,"b_now":0.2143,"b_ref_7d":0.4714,"drop_pp":-25.7,"new_trigger":false,"state":"ON","cycle":{"trigger":"2026-09-29","below_30":"2026-10-08","rise":null,"resume":null,"min_b":0.2143},"needs_human":true,"reason":null}`，与部署前一致；重启后 17:23:58 引擎日志仍为 `Breadth gate CLOSED: breadth gate ON ... Skip opening entries.`。**未 untrip、未手动开门、未试单**。
  - **部署后数据库副本与清理**: 在同一临时目录对 `trading_log.db` / `alpha_os.db` / `hyperliquid_1h.db` / `universe.db` 做 SQLite 在线 backup（源库 `mode=ro`，未执行业务 SQL），四库 `integrity_check` 均 `ok`；SHA 逐库记录并打包下载至本地只读核查（`scratch/deploy-1cb52f6/post-verify/`），下载层 SHA `8d52041879f13b09c294cbd3a1efda8c9a3a3019b83099656df38551aa51fdd4` 与远端一致。远端 `/tmp/xnlh-deploy-1cb52f6` 已清理；`/opt/xnlh/backup/deploy-1cb52f6` 回滚资产保留。
  - **面板验证**: 未认证 `/` 与 `/api/*` 返回 **401**（fail-closed）；认证后 `/api/overview`、`/api/position_monitor`、`/api/risk_status`、`/api/equity`、`/api/trades`、`/api/system_status`、`/api/pool` 全部 **200**，`equity 785.76031` / `position_count 0` / `consecutive_losses 0`；`/experiments` 与 `/api/experiments*` 全部 **404**（实验页面已随 T-AUD-08 撤除）。新 `app.py` SHA `2e4e7d62…` 与发布清单一致，只读护栏 `mode=ro` + `PRAGMA query_only = ON` 在位。
  - **广度恢复后自动开仓（核查结论，非本轮事件）**: 07:15 UTC cron 实为 `xnlh-ops breadth --refresh --write`；恢复需"跌破 30% 后回升 ≥10pp 且连续 2 个有效日确认"或"B ≥45% 且 7 日跌幅修复至 10pp 内、连续 3 日确认"，确认日次日为 resume。`needs_human` 是超过 7 日未恢复的告警字段，非永久锁。引擎在下一有效入场周期重新读取 Gate，仍受可信持仓、熔断、时段、每日去重、仓位名额与真实突破信号约束；OFF 不等于强制下单。当前市场仍 ON，**未发生恢复后成交，不得把代码核查写成真实开仓已验收**；未来自然恢复时需核对 OFF 落库/告警、下个入场周期与首笔成交/SL 日志。
  - **回滚预案（未执行，须另获授权）**: 逐文件恢复 `/opt/xnlh/backup/deploy-1cb52f6` 原件（两二进制 + 11 文件），再重启两服务；不恢复/覆盖生产数据库。精确命令见 `scratch/deploy-1cb52f6/rollback.sh`（旧 binary 预期 SHA `bfdbcd48…` / `bced62a2…`）。正常发布失败不自动回滚。
  - **未做**: 未合入 main；未回滚；未改 cron、unit、凭据、策略与风控阈值；未触发换池、拉新、订单、untrip 或 Gate 复位；未重新跑耗时全量门禁（业务不变，已有联合 13/13、26 项门禁/广度定向与隔离真实 binary smoke）；未人工对生产数据库执行业务 SQL 写操作（Rust 引擎正常落盘继续）。
  - **批准人 / 时刻**: 用户 2026-10-13（"执行" + "等等，你让 omp 执行吧"）；本登记由 omp 于 2026-10-13 17:19–17:26 UTC 实际执行后补记，交 codex 验收。

- **codex独立验收（2026-10-13 18:13:03 UTC登记）**：读取线上源文件/服务/日志/备份，未直查生产数据库、未新增备份或写入；13载荷与运行SHA匹配批准候选，13原件备份匹配旧SHA。四库本地副本及压缩包SHA/integrity_check通过，资金、核心风控键、Gate、池与交易数量核对一致。运行日志核查至2026-10-13 17:55:46 UTC，部署后心跳最大间隔34.0s。验收结论为部署本体通过，文档候选待用户批准合入；自然OFF后的真实开仓仍未发生。本分支包含omp原登记并保留43b9f10完整来源引用，修正旧在役锚点、10个Python文件和看板相对链接；不修改业务代码。
- **回滚入口校准**：线上/opt/xnlh/backup/deploy-1cb52f6/rollback.sh不存在；此前交付中的该命令不可用。本地scratch/deploy-1cb52f6/rollback.sh语法核查通过，所引用13个线上原件逐一验证；另有manifest，共14个备份文件。须单独批准后从WSL以ssh xnlh-aliyun 'bash -s'读取本地rollback.sh标准输入执行，不在本轮补传或执行。详见[验收记录](../../archive/docs/PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md)。

## 2026-10-12 (轮换前数据拉新限速补部署)

### [DEC-20261012-02] 补部署主干已有的 data_refresh 限速，保留轮换前证据 (T-OPS-46)
- **执行者 / 批准人 / 授权登记**: codex / 用户；本会话逐项报备单文件补部署和今晚、换池前、换池后三次副本核查后，用户回复“继续”，再明确要求“继续任务吧”。2026-10-12 14:39:11 UTC 执行前登记与现状核对；消息未提供独立 UTC 元数据，不将登记时刻冒称原消息发送时刻。授权限于报备的补部署及专用临时文件 / 副本，不含 main 合入、服务重启、回滚或手动换池。
- **背景**: 线上 `data_refresh.py` 字节对应 Git `f9be8bf` 的 CRLF 版本，缺主干已合入的 `04b34ce` 请求节拍调整；`run_daily.step15_refresh_data()` 实际调用相关路径。其他已核查文件的换行差异不是逻辑漂移；`pool_bridge.py` 的 timeout 差异留在原范围外。本轮先确认无运行中的 `run_daily`，避免替换正在执行的选股任务。
- **决策 / 影响**: 仅替换 `/opt/xnlh/quant/universe/data_refresh.py`：HL 拉新 worker `6→3`，alpha_os 拉新每次请求前等待 `0.25s`。采用当前已合入源码，不新增策略或风控改动；不执行拉新、换池、下单或门禁重置，不改 cron，不重启 Rust 引擎。实际请求限速效果留待 10-13 既有 cron 首次运行观察，本次不保证不会出现 429。
- **来源 / 干净证明**: `e32b3af6e7a51ebcb36d0d4d4ac98d54aa2f77e9`；部署脚本检查本地主树 HEAD 等于该 SHA，且 `git diff HEAD -- quant/universe/data_refresh.py` 为空。源码 SHA256 `d78828bcc5e438fd1c7b27574459a09a6488fb99ad2ecc8f2c73e24f76c7fade`；gzip SHA256 `574da2409d3c747bccf2f2e700e2bcd61b5ef43356b3fdc12816af0f923fb070`。
- **前基线 (副本截止 2026-10-12 14:45:27–14:45:31 UTC)**: 原源码 SHA256 `00f37b05e9db2727d92abb9cdcbca928b97a49345c827aea9d44911d9e87c0c8`；运行与磁盘二进制 SHA 均为 `bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90`；PID 2244459 / active / NRestarts=0。账本 `peak_equity=805.651642`、`capital=785.76031`、`consecutive_losses=0`、`kill_switch_stopped=0`；最新 equity 为 `2026-10-12 14:45:19` / 785.76031 / 0 仓；门禁状态 ON，asof `2026-10-12 06:00:00`，`needs_human=true`，不作为换池失败或强行开门依据。
- **部署 / 验证**: 2026-10-12 14:46:56 UTC，经已有 10808 SOCKS 通道完成 gzip + `scp -O -C`、压缩 / 解压双 SHA 检查，原文件备份至 `/tmp/xnlh-rotation-20261013-file-update/data_refresh.before.py`。对暂存源码做 AST 检查；`sudo -n install -m 644` 到目标同目录 `.data_refresh.T-OPS-46.tmp`，再 `sudo -n mv -T` 原子替换；安装后 AST 与源码 SHA 再次通过。PID、服务启动时间、NRestarts 与二进制保持原值；14:46:57、14:47:27、14:48:01、14:48:32 心跳仍为 $785.76 / 0 仓。仅证明该观察窗口，未重新统计全天异常。
- **回滚候选 (未执行，须另获授权)**: `sudo install -m 644 /tmp/xnlh-rotation-20261013-file-update/data_refresh.before.py /opt/xnlh/quant/universe/data_refresh.py`；恢复后应核对旧 SHA `00f37b05…`。原文件备份保留到换池验收，不自动回滚。
- **收工复核 / 临时文件**: 15:05:15 UTC 源码与旧备份 SHA 再次匹配，服务仍为 PID 2244459 / active / NRestarts=0；15:00:02 保存 5 条信号，NBIS 受 ON 门禁拦截，heartbeat 至 15:05:10 仍为 $785.76 / 0 仓。服务器 baseline 临时副本目录及源码 gzip / 解压中间件已清理，仅保留原文件备份；本地保留四库副本与 manifest / inspection / 收据，清理当次脚本和传输包。
- **副本过程 / 可追溯性**: 四个公开逻辑路径解析为不同实体。只读源连接调用 SQLite online backup API，将 WAL 中已提交内容包含在副本内；所有业务 SQL 仅查询下载到本地的 `mode=ro&immutable=1` 副本。四库依次采集，跨库非原子快照。副本及各自 UTC / SHA 记录在本地 `scratch/rotation-20261013/baseline/manifest.json`，核查结果在同目录 `inspection.json`；不覆盖本地在役 `data/` 镜像。传输 gzip SHA `8c33819f62b294d98879fb4669bd0f8330a86c87986195dd4a63615a276411e1`，解压 tar SHA `b4fc68d67e809ae7d0ede83d132bb5073cdbf460b9de8f523fa24cd82699deb1`，下载及四份副本 SHA 均匹配。
- **四库副本 SHA256**: trading `66b82e725f01de72e981ff265cf332ffda851b883b113a081387ac6c8abecec0`；alpha `6ff4a9bbe5f3c82aabc5af8c80be038bbbc2afe81378ca73e9a46630481ffc98`；选股行情 `419d554355a30cd387bf6b9b35a8abe9282f19b544d16179c53dc3352e9da505`；universe `e441d3b371748dc778dfc3c0ee34feff5b7eeafa2902856ff3a30083292a2bbf`。
- **副本结论**: `universe.kv(k,v)` 中 `last_rotation_date=2026-09-29`，按 14 天口径 10-13 到期。PRODUCTION 与账本池按 `symbols.base_asset` 对齐均为 ARM / KIOXIA / NBIS / SKHYNIX / SNDK，每项 weight=0.2。选股库五标的最新 ts 均为 10-06 12:00，最新评分日为 10-06，需等待明日 cron 拉新及评分；alpha 五标的最新 ts 均为 10-12 13:00，不能用它替代选股库新鲜度。账本仍为历史 20 笔，最近退出 09-28；当前 10-08 引擎部署后的成交样本为 0，L4 不预记通过。
- **E1 时间窗证据 / 复核 SQL**: 账本副本 `SELECT ts FROM equity WHERE ts>='2026-10-11 14:45:27' ORDER BY ts` 得到 2693 行，实际首末为 10-11 14:45:51 至 10-12 14:45:19；逐相邻 UTC 秒差最大 35s，>90s 为 0 次。可在同一副本执行 `WITH g AS (SELECT ts,unixepoch(ts)-unixepoch(lag(ts) OVER (ORDER BY ts)) AS gap FROM equity WHERE ts>='2026-10-11 14:45:27') SELECT COUNT(*),MAX(gap),SUM(gap>90) FROM g` 复核。不将此窗口外或镜像历史的缺口记为本次生产异常。
- **后续边界**: T-OPS-46 状态是“今晚基线与补部署完成，等待到期换池验收”；三次副本授权中的明日前置及换池后尚未执行，未建立后台自动任务。文档记录在独立分支，未合 main；没有新增业务代码，按文档级检查，不重复跑全量门禁。明日仍须核对目标 / PRODUCTION / 账本池 / 实际整点加载与连续性，不能仅以 Done 或 8/8 判断成功。

## 2026-10-12 (用户批准后的主干快进推送)

### [DEC-20261012-01] 恢复逐次批准后的 Git 快进合入流程（已合入）
- **记录时间 / 执行者**: 2026-10-12 05:08 UTC / codex。
- **用户意向与审批状态**: 用户先选择“那就原先的呗”，要求继续使用原有 Git 合入方式；登记时为规则候选。按 `AGENTS.md` §3 Ask First 5 与 `DEC-20261003-02` 单独展示具体规则 diff 后，用户明确回复“合”；规则提交 `1ce35682a59cf56fbb8a9cad6178f4820d786225` 已包含在主干。
- **背景**: 原 §3 Never 1 全面禁止直接推送 `main`，与用户要求验收后回复“合”即可完成合入的工作方式冲突；当时未配置 GitHub CLI/API 合并认证，现有 SSH Git 通道可执行快进推送。
- **决策**: 仅修改 §3 Never 1，允许已验收、已按 §3 Ask First 1 报备且得到用户明确批准的分支或提交，显式快进推送到 `refs/heads/main`。仍禁止未经批准推送、强推、覆盖主干历史，以及在本地 `main` 上开发或提交；本地 `main` 继续只同步 `origin/main`。
- **影响**: 具体分支的合入仍需逐次批准。生产操作、部署与回滚、核心风控、规则文件审批、验证分级均不改变；不增加自动合入或自动部署权限。
- **验证**: 纯文档内容与 Markdown 排版核对、`git diff --check`；不运行全量代码门禁。T-BT-06 的既有代码验收与全量门禁记录保持独立，不将本规则候选当作代码验证。
- **合入 / 部署**: T-DOC-37 于 2026-10-12 11:19 UTC 执行本地 Git 核对：`main=origin/main=8691641`，已包含规则提交 `1ce3568` 与 T-BT-06 验收提交 `b212926`。这是后续核查时点，不是合入操作时点；本轮未连接生产、未部署。

## 2026-10-11 (回测因果性、门禁调度与实验可复现性)

### [DEC-20261011-01] 接手回测候选并补齐离线执行与验收
- **记录时间 / 执行者**: 2026-10-11 12:35 UTC / codex。
- **授权**: 用户明确要求“剩下的你做了吧，把整套回测系统补全完整”；授权本地分支开发，不含 main 合入、生产写入、研究或面板。
- **背景**: 接手 agy `2aae483` 已验收的因果截断、固定资金分仓、冷启动和原生双端修复；尚缺期内门禁/持仓隔离、失败实验区分、实际来源签名及 Go 清单验收。
- **决策**: 保留默认轮换日起点回测；提供显式可选的期内刷新间隔/UTC 偏移，开仓权限按执行 bar 生效，不改策略方向信号、不阻止持仓出场。历史重建采样上一完整 UTC 日、成员来自历史行情，不能冒称生产 07:15 刷新与历史成员快照已精确复现。参照不足不自行构成急坠；输入损坏直接报错。
- **影响**: Python/Rust 常规和双分辨率回测支持开仓权限；流水线保存逐次决策与窗口覆盖；原生入口验证池并核对运行前后文件/WAL 内容、记录配置/数据/代码签名；实验台账保留 UTC 成交时间、初始止损与资金费，跨口径比较有标注；标的美元贡献按当期真实资金分配；CLI 提供日期范围、源库与调度参数。
- **Go 清单**: 本地两端均 58 项；测试逐项核对路径及目标目录，保留归档/敏感文件及真实存在性检查，不改部署行为、不执行部署。
- **历史证据修正**: 本地 09-29 三条 BLOCKED 已记载 B=0.4714 / 指标日 09-28；不能以重算得到的 10-07 相同比例否认该记录。no-trigger 不代表旧周期恢复，omp 所称 7 日可开仓缺恢复证据。缺当时成员/刷新快照及 P11 尾部行情，本轮不重锁历史收益基线。
- **验证**: 定向回归包含三种后端的关门后超时出场、期内恢复、冷启动、旧周期延续、来源突变、现金分仓、UTC 落库、完整 Python/Rust 曲线与 CLI 输入/报告。全量发布门禁结果登记于 TASK_BOARD 的 T-BT-04。Rust 契约实盘域 ERROR=0；旧技能中的契约路径已归档，采用 `archive/docs/RUST_ENGINE_CONTRACT.md`；旧组合对账脚本不存在，采用实际原生/流水线双端回归，不虚报执行旧命令。
- **合入 / 部署**: 登记时均未执行，规则文件及生产引擎代码没有修改。后续 T-BT-04 已合入 `main@581ad420b14df7fb3fc383d22552404c29981013`；T-DOC-37 于 2026-10-12 11:19 UTC 核对该提交已包含在 `origin/main=8691641`。本轮未连接生产、未部署，不据此推断云端是否已更新。

## 2026-10-09 (闭环对账修复 reduce-only 残仓与链上 SL 掉单假武装漏洞部署 T-OPS-43)

### [DEC-20261009-01] 真实对账闭环修复 reduce-only 残仓误清与交易所 SL 掉单假武装漏洞 (T-OPS-43)
- **决策时间**: 2026-10-08 23:42 UTC
- **批准人**: 用户明确指令授权（会话指令："合"、"执行"）
- **背景**:
  1. 裁判质询与白盒审查揭示三个真实执行漏洞：
     - Check 1: 发平仓单报 reduce-only 被拒时，直接清空本地持仓缓存。若此前存在部分成交（如持 10 张只成交 5 张），剩余 5 张残仓发 10 张 reduce-only 被拒，系统误以为已空仓，残仓暴露裸奔。
     - Check 2: 报错文本依赖硬编码文案匹配，未穷举 Hyperliquid 真实文案变体（空格、下划线、大小写），缺乏针对性单测覆盖。
     - Check 3: 出场让权判定仅看本地影子键是否存在，若交易所侧因保证金/系统原因撤掉止损单，影子键仍在，本地市价止损继续让权，导致止损真实裸奔（假武装）。
- **决策**:
  1. Check 1 闭环：遇 `reduce-only` 拒单，绝不直接注销本地缓存，立即调用 `broker.get_positions()` 查链上真实持仓；若仍有残仓更新缓存下一拍重试，仅当链上确为 0 且无成交时才注销本地仓位。
  2. Check 2 闭环：补齐 Hyperliquid 5 种真实报错文本变体（`Order would increase position size while reduce only`, `reduce-only`, `Reduce_Only`, `Order is reduce only`, `REDUCE ONLY`），并增加定向单测矩阵覆盖。
  3. Check 3 闭环：`RealTradingEngine` 引入 `live_exchange_sls` 存活表，在对账心跳中通过 `broker.get_open_orders()` 实时核验挂单存活。只有本地影子键且链上单真实存活才让渡裁决权；链上单失效/被撤时影子键立即被注销，由本地软止损接管。
  4. 测试兼容：`quant/tests/test_pyo3_acceleration.py` 放宽 WSL2 9p 跨盘读取 110MB SQLite 历史库的耗时断言上限至 15000ms。
- **影响**: `quant-rs/bins/xnlh-real/src/engine.rs`, `quant/tests/test_pyo3_acceleration.py`, `quant/docs/TASK_BOARD.md`, `quant/docs/DECISIONS.md`。
- **验证**:
  1. 本地定向单测：`cargo test -p xnlh-real` 92/92 PASS；Clippy `-D warnings` 零警告。
  2. 全量门禁：`python3 quant/scripts/code_check.py` 13/13 PASS。
- **部署核对**:
  1. 来源 Commit: `bbedbc3` (包含核心代码提交 `70bad5c`)。
  2. 本地 Release 二进制与云端解压后二进制两级 sha256 100% 吻合：`bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90` (gzip: `86142e81d96e5ab051e677c60fe42dc1f06579f429c5b7a9a615948435e84be0`)。
  3. 前基线：`662b0b8a...`，Equity $785.76，空仓，Gate CLOSED，未熔断，30s 节拍。
  4. 部署时间与动作：2026-10-08 23:42:02 UTC 完成原二进制备份 (`xnlh-real.bak-662b0b8a`) 并原子替换重启 `xnlh-real` 服务。
  5. 后基线核验：PID 2237520 (active)，初始 Equity $785.76，空仓，30s 节拍稳定（23:42:12, 23:42:45, 23:43:17），FeedSync 正常，无 panic / ERROR。
  6. 回滚命令：`ssh xnlh-aliyun "sudo systemctl stop xnlh-real && sudo mv /opt/xnlh/bin/xnlh-real.bak-662b0b8a /opt/xnlh/bin/xnlh-real && sudo chmod +x /opt/xnlh/bin/xnlh-real && sudo systemctl start xnlh-real"`

## 2026-10-08 (实盘执行层过度防御瘦身与单一裁决官落地部署)

### [DEC-20261008-01] 执行链路过度防御清理、出场单一裁决官与生产二进制替换 (T-OPS-42)
- **决策时间**: 2026-10-08 15:13 UTC
- **批准人**: 用户明确指令授权（会话指令："合"、"替换"、"执行"）
- **背景**:
  1. 系统历史上因多次事故累加防御创口贴：平仓报 reduce-only 后加 5s 局部冷却退避（`exit_cooldowns`）；入场向 SQLite 写入 `pending_fill` 并死等 120s 锁；主循环每秒无差别向 Hyperliquid 发送 REST `get_positions` 和 `get_all_mids` 扫描。
  2. 上述创口贴导致：平仓单与链上止损竞态产生假报警并局部拒平仓；入场写库死等且进程重启遗留锁死；每秒 HTTP 请求跑满 IP 频控、拖垮 WebSocket 毫秒实时价格流；交易所挂有 3% 硬止损时本地仍并发抢发市价单造成重复下单与拒单。
- **决策**:
  1. 彻底移除 `exit_cooldowns`：遇 `reduce-only`（覆盖短横线/下划线/空格文本）直接确认交易所硬止损已平仓，立即移除本地持仓缓存并标记 `closed_this_cycle`，下一拍不再重复发单。
  2. 移除 `pending_fill` 120s 库锁：替换为纯内存原子集合 `in_flight_entries: HashSet<String>`，仅在 IOC 市价单往返的数十毫秒内锁定防重，回执返回立即释放，重启零残留。
  3. 解耦主循环 REST 对账与 WS 行情流：将每秒无差别 REST 扫描降频为节拍驱动（无仓 30s / 有仓 5s），彻底释放 WebSocket 0ms 行情流并消灭 95% 无谓 HTTP 往返；保留 WS 静默 5 分钟告警。
  4. 确立出场单一裁决官：交易所挂有硬止损单时不抢发本地市价单；挂 SL 退避压缩至 50ms/100ms；统一跨语言 SQLite `busy_timeout` 为 5000ms；移除 HL Client 底层 429 的同步休眠 250ms（冻结 5s 快速短路）。
- **影响**: `quant-rs/bins/xnlh-real/src/engine.rs`, `quant-rs/bins/xnlh-real/src/main.rs`, `quant-rs/bins/xnlh-real/src/db.rs`, `quant-rs/crates/hl-client/src/client.rs`, `quant/trading/db.py`, `quant/trading/pool_bridge.py`, `quant/docs/TASK_BOARD.md`。
- **验证**:
  1. 本地定向单测：`cargo test -p xnlh-real` 88/88 PASS；Clippy `-D warnings` 零警告。
  2. 全量门禁：`python quant/scripts/code_check.py` 13/13 PASS。
- **部署核对**:
  1. 来源 Commit: `d20cc18` (基于 main 干净提交)。
  2. 本地 Release 二进制与云端解压后二进制两级 sha256 100% 吻合：`662b0b8ae8ed702058b2d08f2fdec8013ff7d9f34134049d061dbb5195d451b4`。
  3. 前基线：`221821ee...`，Equity $785.76，空仓，Gate CLOSED，未熔断。
  4. 部署时间与动作：2026-10-08 15:13:48 UTC 完成原二进制备份 (`xnlh-real.bak_221821ee`) 并重启 `xnlh-real` 服务。
  5. 后基线核验：PID 2229867 (active)，初始 Equity $785.76，空仓，30s 节拍正常，`xnlh-ops doctor` 0 报警通过。

## 2026-09-29 (选股流动性门禁失明 incident 与双侧修复)

### [DEC-20260929-01] 24H 成交额门禁双侧失效的发现与修复 (T-FIX-12)
- **决策时间**: 2026-09-29
- **背景**:
  1. **Python 侧 — 键名不匹配静默失效**: 门禁映射表由 alpha_os.db 的 ohlcv_1h 构建
     (键为裸名 NCLD), 查找用 universe.db symbols 表的名字 (HL 全名 XYZ-NCLD) —
     symbol in vol_percentile_map 恒 False, 不进 if、无 else 无告警, 对全部 XYZ-
     前缀的 HIP-2 标静默放行 (asset_score_v2.py 历史缺陷, 09-29 生产换池暴露)。
  2. **Python 侧 — 别名盲区 (第二层)**: HL 短代码与库全名是两套名字
     (XYZ-SKHX ↔ SKHYNIX, XYZ-SMSN ↔ SAMSUNG), 前缀/USDT 变体覆盖不到; 实测
     119 个宇宙符号中 17 个在成交额表无条目 (含旧池成员 SMSN/SKHX), 门禁被跳过。
     symbols.base_asset 存的正是库侧名 — 用它补注册。
  3. **Rust 侧 — 门禁整体关闭**: bins/xnlh-ops/src/main.rs run_rotate 向
     run_rotation 传 vol_percentile_map=None, 全符号无门禁; 且注释停留在旧阈值
     20.0 (实为 50.0, DEC-20260919-03 时代口径)。
  4. **同源核验的覆盖盲区**: 09-25 的 Python vs Rust Top5 100% 一致之所以通过,
     是因为当天分歧未被触发 (门禁只做减法且 Rust 侧无门禁) — 两侧错误路径在
     当天的数据上恰好输出一致。同源对账通过不等于实现正确。
- **决策**:
  1. Python: _vol_key_variants 统一名字变体 (XYZ- 全名/裸名/USDT 互达),
     map 构建与查找双端归一;_extend_vol_map_with_aliases 用
     symbols.base_asset 补注册别名; 各补回归单测。
  2. Rust: universe-engine 新增 build_vol_percentile_map / vol_key_variants /
     lookup_vol_pct / extend_vol_map_with_aliases (与 Python 同口径), run_rotate
     构造并传入 map (fail-open 时打 WARN); 门禁查找改归一化; 更新过期注释。
  3. 测试隔离修复: test_rotation_freeze 补 monkeypatch
     universe.asset_score_v2._DB_PATH — 该模块顶部拷贝了 _DB_PATH 绑定,
     不补则测试内 compute_asset_scores 读真实 dev 库 (修复后暴露)。
- **影响**: quant/universe/asset_score_v2.py, quant/tests/test_volume_gate_keys.py,
  quant/tests/test_rotation_freeze.py, quant-rs/crates/universe-engine/src/
  asset_score_v2.rs, quant-rs/bins/xnlh-ops/src/main.rs。
- **验证**: Python 6/6 新单测 + 248 全量通过; Rust 21/21 (universe-engine),
  clippy -D warnings 0, fmt 0 diff, workspace 全绿; code_check 13/13;
  **双端实盘数据对账: 同步云端三库后 Python 与 Rust 目标池逐字一致** =
  [XYZ-NBIS, XYZ-KIOXIA, XYZ-SNDK, XYZ-ARM, XYZ-SKHX]; NCLD (vol_pct=13.1)/
  SOFTBANK (36.4) 双侧判 FAIL 淘汰; SKHX/SMSN 别名补注册后百分位 94.4/93.5
  纳入门禁。残余跳过项 15 个全部是 alpha_os 无 K 线的商品/指数/外汇,
  选股引擎同样无法评估。
- **生产核对**: 2026-09-29 17:20 UTC 云端三处池记录 (`universe.db` PRODUCTION / `trading_log.pool_symbols` / 引擎心跳) 均为 ARM/KIOXIA/NBIS/SKHYNIX/SNDK；旧池待办据此关闭。

## 2026-09-29 (日股时段误判修复 T-42 收口)

### [DEC-20260929-02] KIOXIA 入池暴露日股会话误判: 静态分类表补录 + 东证假日表 (T-42)
- **决策时间**: 2026-09-29
- **背景**:
  1. **误判链**: `classify_session` 的静态表只收录东证代码形式 (TYO7203 等), 而 HL
     xyz DEX 上的日股以公司名上架 — KIOXIA 五张表全不中, 落 Default=Us。
  2. **后果 (is_eod 反置)**: 引擎 is_eod 对 Us 判 '13-20 UTC 之外即日终态' — 翻成
     KIOXIA: 东京正盘 (00-06 UTC) 被判日终强平+禁开; 东京深夜 (13-20 UTC) 反成唯一
     放行窗口。开盘突破策略在错误会话上运行, 假信号与滑点直接放大。
  3. **休市兜底错**: market_calendar 的 Jp 分支暂借美股表 — 东证假日 (9/22 国民の休日
     等) 不拦截; 美国假日反误伤日股。该模块注释自留 '待有该市场标的时补表' — KIOXIA
     即触发条件。
  4. **信号层未受影响 (实测)**: 因子侧 signal_session_is_kr 走成交量指纹 (KIOXIA
     UTC 0-6 窗口占 60.8% → 判 KR 时辰), 与 JP 窗口重合, 双端信号口径不变 —
     坏的只是引擎层 (is_eod/holiday) 的静态分类。
- **决策**:
  1. `signal-builder` JP_STOCK_CODES 补录 KIOXIA / SOFTBANK (软银 9984.TO; 成交量
     指纹实测 80.2% 集中 UTC 0-6);
  2. `market_calendar` 新增 JP_HOLIDAYS_2026 (2026 东证法定假日 19 天; 星期规则
     已用 Python 核准 — 成人/海/敬老=当月第 N 周一, 5/3 周日→5/6 振替; 春分 3/20、
     秋分 9/23 为公布值), closed_reason 路由 Jp → 东证表; EU 仍借美股表 (无标的);
  3. 回归测试: classify_session(KIOXIA/XYZ-KIOXIA/SOFTBANK)==Jp;
     is_eod 东京时辰行为 (正盘非 EOD/收盘后 EOD, 对照 SNDK/SKHYNIX);
     closed_reason(Jp) 拦 9/22·5/6、放 11/26·9/24。
- **影响**: quant-rs/crates/signal-builder/src/lib.rs,
  quant-rs/bins/xnlh-real/src/{market_calendar.rs, engine.rs}。
- **验证**: cargo test (signal-builder/xnlh-real/universe-engine) 全绿;
  clippy -D warnings 0; fmt 0 diff; code_check 13/13。
- **部署记录**: Rust 分类修复于 2026-09-29 12:35~13:00 UTC 随 Rust 二进制部署上线 (SHA 前缀 `1e4d8c6d`)，服务 `active`；信号窗口仍依赖成交量指纹的问题由 DEC-20260929-04 / T-FIX-13 另行修复并分批部署。
- **备注**: Python 冻结蓝图 classify_session 无 JP 类型, KIOXIA 经成交量指纹判
  'KR' (同时窗) — 蓝图层行为与引擎信号层一致, 不动 (改静态表反而会使蓝图信号
  翻去美区, 造成孪生分叉)。蓝图假日表无 JP 覆盖, 属冻结层已知缺口, 不影响生产。

### [DEC-20260929-03] Rust 选股轮换接管前三缺口补齐 (告警/门禁镜像/日报) 与双轨对账结论 (T-OPS-06 / T-OPS-07)
- **决策时间**: 2026-09-29
- **背景**:
  1. `xnlh-ops rotate` 已具备决策层同源能力 (DEC-20260925-02/05), 但 dry-run 对账
     暴露出**收尾三件套缺失**: 轮换未收敛只 eprintln 无告警 (Python `step4_rotate`
     未收敛不盖章 + Telegram error 告警防静默冻结); 面包度门禁 universe.db kv 无人写
     (`step46_breadth_gate` 职责); 选股日报无对应物 (`step5_report` → report.py)。
  2. 同时"实质轮换路径"从未在有进有出的场景下对过账 (此前只验过已收敛的 0 调整路径)。
- **决策**:
  1. `universe-engine::registry` 新增 `rotation_alert_message` / `mirror_breadth_gate_state`
     (fail-closed: FAIL 或引擎侧无状态不覆盖 kv) / `breadth_gate_weekly_message` /
     `generate_daily_report` (Python report.py 同格式, 落 `daily_reports`) /
     `universe_report_push_message` (HTML 转义 + 按转义后长度收敛 <4000);
  2. `xnlh-ops rotate` 收尾统一走 `main.rs::finalize_rotation`: 未收敛告警 → 门禁 kv
     镜像 + 周报推送 → 选股日报打印落库; 任一步失败不阻断轮换主体;
  3. 新增 `xnlh-ops universe-report [--date] [--push]` 子命令 (日报独立入口);
  4. 单测 5 项覆盖告警文案/镜像 fail-closed/周报 ON-OFF/日报逐字段格式/推送截断转义。
- **双轨对账结论 (有进有出场景)**: 从 state_log 逆推 09-29 轮换前状态, 同一输入分别
  喂 Python `evaluate_transitions(allow_rotation=True)` 与 Rust `rotate --force`:
  **轮换层 100% 同源** — 跌出 (KORU/SMSN) / 进入 (KIOXIA L=86.1, SKHX L=77.2) /
  state_log 审计文本逐字一致 / 最终池集合一致 / 门禁映射 434 键 + 110 别名键一致。
- **新发现缺口 (登记 T-OPS-07, 未在本次范围)**: Python 的**逐标的七态状态机**
  (`evaluate_transitions`: UNSEEN→QUALIFIED 的 720 根 bar 门槛、QUALIFIED→SHADOW
  分数连续确认、PRODUCTION→DECAY 连续低分+多窗恶化、DECAY→QUARANTINE、
  QUARANTINE→QUALIFIED) 在 Rust 侧**完全未实现** — 对账中 Python 额外产出
  META/QCOM QUALIFIED→SHADOW 两条, Rust 无。**cron 切换前必须补齐**, 否则新标的
  永停 UNSEEN、劣化标的不进 DECAY/QUARANTINE, "出选慢"防线失效。
- **影响**: quant-rs/crates/universe-engine/src/{registry.rs, asset_score_v2.rs},
  quant-rs/bins/xnlh-ops/src/main.rs (新 UniverseReport 子命令 + finalize_rotation),
  quant-rs/crates/sltp-engine/src/lib.rs (仅测试代码 clippy 收敛)。
- **验证**: cargo test --workspace 142 passed / 0 failed; cargo clippy --workspace
  --all-targets -D warnings 0 error; cargo fmt 0 diff; pytest 248 passed (基线不变);
  code_check 13/13 PASS; 实库日报演练 51KB 渲染正常。完整证据见
  [ROTATE_TAKEOVER_PARITY_20260929.md](../../archive/docs/ROTATE_TAKEOVER_PARITY_20260929.md)。
- **未决**: 本轮改动**未提交未部署**; cron 切换 (T-OPS-06) 须待 T-OPS-07 状态机移植
  完成后重新对账, 并由用户逐次批准部署。

### [DEC-20260929-04] 日股信号窗改显式映射, 不再依赖成交量指纹 (T-FIX-13)
- **决策时间**: 2026-09-30
- **背景**:
  1. T-42 收口只补了 `classify_session` 的静态表 (KIOXIA/SOFTBANK → `SessionType::Jp`)
     与东证假日表, **信号层的时段选择仍走成交量指纹**: `signal_session_is_kr` 的判定链
     末尾是 `detect_session_by_volume` ≥60%, Jp 标的只能靠这条"恰好"落进 KR 同时窗。
  2. 实测本地 `alpha_os.db` (只读) 的安全垫比想象的薄: KIOXIA 30 天 KR 窗 (UTC 0-6)
     占比 **61.15%**, 但 7d **63.65%** / 14d **55.77%** / 21d **57.97%** —— 14d 与 21d
     回看**已低于 60% 门槛**。SOFTBANK 30d 80.17%。指纹返回 None 是真实场景, 非假想风险。
  3. 指纹一旦 None 的后果是**静默**的: 信号窗翻美股 (13..20 UTC, 入场小时 14-16),
     而 `is_eod` 与东证假日仍按 JP 规则执行 —— T-42 的"正盘强平/深夜放行"割裂以另一
     种形态复现。且 Python 选股侧同源翻转, 收益口径一起错, 双侧单测当时都没有覆盖这条路径。
- **决策**:
  1. Rust `signal_session_is_kr` 在静态种子位插入 `JP_STOCK_CODES` 显式分支,
     判据链改为: 美盘例外 (EWY/EWJ) > 加密 > **JP 显式映射** > KR 种子表 > 成交量指纹 >
     默认美股。TSE 与 KRX 交易窗同为 UTC 0..6, 故直接复用 KR 窗语义, 不新增窗常量。
  2. Python 冻结蓝图 `classify_session` 同源补 `JP_STOCK_CODES = {'KIOXIA','SOFTBANK'}`
     并在同一位阶返回 `'KR'`。蓝本无独立 JP 类型 (冻结层约束), 返回 'KR' 使
     收益口径两侧逐字一致, 不引入孪生分叉。
  3. 单测 3 项: Rust 以**空 bars** 调用 `signal_session_is_kr` (指纹必然 None) 证明
     显式映射完全不经指纹; Rust 构造 UTC 0..=6 的日股 bar 证明信号确实在该窗生成;
     Python 把指纹数据源 monkeypatch 成"美股压倒性"库, 证明显式表优先于指纹。
- **为何不扩大范围**: ① 不给 Python 蓝本加 JP 类型 —— 会改变 `is_eod`/`session_start`
  的 config 键语义与回测收益口径, 属收益影响型改动, 收益零变化是本次的硬边界;
  ② 不动成交量指纹本身 (它是非日股新标的的自动归类主力)。
- **影响**: `quant-rs/crates/signal-builder/src/lib.rs`,
  `quant/trading/signal_builder.py`, `quant/tests/test_session_detect.py`。
  **收益数字零变化** (JP 与 KR 同时窗, 入场小时/EOD 小时均不变), 仅把"恰好落在正确
  窗口"变成结构性保证。遗留: EU 会话仍借美股假日表 (宇宙内无欧股标的, 维持原状)。
- **验证**: cargo test --workspace **144 passed / 0 failed** (基线 142 + 2);
  cargo clippy --workspace --all-targets -D warnings 0 error (修 1 处 clippy::
  manual_contains); cargo fmt 0 diff; rust_contract_audit 实盘域 ERROR 0;
  pytest **249 passed / 3 skipped** (基线 248 + 1); code_check **13/13 PASS**
  (含 RUST_PARITY 0 discrepancies / OPS_PARITY 100% Match)。
- **部署记录**: commit `58b16d2`；2026-09-29 19:53:55 UTC 作为独立批次部署，部署时云端空仓、Breadth Gate ON；当批二进制 SHA256 `db013f03541847f2…`。随后 T-FIX-16 单独部署并包含本修复。云端池状态以 TASK_BOARD 的 2026-09-29 17:20 UTC 只读核验为准。

### [DEC-20260930-05] 瞬时权益归零不得触发 FRESH-START 时代重置: 取数证据门槛 + 3 周期确认窗口 (T-FIX-16)
- **决策时间**: 2026-09-30
- **背景**:
  1. 2026-09-29 云端实证: 生产端记录过一次瞬时 `Equity: $0` (紧邻 HTTP 429),
     随后执行 FRESH-START reset, `peak_equity` 由 `$805.65` → `0`。而
     `BreakerMonitor::load_or_init` 读 peak 时有 `.filter(|v| v > 0.0)`, 0 被跳过 →
     回退到当前权益 → **峰值风控基准被永久改写为 `$785.76`**。同一次抖动还清了
     `consecutive_losses` 与熔断闩锁 (`kill_switch_stopped` 1→0)。
  2. 根因是"零权益"的**证据不足**: `HlClient::get_equity` 有两条路径静默产出
     `account_value: 0.0` 并作为 `Ok` 返回 —— ① 主 DEX `account_value` 字段缺失/
     非数字, 被 `.parse().unwrap_or(0.0)` 转成 0.0; ② `user_token_balances` 查询失败
     被 `if let Ok(..)` 吞掉, `spot_applied` 保持 false。
  3. `check_and_update` 只看数值不看成因: `!is_finite() || <= 0.0` 即
     `apply_fresh_start`。单周期抖动即可永久改写基准, 而日志只有一行
     `[Breaker] FRESH-START reset`, 无法事后区分真实清零与取数异常。
- **关键澄清 (避免误判根因)**: HTTP 429 **本身不**导致重置。`post_with_retry`
  重试 (200/600/1500ms) 耗尽后返回 `Err`; 启动路径 `broker.get_equity().await?` 的
  熔断符会让进程直接退出, 根本走不到重置。真正的触因是 **HTTP 200 但 body 空/字段
  缺失**; 429 只是同期现象 —— 失败率升高时更易出现一次空 body。
- **决策**:
  1. `HlEquity` 新增 `equity_trusted: bool` —— 主 DEX `account_value` 成功解析为
     有限值，且现货查询返回可解释的数据形态；USDC 数值须合法有限，空列表/无 USDC
     条目与明确零余额属于合法零值，查询失败或非法余额字段不可信。
  2. `check_and_update` 加双闸门 (签名新增 `equity_trusted` 参数):
     - **闸门① (证据)**: 取数不可信 → 跳过归零判定与时代重置, `zero_equity_cycles`
       复位为 0, 打印告警并保持既有 peak/连亏/熔断状态;
     - **闸门② (共识)**: 可信零值须连续 `ZERO_EQUITY_CONFIRM_CYCLES = 3` 个周期才
       重置; 周期间恢复正值则窗口复位 (抖动不累积)。3 ≈ 90 秒 (权益落库节流 30s),
     恰好覆盖 429 三次退避 + 5s 权益缓存失效窗, 又不会让真实清仓后等太久。
  3. 账本保护: `equity_trusted == false` 时不写 `equity` 表、不覆写 `capital` 影子键
     —— 否则静默 0.0 会同时污染账本曲线与看板口径 (2026-09-29 事后无法从账本区分
     真实归零与取数抖动, 只能推断)。
  4. 启动路径 (`engine.rs` 初始权益): 不可信零值改为告警 + 保持既有状态, 不再直接
     `apply_fresh_start`。
- **影响**: `quant-rs/crates/hl-client/src/{models.rs, client.rs, broker.rs}`
  (NullBroker 的合成常量标 `false`), `quant-rs/bins/xnlh-real/src/{breaker.rs, engine.rs}`。
  行为变化仅在「取数异常」分支; 真实清仓场景多等约 90 秒才完成时代重置。
- **验证**: cargo test --workspace **147 passed / 0 failed** (142 + T-FIX-13 的 2 + 本例 3);
  cargo clippy --workspace --all-targets -D warnings 0 error; cargo fmt 0 diff;
  pytest 基线不变 (249/3); code_check 13/13 PASS (含 RUST_PARITY 0 discrepancies)。
- **审查修正 (2026-09-30 同日, 复审提出三项资金路径缺口, 已全部修复)**:
  1. **正值但不可信仍放行开仓**: 现货查询失败但主 DEX 解析出正值时 `equity_trusted=false`,
     而原实现只在 `equity <= 0` 分支检查该标记 → 半口径值照常参与回撤/日损计算并
     返回 `true`。修正: 闸门①提到分支最前端, 不可信权益**一律** fail-closed,
     既不参与任何风控判定也不放行开仓。
  2. **合法零余额被误判为不可信**: 原实现以"是否找到正数 USDC" (`spot_applied`)
     作为可信依据, 查询成功但余额为 0 (真实清仓) 同样被判不可信 → 永远进不了
     确认窗口, 旧 peak 与熔断闩锁永久残留。修正: 拆成查询成功与正数余额两件事。
  3. **启动路径绕过确认窗口**: 启动分支直接调 `apply_fresh_start`, 单点写入。
     修正: 改走 `check_and_update(.., equity_trusted)`, 与运行期共用同一窗口。
- **二轮审查修正 (2026-09-30, 边界复核发现两项 P1, 已全部修复)**:
  1. **查询成功 ≠ 拿到有效 USDC 数据** (P1): `spot_query_ok` 原先在检查余额内容前
     就置 true, 于是 USDC `total` 非法 (非数字/空串/inf/NaN) 时仍判可信, 静默 0.0
     被当成"可信零余额"→ 照样启动时代重置。修正: 抽出纯函数 `resolve_spot_equity`
     明确四种边界语义 —— 正数 (取值, 可信) / USDC=0 (零余额, 可信) / 空列表或无
     USDC 条目 (零余额, **可信**: USD 计价账户只有 USDC 一个稳定币, 没条目就是没钱,
     这正是真实清仓的形态) / total 非法 (占位 0, **不可信** → fail-closed)。
     单测 7 例覆盖全部边界。
  2. **启动时不可信权益仍初始化风控基准** (P1): `load_or_init` 不接收可信状态,
     用 `current_equity` 建立 peak 与日损锚点并落库 `daily_anchor_day`。UTC 换日后
     首次启动遇到不可信零值 → `day_start_equity=0` 落库, 而日损检查
     `if day_start_equity > 0.0` 恒假 → **当日 5% 日损闸门静默失效**;
     不可信正值则污染峰值与日损基准。修正: `load_or_init` 新增 `equity_trusted`
     参数, 不可信时既不建立也不覆写锚点、不推进 `daily_anchor_day`、不抬升 peak,
     留 0 让后续持续 fail-closed; `check_and_update` 在首个可信周期补建锚点。
     单测 3 例 (不污染 / 可恢复 / 现货零+主 DEX 正的语义)。
  - 修正后 xnlh-real 单测 50 → 53, hl-client 新增边界测试 7 例。
- **顺带修复 (与本例独立但同批门禁暴露)**: `compare_rolling_rust_py.py` Step 3.2
  硬编码 `assert n_periods == 7` 随数据推进恒失败 (Python 侧 overlap guard 现只保留
  6 期落入窗口)。已改为与 Python 侧实际期数动态对齐, 保留"组合模式必须跑满快照
  全部周期"的不变量。**该失败与本次改动无关** —— 已用 `git stash` 隔离验证: 移除
  我的 signal-builder 改动后依然失败, 且 Step 3.1 逐期收益/交易数 100% 对齐。
- **部署记录**: 按 T-FIX-13 / T-FIX-16 分两批部署。T-FIX-16 commit `59f8d67` 于
  2026-09-29 19:57:55 UTC 部署；最终 `xnlh-real` SHA256
  `67b9b3db3093aed32850d7bdff651b919e1a1eb5486914cc640f9fac47a8b3a9`。19:59:55 UTC
  只读验收确认 SHA 一致、服务 active、持仓 0、Breadth Gate ON，权益 `$785.76`。
  本次仅发布代码，未改动云端 peak、kill-switch 或其他风控状态。
- **未决**: ① 历史已被污染的云端 `peak_equity` ($785.76) 是否人工还原仍需独立风控决策；
  ② 同次抖动是否在熔断已触发后清除了 `kill_switch_stopped`，需另查历史日志时序。
- **已知语义**: `zero_equity_cycles` 不持久化，进程重启后从 0 重新确认；真实清仓需重新累计 3 个可信周期。

## 2026-09-25 (资金链路防护与工具链去腐化)

### [DEC-20260925-01] 实盘资金链路防护三道锁：持仓视图降级守卫 + 稳定业务键/超时保留锁 + 外部平仓原子幂等 (T-FIX-05..07)
- **决策时间**: 2026-09-25（当日 06:16 UTC 编译部署上线）
- **背景**:
  1. **T-FIX-05 (降级误平仓与止损自撤)**: 多 DEX 聚合查询时，若部分 DEX 请求失败，`hl-client` 会将 `positions_degraded=true` 并返回其余 DEX 的部分持仓；而主风控轨 `evaluate_exits_and_risk()` 之前的对账逻辑未检查该标志，会将缺失 DEX 的在途仓位当成“链上消失”，进而触发外部平仓结算，并调用 `cancel_exchange_sl` 撤销有效止损，使真实持仓沦为无保护裸奔。
  2. **T-FIX-06 (下单超时重复发单)**: 旧版开仓下单基于秒级时间戳生成 `trade_id`/`cloid`，并在 HTTP 网络报错时立即释放 `pending_fill` 锁。如果网络波动导致超时（请求已到撮合机但响应丢失），下一秒信号周期会因为全新的时间戳派生出全新的 `cloid`，导致 Hyperliquid 原生 cloid 去重失效，产生双倍开仓风险。
  3. **T-FIX-07 (外部平仓重复记账与状态非原子性)**: `trades` 表缺乏唯一索引约束，外部平仓使用动态秒级时间戳 `EXT_{sym}_{now}`，写交易、写事件、更断路器和清键分步执行。若进程在写表后崩溃，重启后会再次落库相同平仓记录并重复扣计熔断器。
- **决策**:
  1. **降级守卫 (Fail-Closed)**: `evaluate_exits_and_risk` 与 `reconcile_external_closes` 强制校验 `self.broker.positions_degraded()`，当降级发生时明确跳过外部对账，禁止删除持仓键，禁止向交易所发出撤销止损指令；同时将已查到的标的合并到 `cached_positions`（不丢弃未见标的），并阻止写入 `__FLAT__` 虚假空仓快照。
  2. **稳定业务键与超时保留锁**: 入场 `trade_id` 改为基于当前 K 线闭合时间戳派生 `TRD_{sym}_{bar_time}`，保证同一根 K 线周期内重试具有恒定相同的 `cloid`（触发交易所原生 duplicate cloid 拦截）；在 `evaluate_entries` 中加入 `has_pending_fill` 门禁拦截；下单发生非确定性超时错误时，保留 pending 锁禁止重复发单；并在带时间戳写入的基础上引入 >120s 自动过期自愈机制，防止死锁。
  3. **确定性 ID 与事务原子化**: 为 `trades(trade_id)` 建立唯一索引 `idx_trades_trade_id`；外部平仓 `trade_id` 改为基于开仓时间确定性派生 `EXT_{sym}_{entry_time}`；实现 `insert_or_ignore`；将交易记录落库、事件记录、断路器更新（仅新插入生效）与状态键清理全部包裹在单个 SQLite 事务中原子提交。
- **影响**: `quant-rs/bins/xnlh-real/src/{engine.rs, db.rs}`, `quant-rs/crates/quant-core/src/ledger.rs`, `quant/scripts/init_trading_db.py`。
- **验证**: 全工作区单测、Mock 降级对账用例 `test_tfix05_degraded_positions_skips_external_reconciliation`、幂等用例 `test_tfix07_external_close_idempotency_and_tx`、`compare_rust_py.py` 0 discrepancies、`code_check.py --skip-blind` 13/13 全通过。

### [DEC-20260925-02] 工具链去腐化与硬门禁常态化：Clippy/fmt 阻断项清零 + 部署脚本战役口号与假参数清理 (T-FIX-08)
- **决策时间**: 2026-09-25
- **背景**:
  1. Rust 编译器 lint 出现破窗：`cargo fmt --check` 存在排版差异，`cargo clippy --workspace -- -D warnings` 存在 3 处风格告警（`int_plus_one`、`needless_borrow`、`from_str` 命名冲突）；
  2. 运维工具输出腐化：`deploy_rust_binary.py` 无论何时发布均硬编码打印 `🎉 T-73 生产服务割接圆满成功！纯 Rust 二进制正式接管实盘。`，属于过时战役口号；
  3. 假参数破窗：模型曾在回复中幻觉脑补出 `python scripts/deploy.py --post-verify`，反手拿去执行被 CLI 拒绝。
- **决策**:
  1. 修复所有 Clippy 告警并将全工作区格式化收敛为 `cargo fmt` 0 diff，恢复 `cargo clippy --workspace -- -D warnings` 零容忍硬门禁；
  2. 彻底清除 `deploy_rust_binary.py` 中的自嗨式战役横幅，统一为客观事实输出 `[OK] Rust 二进制热部署与服务重启完成。`；
  3. 明确杜绝幽灵参数，云端验收统一以既有外测工具 `./quant-go/bin/xnlh-ctl status` 与进程监控为准。
- **影响**: `quant-rs/` 全工作区, `quant/scripts/deploy_rust_binary.py`。

### [DEC-20260925-03] 生产发布秒级留底回滚体系加固与 429 错误保真 (T-FIX-09..11)
- **决策时间**: 2026-09-25
- **背景**:
  1. **部署回滚致命逻辑与留底缺失**: `deploy_rust_binary.py` 原 `--rollback` 硬编码将服务切回已被归档废弃的旧 Python 引擎；部署新版时直接 `mv` 覆盖现役文件，云端缺少历史二进制留底归档，一旦新版故障无法秒级回退；
  2. **HTTP 429 错误上下文吞没**: `hl-client::post_with_retry` 遇到 429 时，在 3 次退避重试耗尽后未将 429 状态码赋给 `last_err`，退化为空泛的 `Unknown HTTP error`，造成错误排查困难；
  3. **选股运维命令潜在误冲洗生产池**: `xnlh-ops rotate` 默认支持直接写生产池，但生产池权威早已交由 Python `run_daily.py` 驱动（DEC-20260919-03）。
- **决策**:
  1. **生产二进制历史留底与一键秒级回退**: 部署前自动以 SHA256 留底备份 `/opt/xnlh/bin/xnlh-real.bak-<sha>` 及 `xnlh-ops.bak-<sha>`（自动保留最近 5 代）；废除 Python 回滚路径，重构为 `--rollback [sha]` 纯 Rust 二进制秒级原子回退；
  2. **429 错误保真与退避窗口优化**: `post_with_retry` 遇到 429 时捕获真实状态码并提取响应样本赋给 `last_err`，退避阶梯优化为 200ms / 600ms / 1500ms，重试耗尽时向外层抛出精准的 429 上下文错误；
  3. **生产写保护硬护栏**: `xnlh-ops rotate` 改写 `pool_symbols` 增加 `--allow-deprecated-algo` 强制参数，默认仅做对照评估，严禁静默改写生产池；
  4. **估值透明度标记**: 外部平仓 `reconcile_external_closes` 无真实 fill 时，`reason` 显式标准化为 `(estimated: trigger_px)` 或 `(estimated: entry_px_fallback)`。
- **影响**: `quant/scripts/deploy_rust_binary.py`, `quant-rs/crates/hl-client/src/client.rs`, `quant-rs/bins/xnlh-ops/src/main.rs`, `quant-rs/bins/xnlh-real/src/engine.rs`。
- **验证**: `cargo test --workspace` 101 项全通过；`deploy_rust_binary.py --dry-run` 与 `--rollback --dry-run` 实测通过；`code_check.py --skip-blind` 13/13 PASS。

### [DEC-20260925-04] Go 构建剥离 VCS 元数据实现跨环境确定性构建
- **决策时间**: 2026-09-25
- **背景**:
  `quant-go` 构建单静态二进制时，Go 1.22 默认注入 `vcs.revision`、`vcs.time`、`vcs.modified` 等印记，导致同代码在不同 commit 或工作树脏状态下构建产物产生 142 字节差异，破坏二进制复现与确定性门禁。
- **决策**:
  在 `quant/scripts/code_check.py` 第 12 道门禁与 `quant-go/README.md` 中将编译命令统一固化为 `GOTOOLCHAIN=local go build -buildvcs=false -trimpath -ldflags="-s -w" -o bin/xnlh-ctl ./cmd/xnlh-ctl`，实现构建产物与 Git VCS 元数据彻底解耦。
- **影响**: `quant/scripts/code_check.py`, `quant-go/README.md`。
- **验证**: WSL 下两次独立构建 md5 均为 `b6eed11ff3b0ef09e4030c346fad6645`，`go version -m` 确认 `vcs.*` 字段完全清除，13 道门禁 13/13 PASS。

### [DEC-20260925-05] Rust 选股同源性与前视漏洞加固：T-74 小样本豁免补全 + run_evaluate K线截止过滤 + 生产写池 --write 重构 (T-OPS-06)
- **决策时间**: 2026-09-25
- **背景**:
  1. **T-74 小样本误杀风险**: `quant-rs/crates/universe-engine/src/asset_score_v2.rs` 虽然配置了 `min_trades_30d: 8`，但在 `check_recent_health` 函数实现中未查询 `trades` 列，未实现小样本豁免。当交易清淡标的（如 KORU 近 30 天仅 6-7 笔交易）出现单笔亏损导致 `exp < 0` 或 `pf < 1.0` 时，Rust 会误判 FAIL 淘汰，而 Python 侧按宪法级 T-74 规则豁免通过，造成 Top 5 分歧。
  2. **评估前视漏洞**: `quant-rs/bins/xnlh-ops/src/main.rs:run_evaluate` 查询 K 线时缺乏 `ts <= ?`（`eval_date 23:59:59`）截断，导致在指定历史日期回溯评估时读取了未来的 K 线数据，造成前视泄露与跨阶段（features vs evaluate）时间轴脱节。
  3. **写池旗标语义混乱**: `Commands::Rotate` 原要求携带废弃的 `--allow-deprecated-algo` 才能写生产池，与最新同源决议（DEC-20260925-02）自相矛盾，生产运维命令应与 `breadth --write` 规范对齐。
- **决策**:
  1. **补全 T-74 小样本豁免**: 在 `asset_score_v2.rs` 的 `check_recent_health` 中查询 `trades` 并在 `trades_30d < min_trades_30d` 时豁免 exp/pf 淘汰判据，输出 `[LOW_SAMPLE trades_30d=X<8: exp/pf 判据豁免]` 备注，并增加独立单元测试；
  2. **封死回测与评估前视**: 在 `run_evaluate` 的 SQL 查询中注入 `AND ts <= ?`（`eval_date 23:59:59`），杜绝未来数据渗透；
  3. **规范生产写池命令**: `Commands::Rotate` 引入标准 `--write` 旗标，保留 `--allow-deprecated-algo` 作为兼容别名，无写入旗标时明确作为只读演练退出。
- **验证**: `cargo test -p universe-engine` 16 项全通过（包含 T-74 豁免单测）；`xnlh-ops rotate --force` 实测选出 Top 5 与 Python 100% 逐字吻合；`code_check.py --skip-blind` 13/13 PASS。

### [DEC-20260925-06] Go 极速监控面板全端点契约补齐与前端双副本 SHA256 门禁守护 (T-OPS-08)
- **决策时间**: 2026-09-25
- **背景**:
  1. **API 端点断链**: Go 内嵌监控面板（`quant-go/pkg/serve`）此前遗漏 `/api/price_history`, `/api/market_radar`, `/api/data_center`, `/api/factors` 4 个关键端点，导致前端 Sparkline 折线图空白、市场成交量激增雷达缺失、底层 SQLite 库状态无法监控；
  2. **前端消费契约不兼容与轮询抹空**: 原 `HandlePositionMonitor` 仅返回简易列表，而前端主干绑定 `DATA.positions = d.details` 字典，导致持仓面板变为空白；且 `HandleFastPoll` 2s 高频轮询返回空数组，周期性抹空前端已渲染的因子与雷达数据；
  3. **双副本隐蔽漂移**: Python 与 Go 双端前端静态资源出现微小漂移（缺少 `exchange_sl` 与 `unknown_backfill` 徽章），缺乏自动化门禁防腐。
- **决策**:
  1. **全量补齐端点契约**: 在 `api.go` 与 `server.go` 中实现 4 个缺失端点，以纯只读模式（`file:%s?mode=ro`）查询 `alpha_os.db`、`universe.db` 与 `trading_log.db`，严格杜绝阻塞实盘引擎写锁；
  2. **重构持仓监控与聚合轮询**: `HandlePositionMonitor` 补充输出 `details` 字典与 `prices` 映射，向下兼容 `positions` 数组；`HandleFastPoll` 聚合真实 `position_monitor`、`signals`、`factors`、`market_radar` 全量数据；
  3. **前端资源双端 SHA256 门禁守护**: 同步对齐前端静态代码，并在 `quant/scripts/code_check.py` 的 `check_go` 中引入静态资源 SHA256 同源校验，只要任一端修改未同步直接阻断门禁；
  4. **全端点集成测试闭环**: `server_test.go` 扩充至 19 个端点覆盖，并针对业务字段与数据格式增加深度断言。
- **影响**: `quant-go/pkg/serve/`, `quant/scripts/code_check.py`。
- **验证**: `quant-go` 7/7 package 单元测试全绿；重新编译 `xnlh-ctl`（当时 15MB 单静态二进制；2026-10-02 复测已降至 10,739,972 B ≈ 10.2 MiB）；`code_check.py --skip-blind` 13/13 PASS。



---

### [DEC-20261004-01] 高频做市与订单流结论的措辞收窄 + 订单流入场过滤器课题立项 (T-RES-02/03)

- **决策时间**: 2026-10-04
- **确认人**: 用户
- **背景**:
  1. 「凛冬堡被动挂单死于逆选择」与「空中花园深档做市不可行」两条结论此前的措辞接近**无条件判决** ("物理死路" / "唯一核心天敌"), 其证据来自 **14 天样本 + taker 成本 + 5s 快照粒度** 的模拟。5s 快照**无法复现排队位置与撤单时序** — 逆选择被高估有一部分是模拟器局限, 不是市场性质。按此措辞, 未来任何人想重验都会先撞上"已被判死"的心理门槛。
  2. 用户同时给出第二个判断: **订单流做 1H 入场过滤器方向正确, 但瓶颈是样本量而非想法**, 并列明三个硬问题 (生产主战场 108 个加密/衍生品标的 vs Trades 仅 6 只且只有 5 只在生产宇宙; 14 天内信号数可能仅几十个而过滤器需证明"被剔除的单显著更差"; 该数据已被 5s 与 1m 两轮实验用过, 再测只能预登记假设)。
- **决策**:
  1. **措辞收窄**: 上述结论的规范表述改为 — **"在 14 天样本、taker 成本、5s 快照粒度下不可行"**。**禁止**写成"彻底验死 / 物理死路 / 结构性不可能"。**结论本身不变, 今后不再投入时间** — 收窄的是归因边界, 不是结论。
  2. **先判可行性再决定投入**: 立项 `T-RES-02` (订单流过滤器, 由 agy 在 `d:\agy_research` 只读执行) 与 `T-RES-03` (108 只长历史 1H 廉价代理, 并行)。**分流判据 = `T-RES-02` 第 1 步产出的信号数 N**:
     - `N ≥ 60` → 做配对检验。同一引擎 (`SLTPEngine`)、同一批信号, 对比"有过滤 vs 无过滤", 看被剔除交易的平均收益与 bootstrap 置信区间。**评判标准是每笔期望是否提升, 不是总收益**;
     - `N < 60` → **不做样本内结论**, 只做特征工程 + 起草影子记录方案, 等 10-06 之后评估, 由 omp 部署、用户确认。
  3. **特征预登记**: 最多 3 个特征 (15m/1H 两个周期; 买卖主动净额占比; 大单占比取此前 7 天成交额 90 分位; CVD 与价格斜率背离), 每个特征 1 个阈值, 登记在测试前。**所有试过的变体数量写进报告作多重检验计数**。信号在 K 线收盘判定, 只用早于收盘的成交, 下一根开盘入场。
- **影响**: `quant/research/lindongbao/README.md` 与 `quant/research/hanging_garden/FINDINGS.md` 的措辞 (待 agy 随结论落库时一并收窄); 本条目与 `T-RES-02/03` 工单共同构成立项记录。
- **验证**: omp 2026-10-04 已完成交接前的独立复现 — 取 agy 分支未合并的 1403 行工具在本地真数据上复跑: `hft_scan_20.py` 20/20 有效 (SNDK OBI5 IC +0.1119 / t=+23.47, 5s 全净利 +2.41bp), `hft_ofi_alpha.py` 半衰期衰减成立, `hf_sim.py` + `strategy_taker_sniper.py` SNDK 成交 313 笔 / 每笔 +1.48bp / Sharpe 2.14 — 与 FINDINGS 记录逐位一致。**该复现只证明既有结论可复现, 不构成对过滤器可行性的证据**。
- **留档**: 用户对"措辞即门槛"的考量 — 一条被写成无条件否定的结论, 其负面作用不只是记录失真, 还在于阻止后续任何人重新检验它。

### [DEC-20261004-01-R1] 代理指标判定 **暂记"未定"** — omp 与 agy 结果矛盾, 待独立复现 (用户 2026-10-04 定稿)

- **决策时间**: 2026-10-04
- **确认人**: 用户
- **背景**: `DEC-20261004-01` 立项后, omp 与 agy 各自跑出**互相矛盾**的结果, 且口径不一致:
  1. **omp** (工具 `quant/research/lindongbao/tools/breakout_proxy_filter.py`): 全宇宙 3,457 笔, 无过滤每笔 **−9.52bp**, 四项全票过滤后保留 311 笔每笔 **−24.85bp** → 判定"过滤变劣"; 报告中曾据此外推"OHLCV 里没有假突破判别信息 / 放弃代理路线"。
  2. **agy**: 同标的口径下 4,233 笔, 每笔 **+5.54bp** (更早一次 4,169 笔 / +3.95bp); 用**单变量** `VOL_ZSCORE ≥ 1.5` 登记, 另报 +23.98% / 43 笔的注入版结果 (无人独立验证)。
- **用户裁定 (三点, 逐条采纳)**:
  1. **测的不是同一个过滤器** — omp 用了四项全票 (`CLOSE_POS≥0.50` / `VOL_ZSCORE≥0` / `RANGE_EXP≥1` / `TRADE_INT≥1`, 保留率 9%) 并**多引入一个新指标** `TRADE_INT`, 而 agy 登记的是单变量 `VOL_ZSCORE≥1.5`。**用户自述上一轮"只要求列出阈值并冻结, 未把 agy 的数值写死", 该模糊由用户承担一部分责任**。→ 故 omp 的四项结论**不能否证 agy 的单变量结论**, 反之亦然。
  2. **三套基线打架** — 同为 108 标的 / 生产信号函数 / `SLTPEngine`, 笔数 4,233 vs 4,169 vs 3,457, 每笔 +5.54 vs +3.95 vs −9.52。**每笔差 15bp 不是噪声**, 窗口 / 费用滑点 / 剔除标的 / 去重规则**必须逐项说明差异后才能比**。
  3. **"OHLCV 里没有假突破判别信息"外推过大** — 一个弱阈值的合取过滤器变差, **推不出**这个全局否定。该表述**从所有报告与结论中撤回**。
- **决策**: `DEC-20261004-01` 下 `T-RES-03` 的判定**暂记为"未定"**。**DEC 主体不得写入"放弃代理路线"或等价表述。**
- **下一步 (用户指定的最干净做法 = 独立复现)**:
  1. **omp 用自己的工具跑 agy 的冻结规格** (`VOL_ZSCORE≥1.5`; `CLOSE_POS` 多≥0.70 / 空≤0.30; `RANGE_EXP≥1.5`), 同一窗口, **逐笔对 key**, 报笔数/均值, 并列与 agy 4,233 笔基线的**差异清单**。一致 = 真复现; 不一致 = 逐笔找分叉点。
  2. **ATR 分位按混杂控制补上** (不是新指标, **不受"预登记后不得加指标"约束**), 并确认其为**滚动**计算。
  3. **官方口径加过滤器**: agy 的 +23.98% / 43 笔须**贴出把过滤器注入 `rolling_backtest` 的 diff**, 由 omp 复核。
  4. **变体计数重列**: omp 原报"累计 3"偏低。诚实清单至少 = agy 3 个特征 + `vol_z` 重定义 1 次 + omp 本轮 4 指标 + 1m 量价比 1 项 = **7~8 个**。agy 的 `VOL_ZSCORE` p=0.0063 乘 7 = **0.044**、乘 8 = **0.050** — **正好卡在 0.05 临界线上**, 必须按真实清单校正后再谈显著。
  5. **数据新鲜度 (优先于研究)**: omp 曾据本地 `alpha_os.db` 止于 09-29 推断"门禁读取的数据有问题"。经只读核对, **该判断有误须更正**: 服务器 `/opt/xnlh/data/alpha_os.db` 为 **2026-10-04 12:00 / 313,458 行 / 108 标的** (新鲜, mtime 10-04 13:00), 本地是 **09-29 21:09 / 301,472 行** 的**陈旧快照** — 即 `T-OPS-22` 已登记问题的又一次实例。**门禁读服务器, 未受影响; 但 omp 此前所有本地研究数字均基于落后 5 天的数据, 已按新副本重跑。**
- **影响**: `quant/research/` 下相关报告与工单; 本条目覆盖 `DEC-20261004-01` 中任何被读作"已判定"的表述。
- **状态**: **未定**。待上述 1~4 完成后由用户定夺。

### [DEC-20261004-02] 放量过滤线封存 + 独立 alpha 立项 (用户 2026-10-04 定稿)

- **决策时间**: 2026-10-04
- **确认人**: 用户
- **背景**: `T-RES-03` 决定性检验 (只取门禁放行日 + agy 冻结规格 `VOL_ZSCORE≥1.5` + 零参数改动) 已完成, omp 复现并补齐统计:
  1. **放行日内提升仍在**: 过滤组 −2.39bp vs 无过滤 −10.57bp, 被剔除 −19.42bp, ATR 两个分层均同向。故"放量只是广度门禁的影子"这一猜想**被否证** (omp 曾据此外推, 已撤回)。
  2. **但统计上不成立**: 移动块 bootstrap (L=5, 4000 次) 95% CI = **[−11.40, +33.97]** (含 0); 逐日符号翻转置换检验 **p = 0.1795**。
  3. **向前验证反转**: 效果显现的 6/7 月之后, 8+9 月 gap = **−21.88bp** (方向反)。月度符号 3/4 不稳定 (+15.6 / +34.5 / −46.4 / +7.6)。
  4. **多重检验**: 诚实变体清单 7 项 → p=0.0063×7=**0.0441** (勉强过); 8 项 → **0.0504** (不过)。**不得宣称显著。**
  5. **标的分化无结构**: 103 只中 44 正 / 59 负; 头部 ACE +292bp(n=3)、SHAZ +165bp(n=5) 与尾部 KIOXIA −383bp(n=2) 全是小样本 + bp 尺度放大, 非可复用结构。
- **决策**: **放量过滤线封存。** DEC 记: **在门禁放行日内有提升, 但统计上不成立 (置换 p=0.18), 按真实候选数校正后不显著, 8–9 月方向不稳, 封存。**
  - **agy 与 omp 数字未对齐** (基线 +0.86 vs −10.57 bp; 8 月 +9.9 vs −46.4 bp) — **不再追**, 原样记录两组数字与"口径不同"的事实。
  - **agy 的 +23.98% / 43 笔注入版作废, 不引用。** (未经向前验证, 且未贴出注入 `rolling_backtest` 的 diff。)
  - **14 天逐笔数据不再追加投入。**
- **同时更正两个被引用的数字 (用户点名核对, omp 实测)**:
  1. **"与现役 r=−0.095 / 组合夏普 +126%"作废。** 实测 (166 共同交易日): `rev_12` hold=1 与 `dual_mode_1h` 得 **r=+0.0675, 95%CI=[−0.0857, +0.2176]**; `ret_z_24` hold=3 得 **r=−0.0219, 95%CI=[−0.1736, +0.1309]**。两个 CI **均含 0**, 宽度 ~0.30 — **现有数据无法把"低相关"与"不相关"区分开**。且 +126% 建立在夏普 4.88 (历史拟合, 已在 STATUS.md 标注) 之上, 一并作废。
  2. **"reversal_12h 每笔 +10.65bp"作废。** 同口径重算: 毛 **+5.487bp**; 扣 taker 0.86bp/边 **+3.767bp**; 再扣滑点 0.5bp/边 **+2.767bp** (成本占毛 **50%**)。另有 **3,969 笔 / 65 标的 / 166 天 → 日均 23.9 笔、名义周转 4.78x/日** (单仓 20% 口径)。
- **独立 alpha 立项 (范围由用户 2026-10-04 三点修正定稿)**:
  1. **"五关全过"必须先摊开**: `reversal_12h` / `ret_z_24` 是从 `FACTOR_REGISTRY` 筛出来的。omp 实测该注册表 **158 个因子** → **Bonferroni 分母 = 158**, 门槛 p < 0.05/158 = **0.00032**。(此前用 7~8 做分母, 差 20~25 倍。)
  2. **容量是约束不是调参**: `ret_z_24` 需 9~42 并发, 生产上限 5 → **先定容量规则, 再测**; 严禁为贴合 5 去挑参数。
  3. **真样本外只有两种**: 筛选截止日之后的新数据, 与筛选没用过的标的。在已看过的 4 个月里做 OOS 分段/标的分半**只算弱验证**。故**必须加向前纸面记录** (见 `T-RES-06`)。
  - **候选池**: H1 横截面 (含 `ret_z_24` / `reversal_12h`)、H2 美股代币开盘缺口、H3 板块内价差、H4 资金费率 — 全部登记进 REGISTRY。
  - **分工**: **agy 起草规格** (只写假设/数据/阈值/验收标准), **omp 复现**; 每个候选规格冻结后才跑。
  - **验收三项**: ① 扣费后为正; ② 与现有突破收益的相关性**带区间**; ③ 向前纸面记录达门槛 (60 信号或 60 自然日, **门槛不降**)。
  - **容量决策 (用户 2026-10-04 选定)**: **为新模型单独设子账户** (更高并发 / 更小单仓)。omp 已提示代价: 单标的爆仓/插针风险下降, 但横截面模型常在市场齐跌时同亏 (8 月即例), `MAX_DRAWDOWN_LIMIT=0.10` / `DAILY_LOSS_LIMIT=0.05` 为账户级, 子账户须**独立判定**, 否则共用熔断计数器会互相触发停机。**属风险路径, 须走用户确认 + DEC 建档。**
- **数据新鲜度 (用户要求先查, 已答)**: **服务器数据健康, 生产写入正常。** 三通道只读核验一致: `xnlh-real` active, equity 写到 `2026-10-04 14:40:01` (30s 节拍); `alpha_os.db` 每小时双节拍在写 (池内 5 只整点 + 全宇宙 ~100 只的 07:15 breadth), 最新 bar `13:00`; `FeedSync`/`[Gate]` 日志活跃 (gate ON 正确拦截)。**"alpha_os 止于 09-29" 是纯本地快照问题** (`T-OPS-22` 又一次实例), 服务器为 313,463 行 / 止于 10-04 13:00。**向前纸面记录的依赖成立。**
- **影响**: `T-RES-02/03` 状态翻牌; `T-RES-04/05/06` 立项; `quant/research/` 合并 main (用户已批准, 安全论证见 `T-RES-03` 工单)。
- **⚠ 历史提交措辞订正 (git 历史未重写, 以本条为准)**: 分支 `omp/T-RES-02-orderflow-dispatch` 上有两个提交的 message 含**已撤回**的表述, 现明确作废:
  - `9e72f0f` — "→ 代理路线否定, 订单流转向影子攒样本(仅设计未部署)"
  - `54409b1` — "代理路线否定(保留组每笔-24.85bp vs 无过滤-9.52bp, 分月4/4同向)"
  **两个 message 里的"代理路线否定"均不成立**, 已被本条 (DEC-20261004-02) 取代。原因见 §背景 1~5: 该数字来自被 `TRADE_INT` 污染的合取规格, 按 agy 冻结规格重跑后为 **+0.611bp**, 且决定性检验表明"有提升但统计不成立"。**commit 历史未重写** (已 push, 且内容本身仍是有效数据), 读者以本条与工单 `T-RES-03` 为准。

## 2026-10-08 (挂交易所 SL 遇 429 增加 3 次退避重试与 Telegram 直报 T-OBS-22 部署)

### [DEC-20261008-01] `7ab2686` 部署: 交易所 SL 挂单 429 退避 3 次重试与 TG 告警 (T-OBS-22 收口)
- **决策时间**: 2026-10-08 07:42 UTC · **确认人**: 用户 (对话明确 "执行")
- **背景**: 开仓入场后若挂交易所硬止损单遇 429 限速或瞬断，需要重试兜底并对失守情况直发告警，避免无硬止损暴露 (`T-OBS-22`)。
- **决策**: 部署 `7ab2686` 的 `xnlh-real` release 二进制；`xnlh-ops` 本轮**不动**。
  - **四要素**:
    1. 来源 commit `7ab2686` (== origin/main == HEAD, fast-forward 无 merge commit)；`git status -s` = 空；
    2. binary sha256 `221821ee8bd243b4f83962d25450fd326dec11a06b8b3e384e3ca791c7815737` (7,840,152 B, ELF 64-bit stripped)；
    3. 批准人 = 用户 (2026-10-08 07:41 UTC 对话 "执行")；
    4. 部署时刻 07:42:05 UTC (替换并 restart 完成)。
  - **传输**: gzip + `scp -O -C`，两级 sha256 一致 (`2af6122b...`)；解压后 sha256 MATCH (`221821ee...`)；替换前备份为 `xnlh-real.bak-fdd606c3`，`mv` 原子替换。
- **前基线 (07:42 UTC 实取)**: active / MainPID 2188302; binary `fdd606c3...` (7,829,400 B);
  - 风控: `peak_equity=805.651642` · `capital=785.76` · `consecutive_losses=0` · `kill_switch_stopped=0` · `exposure_pct=0` (0 持仓);
  - `breadth_gate_state`: ON, b_now=0.4143, drop=-17.1pp (CLOSED: ON);
  - 节拍: equity 30s 连续心跳，最新时间戳无断连。
- **回滚**:
  ```bash
  ssh xnlh-aliyun "sudo cp -p /opt/xnlh/bin/xnlh-real.bak-fdd606c3 /opt/xnlh/bin/xnlh-real.rollback \
    && sudo mv /opt/xnlh/bin/xnlh-real.rollback /opt/xnlh/bin/xnlh-real \
    && sudo systemctl restart xnlh-real"
  ```
- **影响**: ① `engine.rs` `arm_exchange_sl` 挂交易所 SL 遇 429/瞬断增加 3 次渐进退避重试 (250ms/500ms)；② 连续 3 次失败直发 Telegram 紧急告警 (HTML 转义 + 300s 标的级限频防风暴)；③ 闭环保护开仓后硬止损在位。
- **验证 (部署后逐项复核, 全过)**:
  - 运行 binary sha256 = `221821ee...` (一致);
  - MainPID 2216052, RSS 8.4MB (限 512MB);
  - 启动链: Lock -> SQLite -> 5 symbols loaded -> 0 持仓 -> WebSocket live stream connected (0ms 退出监控 ACTIVE);
  - 风控键保持未变: peak_equity=805.651642 / capital=$785.76 / consecutive_losses=0 / exposure=0.0%;
  - 节拍正常: 30s 心跳持续输出。

### [DEC-20261007-01] `e1f9884` 部署: 429 短路 + 降级告警 + 日志时间戳 (omp/T-DOC-20 收口)
- **决策时间**: 2026-10-07 04:40 UTC · **确认人**: 用户 (对话明确 "执行")
- **背景**: `omp/T-DOC-20-obs-tickets` 16 提交经 dsh 逐项自跑证据复核 (指出 Go 清单漏同步 / `T-OPS-30` 误报两处硬伤, 均已修复并复跑 13/13) 后, 用户批准合入 main 并部署。
- **决策**: 部署 `e1f9884` 的 `xnlh-real` release; `xnlh-ops` 本轮**不动**。
  - **四要素**:
    1. 来源 commit `e1f9884` (== origin/main == HEAD, fast-forward 无 merge commit);
       `git status --short` = 空; `git show e1f9884:<file> | grep` 三项关键改动均在该 commit 内 (429 短路 12 处 / tslog 宏 1 / `DegradeKind` 38 处) — **无夹带** (`T-DB-01` 事故硬性前置);
    2. binary sha256 `fdd606c3bc44ce977df6879c7381a4e60a65c66021be3fedb8ee6633e2dea1a9` (7829400 B, ELF `7f 45 4c 46`);
    3. 批准人 = 用户 (2026-10-07 对话 "执行");
    4. 部署时刻 04:40:23 UTC (替换) / 04:42:16 UTC (restart 完成)。
  - **传输**: gzip + `scp -O -C`, 两级 sha256 一致 (`fd667600...`); 解压后 sha256/ELF/size 三项 MATCH; 替换前 `cp -p` 备份, `mv` 原子替换。
- **前基线 (04:38 UTC 实取)**: active / `NRestarts=0`; binary `ba8a464a5bdb682e05a577afe2bed82ebcc80d8ad0106ecde41543254276870b` (7643640 B); 9 个 `.bak-*` 在位;
  - 风控: `peak_equity=805.651642` · `capital=785.76031` · `day_start_equity=785.76031` (anchor 2026-10-07) · `consecutive_losses=0` · `kill_switch_stopped=0` · `exposure_pct=0`;
  - `breadth_gate_state`: ON, b_now=0.5571, n_elig=70, drop=-2.9pp,
    new_trigger=false, cycle.trigger=2026-09-29, min_b=0.4286;
  - 节拍: equity 最新 04:38:26, 近 2h 231 行; trades 20 行 (最后 2026-09-28) → **空仓**;
  - 失败基线: `trading.log`=23, `trading.log.1`=116 (历史存量)。
- **回滚**:
  ```bash
  ssh xnlh-aliyun "sudo mv /opt/xnlh/bin/xnlh-real.bak-ba8a464a /opt/xnlh/bin/xnlh-real \
    && sudo systemctl restart xnlh-real"
  ```
  - `.bak-ba8a464a` sha256 已核 = `ba8a464a...` (与替换前一致); 新 binary 副本留 `/opt/xnlh/bin/xnlh-real.new-fdd606c3` (命名即"新", 避免与 .bak-* 混淆)。
- **影响**: ① 429 短路 — 全 DEX 扫描最坏 26.8s → 0.8s; ② 三类降级告警进 Telegram, **事件聚合** (一次降级一条 + 恢复一条, 不逐条刷); ③ 日志 UTC 时间戳 (129 处);
  ④ 选侧限速 (Python, 下次 12:15 生效); ⑤ gate 数据过期 fail-closed; ⑥ `T-FIX-25` metas fail-closed; ⑦ 面板值形态护栏。
- **验证 (部署后逐项复核查, 全过)**:
  - 运行 binary sha256 = `fdd606c3...` (与四要素 ② 一致);
  - `NRestarts=0`, MainPID 2188302, RSS 20MB (限 512M);
  - 启动链: Param Hash `bd92ed9d...` → Lock → 5 symbols loaded → 双向 →
    Initial equity $785.76 → FeedSync 360 bars ×5 → WS 0ms exit ACTIVE;
  - 时间戳生效: 重启后新日志 26 行全带前缀 (旧行无前缀属预期);
  - gate 复现: `CLOSED: ON (day 2026-10-06, b_now 0.5571, drop -2.9pp)` — 与前基线一致;
  - 新增失败标记 = **0** (panic / ERROR / [E01] / [T-DB-01] / [SL-Guard] Warning);
  - 风控键未重置: `peak_equity=805.651642` / `capital=785.76031` / `consecutive_losses=0` / `exposure_pct=0`;
  - equity 节拍恢复: 04:42:24 → 04:42:57 → 04:43:28 (30s), 值不变。
- **留档**:
  - `d1cf362` (`hl/__init__.py` 拆分) 按用户要求 **10-13 之后**才生效 — 随 main 上云但仅影响 Python import,
    与 Rust binary 无关; 届时回退只需 revert 该 commit 并重跑 deploy。
  - `T-OPS-18` 服务器清理已先行 (`/opt/xnlh/quant/run_real.py` 已删, main 的 `deploy.py` 也已移除该条目) → 本次不会把它传回。
  - 观察期至 10-13: 每日复核 ① 429/T-DB-01/E01 标记 ② equity >90s 缺口 ③ gate 是否翻转。

### [DEC-20261003-02] 规则文件修改分级: 放宽权限单独确认, 其余可攒批 (附机械判定)

- **决策时间**: 2026-10-03
- **确认人**: 用户 (dsh 验收时提出该分级建议, 用户确认)
- **背景**:
  1. `AGENTS.md` §7.3 的"免等待判定"原样把纯文档/工单/测试/Go 工具的改动都划为 13/13 后直接合入, 但 `1ae3741` 用它合入了对 `AGENTS.md` 自身的修改 — 属**执行者自行修改自己的授权范围**;
  2. 补救时 (T-DOC-14) 又走到另一极端: 规则文件的任何修改都逐次单独请示, 造成 `T-DOC-14`/`T-DOC-15` 两次多余往返;
  3. 更关键的是 `26280c4` 引入分级制时, **由 omp 自行把"削弱既有约束"的修改归类为"纯措辞修正"并合入** — 与 `1ae3741` 同型 (改变审批规则的提交由执行者自己判断归类并放行)。
- **决策**: 规则文件 (`AGENTS.md` / `CLAUDE.md` / `GEMINI.md`) 的修改分为两档:
  1. **放宽权限的修改** (新增免等待范围、削弱既有约束、放宽部署/写生产权限) — **必须单独、即时提出确认**, 不得攒批、不得自行合入;
  2. **其余** (纯措辞修正、补充"为什么"的事实、收紧约束) — **可攒在一起, 每天最多问用户一次**。
  并配一条**机械判定** (字面规则, 不依赖主观归类):
  - 凡修改 §7.3 或规则文件审批流程本身的提交, 一律单独确认;
  - diff 中删除或弱化"必须/须/禁止/不得/需用户确认"等字眼, 或新增"免/可直接/无需/可攒批"等字眼的, 一律按放宽权限处理;
  - 宁可误报为放宽权限 (多问一次), 不可漏报 (自行放行)。
- **影响**: `AGENTS.md` §7.3 例外 1 (已确认并改写); 本条目本身即为"用户于 `DEC-20261003-02` 确认分级制"的记录。
- **验证**: `code_check.py` 13/13 PASS; §7 编号 1..11 连续; 纯文档, 零代码。
- **留档**: `26280c4` 的自审自放行行为与本次确认的区别 — 内容可接受 ≠ 流程正确。分级制的约束对象是执行者, 故判定权必须可机械复核, 不能依赖执行者的自我分类。
### [DEC-20261003-01] 回退 T-FIX-19 外层兜底清理 (`481895b`) 与 10-01~02 批次记录补登

- **决策时间**: 2026-10-03 (回退代码由 agy 于 10-02 提交, 用户 10-03 批准合入与部署)
- **背景**:
  1. **冗余安全网**: `bda1524` (omp, T-DOC-06 栈) 在 `ensure_exchange_sls` 外层加了"按 cloid 撤旧单失败后再调一次 `cancel_other_sl_orders`"的兜底。但 `arm_exchange_sl` 成功路径**内部**（[engine.rs:1538](../../quant-rs/bins/xnlh-real/src/engine.rs) `place_order` 的 `Ok(_)` 分支）本就调用 `cancel_other_sl_orders(sym, &cloid_hex)` 按交易所实况清理该标的其它保护性触发单 — 外层那次是重复劳动。
  2. **更隐蔽的缺陷**: 外层兜底从 `shadow_state` 重读 `k_sl_cloid` 作 `keep_hex`。若"挂新成功 + 写 shadow 静默失败 + 撤旧单也失败"三者同时发生, 读到的是**旧** cloid → 保留旧单、撤掉新单。此即 omp 自报的 `T-FIX-26`。虽最坏结果只是档位未升级 (仍只剩一张 reduce-only 止损单, 不会反向开仓), 但方向与 `arm_exchange_sl` 内部清理相反。
- **决策**: `revert` 掉 `bda1524` 的 175 行 (兜底逻辑 + `ArmOkCancelFailBroker` 测试), **不动 T-FIX-19 本体** (`2edd00e` 的 `armed_ok` 守卫 — 仅在新单挂成功后才撤旧单, 保留)。比"改对"更省事: 内部清理已覆盖全部常规路径, 外层网只有成本没有收益。
- **影响**: `quant-rs/bins/xnlh-real/src/engine.rs` **−175 行**。合入 `31bec9b` (merge of `481895b`)。
- **验证**: 常量证明 — 兜底残留 (T-FIX-19 收尾 / ArmOkCancelFailBroker / Retrying stale SL cleanup) = **0 处**; T-FIX-19 本体 (`armed_ok` / `arming new SL failed`) = 3 处保留。部署后 `shadow_state` 九键逐项一致 (`peak_equity=805.651642` 未重置), equity 30s 节拍无 >90s 缺口, `trades_since_restart=0`, panic/ERROR/`[T-DB-01]`/`StateUnavailable` 均 0。
- **部署四要素 (§7.3)**: ① 来源 commit `31bec9ba27f686cf5b43f554ac00093075493f3c` (main, 已 push; worktree `git status --short` = 0 行); ② binary sha256 `ba8a464a5bdb682e05a577afe2bed82ebcc80d8ad0106ecde41543254276870b` (替换前即比对 ELF `7f 45 4c 46` 与 sha256, 字节数 7643640); ③ 批准人 = 用户 (2026-10-03 对话批准 `481895b` 合入与部署); ④ 部署时刻 2026-10-03 **08:27:15 UTC**, 备份 `.bak-2e749309` (sha256 已验 = `2e74930963a1b935…`, 未覆盖任何历史备份)。

#### 部署/回滚时间线 (2026-10-03, 事实按 `trading.log` 启动行与 `systemctl status` 提取)

| 时间 (UTC) | 动作 | 二进制 sha256 | 结果 |
|---|---|---|---|
| 01:48:20 | systemd 停停旧服务 (`2e749309`, MainPID 2062784) | `2e749309…` (停) | clean stop |
| 01:48:20 | `sudo mv` 原子替换 + `systemctl restart` | — | 替换完成 |
| **01:48:27** | 新二进制**首次启动并完整跑通** | **`ba8a464a…`** | 见下方启动块证据 — **实际健康** |
| ~01:48:40 | omp 读 `systemctl is-active` → `inactive` / `MainPID=0` | — | **结果异常, 成因未明**(三条假说均被实验否证, 见下) |
| ~01:48:40 | 按"任一项不达标立即回滚"执行回滚: `sudo cp .bak-fd5b2e7 → .rb` + `sudo mv` + `restart` | `2e749309…` (恢复) | **无谓回滚** |
| 01:48:56 | 旧二进制重新启动 | `2e749309…` | active |
| **01:49:03** | 旧二进制 Boot 初始周期 (回滚后稳态锚点) | `2e749309…` | 正常, 见启动块证据 |
| 08:27:00 | 重新部署: `sudo mv` + `restart` (§7.3 四要素齐全) | — | 替换完成 |
| **08:27:08** | 新二进制启动首周期 | **`ba8a464a…`** | FeedSync 360 bars → Gate ON (`b_now=0.5857`) → Signal 5 条 ✓ |
| **08:27:15** | 服务 active, MainPID 2088285 | `ba8a464a…` | **本次为正式生效部署** |
| 09:00:01 | 新二进制首个正式整点周期 | `ba8a464a…` | 同路径, `b_now=0.5857` 一致 ✓ |

**启动块证据 (证明 01:48 那次并非失败)** — `trading.log` L18350 起, `ba8a464a` 在 01:48:27 完整启动: 加锁 (`/opt/xnlh/data/real_engine.lock`) → 连 DB → HL client 合并 129 个 HIP-2 资产 / 解析 10 个 HIP-3 DEX → 加载 5 个池标的 → 双向交易范围 → WS Feed 连接并订阅 AllMids → 三个标的设 2x isolated → 初始权益 $785.76 → 进入事件驱动双轨 loop → **`[Boot] Running initial cycle ... at 2026-10-03 01:48:27 UTC`** → FeedSync 360 bars → `[Gate] Breadth gate CLOSED: breadth gate ON (day: 2026-10-02, b_now: Some(0.5429), drop: Some(-10.0)pp)` → 持久化 5 条信号 → WebSocket live stream ACTIVE。**无 panic、无 ERROR。**

**回滚后 (01:49:03) 同一条路径的证据** 见 L18396 起: 旧二进制同样完整启动, Boot 周期 FeedSync 360 bars → Gate ON (`b_now=0.5429`, 与 01:48 一致) → Signal 5 条。

**结论**: 01:48 的部署**实际成功**, 回滚由一次**未经复验的 `inactive` 读取**触发。真正的问题**不是二进制, 而是判决纪律缺失** — 依据一条未交叉验证的状态读数执行了不可逆的生产写入。

**根因查证 (2026-10-03 用户要求补证后实查, 结论: 未查明)**:

- **已证实**: `journalctl -u xnlh-real --since '2026-10-03 01:48:00' --until '2026-10-03 01:50:00' --no-pager` 全文仅四条 systemd 记录 — 01:48:20 与 01:48:56 各一组 `Stopping → Deactivated successfully → Stopped → Started`, **两次都是 systemd 主动停**, **无 `Main process exited` / `Failed` / 自动重启**。故新实例自 01:48:20 持续运行 **36 秒**至被主动停止, 与 `trading.log` Boot 时间戳 (01:48:27 / 01:49:03) 吻合。
- **假说状态 (措辞经用户 2026-10-03 修正)** — 未复现即不可断言, 不得当作结论引用:
  ① "Git-Bash 侧 ssh 读 systemd 拿过期快照" — **未复现**: 同一条命令现在复读 **5/5 正确** (与 WSL 侧一致, exit 0, stderr 空);
  ② "稳态下该通道不可信" — **未复现**: 稳态 5/5 正确;
  ③ "restart 后未等待造成的过渡态" — **无法在不重启生产的前提下测试, 既不能证实也不能排除**: 复现读到的 MainPID 仍是 2088285 (08:27 那个实例), 说明期间没有重启过服务; 当时读取的**确切时间未留存** (只记"约 01:48:40"), 失败端原始输出也未留。若读取恰落在 01:48:20 前后"服务已停、新进程未起"的**不到一秒间隙**里, 看到的就是 `inactive`/`MainPID=0`。**不应为验证它而重启生产服务。** 其余实验 (① 与 ②) 也**不能**反推排除 ③ — 它们跑在服务稳定运行的前提下。
- **故归因应记为"读取结果异常, 成因未明"**; 而**规则部分独立成立** — `AGENTS.md` §7.9 已补"判决纪律": 命令失败或空输出不得解释为 inactive; 下"服务不在运行"的结论前必须确认读取本身成功并用第二独立通道复验。

**备份链 (只读 `sha256sum /opt/xnlh/bin/xnlh-real.bak-*`, 无 sudo)**:

```
2e74930963a1b935b94f49f2e4d6df44da9907c10870c3774b9623b68bb37e55  xnlh-real.bak-2e749309   7643448  Oct  3 08:27
2e74930963a1b935b94f49f2e4d6df44da9907c10870c3774b9623b68bb37e55  xnlh-real.bak-fd5b2e7     7643448  Oct  2 13:30
6306b8fd84008d27de4378dfa608404de448f23aee67b2c183585bfff75dfd20  xnlh-real.bak-6306b8fd    7595832  Sep 30 18:28
67b9b3db3093aed32850d7bdff651b919e1a1eb5486914cc640f9fac47a8b3a9  xnlh-real.bak-67b9b3db    7595768  Sep 30 18:28
7bad98f370bb42d45a5a8c29934d249a90dcc07b125aacc37c94caeec3eab66a  xnlh-real.bak-7bad98f3    7616536  Oct  1 19:50
afa53a87bdcaf327d8c5075f92e924d47b8b0cb52cf199b81d9a9d302192669c  xnlh-real.bak-afa53a87    7616536  Oct  1 15:01
cbd76bd8543709d6a263c934ca4b43866eaa61989b0f0213c87e9e168889b7fc  xnlh-real.bak-cbd76bd8    7645560  Oct  1 19:51
db013f03541847f2f45401e4fd0d99820baff7e1f06dcf0ffbec823332cb93ac  xnlh-real.bak-db013f03    7591608  Sep 29 19:57
```

注: `.bak-2e749309` 与 `.bak-fd5b2e7` 内容相同 (同一 `fd5b2e7` 构建), 前者为 08:27 那次部署所建、后者为 10-02 所建; 二者均为有效回滚点。

> ⚠ **本条目为补登 (T-DOC-10)**: 上述合入与部署发生时**未同步登记 DEC / 工单 / 状态锚点**, 记录只活在 commit message 里, 且 commit message 未写批准人 — 违反 `AGENTS.md` §7.1 (commit 写为什么) 与 §7.2 (部署记二元组)。omp 2026-10-03 自查发现并由 dsh 验收时指出 (三个口子), 现补登。
> 📌 **同类缺口 (尚未补, 待立项)**: 10-01~02 的 `T-FIX-16`~`T-FIX-23` (agy `3cd5ab6`)、`T-OPS-25`、`T-DB-01` (omp `395bf2b`/`13f12e6`)、`T-TEST-02` (omp `fefe429`) 均无独立 DEC 条目, 只有 TASK_BOARD 工单。是否需要为"生产二进制变更"统一补 DEC, 由用户定。


---

## 早期架构决策历史归档

> 2026-09-20 及更早期的历史架构决策记录（DEC-20260910-01 ~ DEC-20260920-05 等 18 项决策）已归档至 [archive/docs/DECISIONS_ARCHIVE_20260920.md](../../archive/docs/DECISIONS_ARCHIVE_20260920.md)，历史全文亦由 Git 提交记录永久保存。


## 2026-10-16（当前剩余工作分类）

- codex基于main@4244367恢复d05fb4a与816cda1的文档内容并更新任务看板分类；原方向、经验和接口审阅没有重新执行。当前只记录3项工程与1批文档、2项证据保留、4组运行观察、1项历史阻塞和5组冻结/挂起；不修改业务代码或规则文件，不跑全量，不连接生产。此前候选原授权/时间保留作历史，本候选合入另需用户批准。


### [DEC-20261016-01] 汇总本批修复与限定核查，保持突破模型冻结

- **背景**：用户在讨论最优停止/前三根K线后明确“这个模型不能动”，随后要求开始下一步。按此前约定先整理待合成果，再进入运行正确性检查。本次授权为本地准备可审阅候选，不是main合入或生产授权。
- **决策**：基于最新origin/main@4244367，将efeb5cb、e212538、47b5138、c50028c合为一个候选，按任务ID合并看板，避免旧状态相互覆盖。原报告保留来源/时间，当前状态以看板和批次清单为准；原候选无需再分别合入。
- **冻结范围**：不修改突破信号、策略参数、交易窗口、选股评分、风控阈值、撮合或生产Gate；模型分派补丁只防未知名称/无批量能力/同名歧义静默替换。后续检查区分执行缺陷和策略研究，修复不作为改策略理由。
- **验证**：两个非Markdown文件与已独立24项验证及全量13/13/399pass/9skip/NUMERIC_EXIT_CODE=0的07f223d逐字节一致；其他差分只Markdown。按既有相同源码验证复用，不再重复耗时全量；检查文档链接/围栏/diff，静态交叉复核。skip及缓存二进制证据边界保留。
- **停止条件**：形成完整来源清单与批准用diff stat后提交推送独立分支；不自合main，不删除别人分支/活动worktree，不部署或读取生产数据库。批准合入后再开“有仓位但保护失效能否发现”的离线核查单；本轮没有执行该核查。
- **状态**：codex登记2026-10-16 11:03:36 UTC，分支codex/T-CLOSE-20261016-batch，pending_user_merge。Go已知显示缺陷延期、路径例外/T-OPS-32总项、Q1/L3、历史阻塞、事件观察及冻结项不自动完成。

## 2026-10-21（EXIT-RESIDUAL发布）

### [DEC-20261021-07] 剩仓修复合入及real单文件发布（codex）

- **背景**：部分退出后外层旧数量污染新SL/快照/敞口；13行最小修复、204 Rust测试及全量13/13已通过。
- **决策/批准**：用户明确“合入 并且部署”，另明确允许本次生产账本前后backup下载核查及临时目录清理；codex已ff合main4bcdebe。消息精确时刻未提供，本记录写入2026-10-21 14:49:08 UTC不冒充批准时间。
- **影响**：仅新real binary736f77fa、旧版备份/stage/原子替换及real服务停启；其他两服务/ops/配置/模型/Gate不变。用户不启用子Agent，自审不称独立审阅。
- **验证**：4bcdebe干净构建，禁网真实release dry-run退出0；前副本785.76031/账面空仓/peak805.651642/kill0/连亏0/Gate ON。实际替换前硬断言旧运行/磁盘SHA及最新副本业务状态无漂移。
- **部署**：已完成；14:50:22 UTC新PID2641443，运行/磁盘736f77fa，三副本资金/风控/Gate/池/成交一致；dashboard/collector/ops未动，14:55自然cron与连续心跳正常，14:56精确清理temp/stage，旧件留底；未回滚。见[发布收据](../../archive/docs/T_DEP_20261021_EXIT_RESIDUAL_CODEX.md)。

- **最终收据补记（2026-10-21 14:57:42 UTC）**：三份下载副本本地双层SHA/integrity与业务比较通过；启动既有30天保留清理发生且已单独说明，不误称原库字节未变。14:56:11复核新进程身份仍一致；最新所见心跳14:55:57/自然cron14:55:01。实际交易所实时挂单和真实部分成交未核，不升级观察项。操作器全文与原始日志SHA已归档；状态文档独立分支等待后续合入。

## 2026-10-21（总项收口与外部资金核查）

### [DEC-20261021-08] 分开已修闭环、估值污染与资金流设计口径（codex）

- **授权/背景**：用户“按顺序开始吧”，承接发布文档/T-OPS-32/外部资金衔接核查；仅本地证据工作，不含再次合main、业务修复或本轮生产动作。记录2026-10-21 15:19:08 UTC，消息精确时刻未提供。
- **决策**：c295ace/e1640a4发布文档作为自身cherry-pick纳入单一后继候选，旧分支不重复合；T-OPS-32已修现役子项不重做，私有实证SD-01仍保留总项未完；软链/手动/研究默认延期，不自动移库。
- **影响**：EF-01外部估算PnL可增/清真实连亏，立P1；EF-02外部部分减仓记账、EF-03净资金流口径、EF-04真实成本各按能力/设计缺口说明，不冒称已全部修复。不因reason含estimated就当真实成交，不擅自移动峰值/解熔断/改阈值。
- **验证**：Git导出原实现、真实函数/SQLite/NullBroker，4个Rust test/8场景、Python真实错源与显式缺源对照通过；204既有测试被过滤未重跑。源码零修改、不启子Agent、不连生产，不跑文档全量门禁；探针/源指纹/直接数字收据已归档。
- **停止条件**：本轮结束于可审报告和工单；EF-01核心范围先明确成交证据/未知期fail-closed和保护/退出不受阻，后按规则批准修复/合main/生产。Q1/L3、历史证据、自然事件与冻结项不升级，不自动修核心。
- **证据**：[总项收口](../../archive/docs/OPS32_CLOSEOUT_CODEX_20261021.md)、[外部资金核查](../../archive/docs/EXTERNAL_STATE_AUDIT_CODEX_20261021.md)。
