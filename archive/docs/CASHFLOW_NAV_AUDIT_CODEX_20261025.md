# 本金流水与资金流中性风控核查（codex；2026-10-25）

## 结论与工作边界

本轮基线 `95f39852668cf3116d462e770344debab2c0d9b4`。按用户明确指令先将部署记录95f3985纯快进合main，随后独立分支核查。本轮只有文档及收据，不改业务代码/规则，不连接生产、不请求真实账户，不启用NAV或风控政策，不做转账/试单。main中用户原有CLAUDE.md与.claude/settings.json删除保留未动。

**现有基础可以保存本金观察，但不能证明本金归属及资金流前净值；NAV切换尚未具备证据条件。** 可独立推进的下一范围是本金候选的只读语义评估；这只补观测，不能标为资金流风控已修完。需要本金身份/最终性、估值时点和零权益政策三条闭包后，才实施核心风险切换。

部署已在上一任务完成：仅引用其04:05:42 UTC结果real5b25d037/PID2852486与资金785.76031/空仓；本轮没有新生产实时结论。项目记忆旧检查点m-20261024-c3adcd尚停留更早待发布状态，本轮以Git/已合执行收据为准。

## 源码调用闭包与当前行为

| 层 | 当前代码 | 核查结果 |
|---|---|---|
| 权益 | hl-client/client.rs:738 get_equity | main user_state + spot USDC权益，保留equity_trusted；缓存5秒，HlEquity.updated_at为取数时本地时间，不是链上资金流前估值版本；缓存可跨真实资金流。该入口未逐笔绑定collector的账户模式证据。 |
| 流水传输 | client.rs:2044 read_account_evidence，LedgerScope.supported | 非资金费与其他证据先查userAbstraction，只支持unifiedAccount；共享HTTP预算与429、固定窗口/重叠翻页；HTTP成功不自动意味着财务最终完成。 |
| 原始解释 | models.rs:384 LedgerRecord::parse | NonFunding所有delta先标UnclassifiedDelta，event_id=None并标UnprovenIdentity；保留raw而不是根据余额推本金。通用amount只试读delta.usdc，不能用它直接核定spotTransfer币种/本金方向或提现fee。 |
| 持久化 | db.rs:276、360/395/423 | batch raw/收据与采集观察进度落盘；财务检查点须cursor_eligible且无身份冲突；采集observed_through可以推进，不表示本金可消费。 |
| 风控输入 | engine.rs:1218、1439；breaker.rs:312 | 信任的原始账户equity参与账本和check_and_update；capital影子键也是账户权益镜像，不是已核实本金份额。没有principal输入或NAV时代。 |
| 回撤/日损 | breaker.rs:388、455、469 | 峰值用原始权益抬升，回撤与日损以原始权益算；没有扣除外部本金流。可信UTC新日首次取数建立日初锚点，不应冒称精确00:00市场估值。 |
| 清零/重入金 | breaker.rs:249、351；engine.rs:829 | 连续3个可信非正权益周期进入既有FRESH-START，清峰值/连亏/kill和日初锚点；不可信零值保持基准并拦新仓。未来资本撤出状态不能不经批准就复用此清闩锁语义。 |

源码指纹已录inventory.json；不把历史行号直接当当前事实。风险输入/峰值/日损关系为本轮静态核实；历史1000→1200→1000触发回撤的旧私有探针见[此前外部状态审计](EXTERNAL_STATE_AUDIT_CODEX_20261021.md)，本轮没有重跑这个特定资金序列。

## 本地既有证据的实际覆盖

只读打开已授权部署的collector-post.db，mode=ro&immutable=1；SHA256 `057bc490bf8ebc0e1424e8650d427510fc1fee3b673892ac55f6776bc8dcca0c`，核查前后相同。最新账本2026-10-25 04:04:46 UTC/785.76031/0仓。

- Fill批次148、Funding147、NonFunding147，共442；account_evidence_events为0。
- NonFunding实际147页raw均为空数组，归一化records总数0；没有非空本金事件可验，不能推定账户一生无充值、无提现或全部历史覆盖完整。
- shadow_state未见nav_、peak_nav、day_start_nav或cashflow_键；与当前源码未接资金流政策一致。无键仅是此副本的事实，不证明其他版本/系统没有实现。
- 不为凑证据读取凭据、查询账户、转账或新取生产副本。

## 协议核对与候选分类

本轮在线核对官方公开文档：

1. [Info账户与模式说明](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)列出真实账户地址语义及userAbstraction模式；地址/模式需属于本次风险scope。
2. [永续账户摘要](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals)要求统一账户/组合保证金场景以spot余额取交易账户余额；这不是所有资产/历史时点已正确估值的证明。
3. [官方流水类型](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions)列出deposit、withdraw、地址间转移、spot/perp划转、vault、奖励等不同形态。该页是WS类型，**不能直接认定REST全部字段类型/正负约定相同**；真实REST非空夹具、金额与fee语义和稳定子事件身份仍缺。不得把WS数字字段与当前REST十进制字符串解析的差异直接宣布为生产bug。

| delta类别 | 当前单账户风险边界下的候选语义 | 升格前必需证据 |
|---|---|---|
| deposit | 可能的外部本金增加 | 该真实账户入账及USDC字段/方向、稳定事件身份、确认时点；非仅有hash |
| withdraw | 可能的外部本金减少 | 账户扣款时点、usdc是申请/净到账/总扣款的哪一个、fee是否已含；本金与费用分开 |
| internalTransfer/subAccountTransfer | 按user/destination判断穿越本账户边界 | “internal”名称不代表本账户内部中性；同所有人不同账户也不能自动合并；需要方向与两端边界 |
| accountClassTransfer | 同账户统一估值下可能为中性划转 | spot/perp真实同估值边界、模式未变、不重复计USDC；模式不明不能先置0 |
| spotTransfer | 按账户端点与token判定，非USDC待估值 | token/amount/usdcValue不能直接当USDC本金；未知换算仍Unknown |
| vaultCreate/Deposit/Withdraw/Distribution/Commission | 可能混有本金、收益、成本 | vault是否纳入风险估值、请求额/实收/结算费用/收益归属；不一概本金 |
| liquidation/rewardsClaim/spotGenesis/新类型 | 默认非本金或语义未知 | 清算属于损益/损失，不可用出金名义中性化；奖励等不自动当充值抹去收益 |

上述均为评估规则建议，未新增生产分类器。相同hash/同毫秒/同payload可能含合法多笔事件；不以去重方便取代交易所身份保证。匹配两个地址也不解决子事件最终性。

## 已确认能力缺口、触发条件与处置边界

### CF-01：非零外部本金流改变现行原始权益风险比例（P1，条件触发）

- 触发：在风险时代内实际入金/部分出金，且旧峰值/日初锚点仍使用原始equity。
- 影响：当前仓内代码及上一部署业务同源；入金可能掩盖同期策略亏损或抬高名义峰值，出金可能触发原始权益回撤/日损。不是本轮证实已发生的生产损失；现有真实非空事件未验。
- 测试缺口：现有可信性/日初/重启测试没有“已证明外部本金事件+原始权益+NAV状态”的运行入口，不能测出未实现的中性化能力。
- 最小最终修复闭包：账户证据与估值绑定、幂等本金账本、engine实际风险输入、breaker NAV状态及迁移；仅改日损分子或余额差无法闭环。核心文件/政策另批，不能现在把流水usdc接breaker。
- 最终验收：真实入口分别覆盖纯充值/纯出金比例不变、同期交易亏损仍可触阈值、重复/迟到/冲突不重复增减份额、恢复与原kill/连亏不被重置；缺证据必须明确拒绝NAV资格，原有下单资金约束继续使用实际权益。

### CF-02：本金流前估值与账户身份没有可证明的同一版本（P1，启用NAV的阻断）

- 流水time、HTTP采集时间、equity.updated_at、equity表写入时间是不同时间；5秒缓存和分步HTTP请求不能证明流前/流后。
- 同一段起终权益和净本金流，不足以确定“先损益后入金”或“先入金后损益”的流前NAV；两条路径会改变份额。不能用最近心跳、线性插值或“总余额差”补造。
- 最小补证：明确可核实的账本顺序/估值版本与覆盖，以及支持的单账户USDC边界；若外部接口无法给出，则保持观察候选、不开NAV风险开关。

### CF-03：全额出金与旧FRESH-START语义需要显式选择（政策阻断）

- 当前源码和本轮实际测试均确认连续可信零权益会清理旧闩锁；未来“资本撤出但保留停机/连亏历史”属于新政策，不能同时声称完全沿用旧零权益语义。
- 建议新NAV时代显式区分CapitalWithdrawn、UnknownValuation、Active；全额出金不是普通0净值交易，也不能除零、生成负份额或自动untrip。重入金是否开新时代由用户批准的迁移规则决定。
- 不改当前FRESH-START；实现未来NAV前单独确定该政策。测试须同时保留旧时代既有行为与新NAV时代边界，不能删原测试求通过。

## 份额净值与迁移约束（待批准，不是实现）

对于已核实的本金C、流前可信NAV与份额Q，使用 `Q_new=Q+C/NAV_before_flow`，同一时点以 `NAV_after=E_after/Q_new` 核对纯本金中性；费用仍属于经济成本，不作为本金中性化或再次扣减账户权益。

迁移必须保留当时旧回撤与日损比例：在可信同scope E0>0时，可设Q0=E0、NAV0=1、peak_NAV=旧peak/E0、day_start_NAV=旧day_start/E0。旧键、原kill/停机时间/连亏保留，新状态及迁移标识/已消费事件一次性原子提交；重启不得第二次初始化。此建议只保留当时原始比例，不能还原此前未证实本金流的真实历史NAV。

- 相同支持账户/模式与USDC估值边界才可累计；当前策略资本预算继续按实际账户约束，不因NAV数字另给一份钱。
- 迟到本金或更正不能自动改写旧风险决定、事后解除熔断或追认已开订单合法。若是否暂停新仓有需求，须独立定义保护政策；本轮不新增冻结。
- 全额赎回/零或负估值、UTC日切、既有停机、迁移中断、DB锁/磁盘错误、缓存跨流、同毫秒多事件/模式切换/不同账户/不明币种都要真实入口验收。

## 下一批最小可独立实施范围（待确认）

建议先用 **models.rs、db.rs、account_collector.rs 三个业务文件**完成“本金候选只读语义评估”，正式测试放原文件test模块：

- models：基于原始NonFunding类型和scope给出类型化候选、方向证据/币种证据及明确缺口；未证明身份/fee/估值时点仍不能变VerifiedPrincipal，不改既有LedgerBatch.cursor_eligible或金额容错。
- db：从现有原始批次与当前scope读同一快照核对摘要/范围/窗口，输出评估；不新建数据库/服务，不回填旧事件，不写份额/旧交易/风控，不把重复观察相加成已消费本金。
- collector：复用既有采集后的摘要显示类别和阻断原因，不新增HTTP、不抬预算、不改5分钟节拍；失败仅显式不可核查，不遮蔽原采集异常。
- 验收：同名不同账户、转移两端、USDC/非USDC、原样重观测、同hash多事件、模式切换、空/损坏/冲突、withdraw本金/fee未知、vault/清算/奖励不误归本金；输出必须区分“候选”和“可消费”。

停止条件：已能解释观察到的流水、暴露每项证据缺口即结束，不假装NAV已接好。真正NAV切换另出以实际证据为前置的核心实现闭包与政策确认；如果用户不需要候选观测，可先仅保留本报告，等待真实证据，避免做重复包装。

## 本轮验证与交付

- 已检查测试副作用：models纯解析；client所选真实HTTP为本地mock；collector为私有SQLite；breaker为内存SQLite/None告警，未使用生产或真实账户。环境不转发凭据，临时目录位于worktree scratch。
- 新跑已有定向：hl-client `ledger_` **9 passed**，collector本金/模式 **1 passed**，不可信零值 **1 passed**，日初重启 **1 passed**，FRESH-START/重入金 **1 passed**；共13项通过/0失败/0忽略。另一个集成测试文件因筛选为0不计覆盖。
- 初次两条过严名称筛选分别0测试，日志保留且不计通过覆盖；修正筛选后实跑9+1。不是改业务/断言测到绿。
- 本轮只文档/JSON/收据；不跑全量门禁、不改源码、不安装、不启动新平台或模型。静态部分与实际测试、历史探针、生产旧快照均分开列明。
- [证据索引](CASHFLOW_NAV_20261025/index.json)与[原始收据包](CASHFLOW_NAV_20261025/audit-receipts.tar.gz)包含固定源指纹、已存在副本的去账户化清单、实跑命令/退出码/完整日志。
