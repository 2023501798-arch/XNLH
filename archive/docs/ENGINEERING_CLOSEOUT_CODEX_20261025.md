# 工程修复阶段收尾与面板接线清单（codex；2026-10-25）

## 结论与本轮停止点

user要求最后一次工程收尾，随后转向现有面板适配，让已完成的数据分解可以看见。本轮只核对交付、校准现有文档、整理接口与验收条件；不修改业务代码，不新增平台/策略或切换费用与资金流风控，不重跑代码门禁。

基点 main/origin/main=`99e7e0b8a66bed3c3966c358322eb980b22ad74b`。最近部署源`4ec4fa36bf0a6a233aa3db2084d3d896dc030c77`到此基点的差分仅10份文档/收据，业务源未变化。既定修复已按各批收据交付；本轮没有发现需要立即重启或回滚的证据。仍有一项本地工具安装尾项，见下表；未来资金政策、真实事件观察和冻结项没有被宣布“全部完成”。

本轮结束条件：交付清单、当前看板、生产锚点、面板数据地图及下一批可执行范围均已留档；不以未来资金费/NAV能力完成为本轮结束条件。文档候选合入需user单独批准，准备本文件不等于批准面板代码实施、主干合入或生产操作。

## 交付核对

| 对象 | 当前证据与结论 | 处理 |
|---|---|---|
| Rust real | 最近部署源4ec4fa3，业务受测4839c14；2026-10-25 09:02:03 UTC运行/磁盘均`ad5ec6610f6e684fc397c45a1c9a8e7f188a1e8431cf9be819b0fc5b46b9910e`，PID2855416，active/running，NRestarts0 | 无本批业务漏部署；这不证明全部交易场景都已在实盘发生 |
| Rust ops | 本次实读磁盘`d8df08e5fd652ae2bf1d9a7bfd07aaff2c0245a6dc004c06a1abac4872aaea1f`，与TLS升级/后续发布收据一致 | 未按最新main重新构建，不冒称和real同源全树；后续成本采集主要在real，无理由仅为文档收尾替换ops |
| 线上面板 | active/PID2637525，启动10-21 10:54:30 UTC；实际`/opt/xnlh/.venv/bin/python -u /opt/xnlh/quant/dashboard/app.py`，工作目录/opt/xnlh/quant | 线上是Python Flask，不能只修改Go嵌入页面就宣称用户已看见 |
| 7个现役Python/页面文件 | app.py、HTML、JS、feed_watch.py、trading/db.py、pool_bridge.py与main逐字SHA相同；CSS字节SHA不同，但原始字节证明只差843处CRLF/LF，规范化后全文相等 | CSS无内容功能漂移；未来正式发布仍须按实际字节双SHA验收，不能把规范化相等冒充部署SHA一致 |
| 本地Go工具 | `/mnt/d/XNLH/quant-go/bin/xnlh-ctl`仍`1c9b4e331a1d3e077ea669d2523d15451545822cdd5b34d8ebe362f5611e3c8c`，对应10-21已有安装收据 | Doctor修复204cdf5已在main，但此现用产物未重编；作为后续本地工具交付尾项，不再报告“所有运行端均已更新” |
| 选池/数据边界/回测 | 已有修复源ded414c、2230979及路径/符号/Parquet比较等记录均在main历史；现役feed/bridge/db文件本次有SHA交叉核对 | 不重新拉新/换池或重做回测；未逐一核验全仓每个生产文件，不能把7文件抽样写成全量清单 |
| Q1/L3 | 原约定的完整20轮、快速≤25s以及独立用户空间release行为对照已按10-24证据收口；11f2051/98a1a8e均为当前祖先 | 复用已有证据；保留额外只读断言失败、共享内核、非字节可复现等边界，不再重复测到绿 |
| 最近部署文档 | 99e7e0b包含执行与前基线收据 | 将当前状态改为已合；保留原部署报告“待合”为当时快照，不循环追加“合入状态的合入状态”工单 |

[交付身份与祖先关系](ENGINEERING_CLOSEOUT_20261025/delivery-inventory.json)、[源文件逐项比对](ENGINEERING_CLOSEOUT_20261025/source-asset-comparison.json)、[Go产物元数据](ENGINEERING_CLOSEOUT_20261025/local-go-build-info.json)、[CSS字节与换行比较](ENGINEERING_CLOSEOUT_20261025/production-css-diff.txt)。Go产物未嵌入VCS提交，依据完整SHA与10-21安装收据识别，不伪造其源码提交元数据。

## 服务器实际情况与证据时点

使用xnlh-aliyun技能做服务/文件/日志只读核查，不运行doctor/heartbeat等可能附带写入的业务命令，不使用sudo、不读.env/凭据，不新取生产库副本、不调用需要读库的在线HTTP接口。

- 09:02:03 UTC三服务active/running；real PID2855416（05:09:37启动），dashboard2637525（10-21启动），collector1755712（09-22启动），NRestarts均0。
- 已读日志最新心跳09:01:53 UTC：Equity $785.76、Margin $0.00、Positions0、Exposure0.0%；09:00:02 FeedSync成功360 bars，池CRWV/GME/HIMS/SAMSUNG/SOXL。
- 09:00:02引擎日志Gate CLOSED，day10-25、b_now0.1143、drop-11.4pp，拦新开仓；这与05:15:06副本中的前日Gate是不同时间证据，不解释为数据矛盾或人工改门。
- 09:00:13真实NonFunding摘要observations0，明确no financial coverage/totals、risk_eligible=false、NAV inactive；后台cost为无唯一生命周期而unallocated，risk comparison unavailable。不能显示成“全账户费用0”“本金0”“真实净盈亏已核实”。
- heartbeat.log最新[OK]为09:00:01 UTC。这里只证明截取窗口看到这些事实，不据此证明全天无异常、所有告警送达或当前交易所无挂单。
- 精确账本风控仍引用上一已授权collector-post副本截至05:15:06 UTC：equity/capital785.76031、peak805.651642、day_start785.76031/anchor10-25、连亏0/kill0、__FLAT__；20笔成交不变、费用revision268。09:02未新读库，因此这些数值不冒充09:02新核验。日志到revision313也不等于313笔费用事件。

[本轮原始只读取证](ENGINEERING_CLOSEOUT_20261025/readonly-production.json)；上一[部署收据](T_DEP_20261025_PRINCIPAL_CANDIDATES_EXECUTION_CODEX.md)。原始脚本仅通过SSH stdin执行，未往服务器放脚本；可识别公开账户地址按说明脱敏。CSS首次text=True读回受Python换行转换导致摘要断言失败，后用原始bytes复核SHA与换行数量，初次错误不作为线上漂移证据。

## 当前任务分层

| 类别 | 任务 | 本次结论 |
|---|---|---|
| 已交付修复 | 订单/止损/恢复、监控自身失败、数据源边界、手续费证据侧账、旧归档兼容、风险决定审计、费用只读差异、本金候选观察 | 按各限定验收范围完成；最新real已部署，记录已合；不重新批量开审核任务 |
| 本地交付尾项 | Go Doctor 204cdf5代码已合、常用Go旧产物 | 后续本地工具更新需固定来源/构建/定向验证后安装并留旧件；本轮只登记，不运行旧Doctor冒充新实现 |
| 下一阶段 | 现有面板适配 | 本轮准备地图与范围，尚未改UI/后端；先让用户看见已有事实 |
| 未来能力/外部证据依赖 | T-AUD-20261025-FUNDING-IDENTITY，T-DESIGN-20261021-CASHFLOW-POLICY，EF-03/04剩余资金费最终性/NAV/完整成本风险消费 | 保持未完成，需协议证据、非空样本及明确政策；不是今天未修的代码故障，不作为面板启动前置 |
| 已按决定保留 | T-OPS-32物理布局/手动入口 | 既定源边界修复完成，无活跃搬库计划；把总项限定关闭，历史过程仍保留 |
| 自然观察 | T-OBS16/17/18/19/24、非空成本/本金和首笔风险差异 | 等真实事件；不试单、不强开Gate、不造充值提现或用旧样本凑指标 |
| 历史证据阻塞 | T-BT-02 | 缺历史成员/刷新快照，不能靠修改代码补出历史事实 |
| 冻结/挂起 | T-SEC01/02、T-OPS07/06/14、T-TEST04 | 沿用用户决定，不计为本轮修复欠账 |

## 面板数据接线：已有东西在哪里

基于99e7e0b静态调用/路由走查；未启动新服务、未发生产API请求，不能把本节写成在线接口验收。[源文件SHA、实际行号与路由清单](ENGINEERING_CLOSEOUT_20261025/panel-source-inventory.json)。

| 用户希望看见 | 已有来源/入口 | 面板现状和适配约束 |
|---|---|---|
| 余额、权益、持仓、旧交易盈亏 | equity、position_snapshots、trades；Python/Go已有/api/equity、/api/positions、/api/trades、/api/fast_poll | 保留原口径；不得从账户权益再次扣手续费/资金费，旧pnl不能重新标“完整实际净收益” |
| 熔断/连亏/日损 | shadow_state及equity；两端/api/risk_status | 已有valid/status/asof且陈旧/缺字段拒绝正常；显示原始权益风险口径，NAV未启用，策略估算费与最终成本分开 |
| Gate和不开仓原因 | breadth_gate_state、已有池/系统接口、引擎实际日志 | 显示Gate状态、原asof与阻断原因；OFF只代表一项门槛解除，不表示保证开仓。缺镜像/过期要显示未知 |
| 行情/采集新鲜度 | 行情时间、feed_sync_meta、equity时点；/api/data_status、/api/data_center、/api/pool、/api/system_status | 区分K线开盘时刻、闭合时刻、同步时刻和本次请求时刻；本机进程状态不冒充云端服务状态 |
| 生产版本/参数 | 实际/proc执行件SHA与发布manifest；/api/engine_config | Python取仓内预设而非运行进程证明；Go明确unknown，无可信运行源。不用本地git/Python预设/展示标签冒充线上commit或权威PARAM_HASH |
| 三路账户流水采集 | account_evidence_batches/events/checkpoints、collection_state/jobs | 两个web目录及Go db包未见消费；新增只读适配时分别显示端点、scope、查询窗口/采集时点、遍历状态、缺口；观测推进≠财务覆盖/最终性 |
| 手续费侧账 | account_cost_heads/revisions/claims；Rust db::read_cost_evidence，cost_attribution强类型投影 | 当前由real后台消费，无Web API；读者应同snapshot验证head/revision/digest/scope/长度及payload。表存在/行数不等于可核实费用；只显示as-recorded，保留撤回/未知 |
| 原风险决定与费用后差异 | risk_decision_audit、db::read_cost_comparison、risk_fee_comparison_summary | 无Web API；同一生命周期/退出trade绑定，原决定不可改写；旧记录无审计、成本未证或无真实退出显示未核实，不能补0 |
| 本金候选 | 原始NonFunding批次；LedgerBatch::principal_candidates、db::read_principal_candidates、collector摘要 | 无Web API；精确批次+scope+时间绑定才显示候选标签，重复仍是观察数，恒risk_eligible=false/NAV inactive；不加总成净入金，不凭余额差补事件 |
| 资金费 | Funding原始批次、未分配状态 | 能显示“有/无当前观察、未归属/身份未证/最终性未证”；不能根据空页证明全历史为0，不加入净收益或连亏 |

Rust的read_cost_evidence等是现有binary内部函数（部分为private/pub(crate)），不是可供浏览器直接fetch的HTTP接口。现有Web进程无法直接调用这些Rust函数；后续必须明确受支持的只读投影/适配方式，不能把字符串日志当新的财务权威，也不能仅SELECT JSON后跳过验证自称已复用Rust判断。

线上Python与Go共享HTML/JS/CSS有逐字同源检查，适配时两端公共资源必须一并更新。Go后端没有新接口时，同一页面只显示明确unsupported/unavailable；不能把404/缺表洗成全零。此次没有迁移Python服务到Go，也没有新增第三套面板。

## 下一阶段建议的批次与验收

### 第一批：现役面板概览与账户采集状态

目标：打开现有页面能理解“系统是否在运转、为何没开仓、新采集数据是什么状态”。先做Python真实现役入口及共用页面，不做账务重算；Go对新增能力显式未支持，保留既有路由兼容。

建议范围：Python app.py的只读适配、现有共享HTML/JS/CSS（双份保持同源）及正式API/前端回归测试；如需新增helper或稳定运行身份投影，先给出具体文件和调用闭包，不在这份文档中预先授权模块拆分。优先复用现有页面分区，不复活已撤实验页面。

- 状态卡：资金/持仓、Gate与asof、行情/权益时效。原有字段与语义不变，陈旧缓存及时清除。
- 账户证据卡：三来源按各自scope列出最近观察窗口/采集时点、查询遍历状态和未解决缺口；只显示证据元数据，不做费用/本金总额。所需数据已落SQLite，但API本轮尚未实现。
- 版本卡：只有来源可核实才展示生产版本，否则明确“运行版本未核实”；可显示仓内参数预设，但标签注明与生产事实的区别。
- 本地Go工具尾项可独立准备重建和诊断定向验证，安装动作与UI交付各留版本，不混称线上面板已变成Go。

验收必须覆盖：正常、旧schema/无表、缺库、损坏JSON、超大输入、同账户多scope、空观察、陈旧/未来时间、HTTP失败后旧正常清除、未支持后端、UTC一致；前后私有库/schema/文件摘要不变、不创建缺失库、不联网交易所、不把异常变0。真实路由与两份JS驱动，不仅测自写模拟函数。页面正常显示和错误显示都要有实际可读的浏览器证据；截图脱敏公开账户等信息。局部先定向，通过后含代码主干候选按原规则跑13/13，部署另批。

### 第二批：成本与风险依据的可追溯展开

第一批可用后，将手续费head/revision、原退出风险决定与差异、未分配原因按生命周期展开。先选定能复用现有Rust验证语义的稳定只读投影；只读snapshot/绑定/撤回与旧schema兼容为前提。只显示估算/已记录费用后对比，不命名为完整实际净PnL，不把迟到修订送回原断路器。费用不完整时仍可展示缺口，不等待资金费全部研究完才做面板。

### 第三批：本金候选及证据详情

沿现有精确批次投影展示候选类别、方向、资产、窗口与缺口；不显示资金流中性NAV已工作，不加总重复观察。只有真实新需求才深化原始明细/筛选，不添加编辑、下单、Gate开关或自动处置按钮。

本轮只交付上述设计，不因顺序列出三批就宣布这些代码已开工。资金政策与全成本风控仍单独决策，不作为面板适配隐含范围。

## 原13项质量准则保留

沿用[10-24阶段收尾](PHASE_CLOSEOUT_CODEX_20261024.md)的原标准及[Q1/L3收据](Q1_L3_CLOSEOUT_CODEX_20261024.md)，不删原阈值或把缺证据改通过。本轮补最新证据时点，未重新执行13项验证。

| 准则 | 本次证据读法 |
|---|---|
| Q1 | 原20轮全量与快速标准10-24已完成；额外私有库元数据物理不变检查未满足记录继续保留 |
| Q2 | 本金候选源4839c14已有584 Rust/13新增及check/clippy/fmt；本轮纯文档未重跑；Py507/5skip来自原门禁 |
| Q3 | 原风控/保护/订单生命周期反向与代表性突变收据保留；不扩成全部组合证明 |
| Q4 | 规范名/wire/合法namespace、源路径已有修复；既有物理布局按决定保留 |
| E1 | 本次09:02服务/日志片段有据；不声称全日连续无故障 |
| E2 | 原降级/429/保护离线用例保留，当前无真实事件不勾实盘验收 |
| E3 | 原告警路径证据保留，本次没有真实Telegram收件/时延测试 |
| E4 | 最近单件发布与备份/守卫回滚有收据；本轮不执行回滚演练 |
| E5 | 既有换池收据保留，未来有仓换池仍按自然节点观察 |
| L1 | 原Rust/Python契约对账结果/容差保留，不推断所有市场场景一致 |
| L2 | 原52/52参数审计保留；本次运行与磁盘real SHA一致不替代逐参数实时核查 |
| L3 | 10-24独立用户空间release行为对照完成，共享WSL内核/非字节重现边界保留 |
| L4 | 首笔/足量真实成交滑点待观察，旧20笔不凑新版本样本 |

## 验证、未做与收工

本轮验证限Git祖先/差分、文件摘要、静态路由与调用入口、JSON/Markdown/相对链接与代码围栏；证据清单和摘要见[索引](ENGINEERING_CLOSEOUT_20261025/index.json)。未跑代码测试或全量门禁，未新读生产数据库/凭据、未部署/重启/下单/转账/开Gate，未改任何规则文件或业务逻辑。主工作区既有`.claude/settings.json`与`CLAUDE.md`删除保持，不纳入提交；其他人的worktree不注销、不删除。

当前文档候选准备完成后只请求一次合入批准；本轮不接着制造新的收尾工单。下一阶段可从第一批面板适配开始。
