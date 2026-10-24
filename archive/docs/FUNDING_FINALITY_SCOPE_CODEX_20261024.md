# 资金费与成本可信性：核查和下一批范围

codex；2026-10-24 UTC；基线main b361abe9f8c8157d399124cd6cbf856f8d7ee1fc。user明确合入发布记录并开启下一项；本项完成真实源码与官方资料核查、禁网真实解析探针及有范围实施建议。业务代码零修改，本轮没有连接生产、查询真实账户、读新生产库或修改风险政策。

## 结论

手续费侧账已上线，旧归档缺列阻塞已解除。迟到手续费、冲突撤回、份额守恒和重启幂等已有实现及同源通过记录，不另造修复工单。当前缺的是可供后续消费者使用的成本可信性边界，以及资金费身份/持仓归属/结算最终性的外部证据。不能为了减少待办，把观察金额升格为已结算交易成本。

下一批建议只改cost_attribution.rs与db.rs，增加强类型、只读的成本可信性投影并由现有成本摘要消费，避免新增无人使用的接口。它只回答“这个费用结论能证明什么”，不把资金费配给持仓、不据此改变trades或连亏。此为准备接入和防止未来误用的能力补件，不是新确认的紧迫生产资损漏洞。

## 实际链路与已有能力

| 位置 | 本轮实际核对 | 结论边界 |
|---|---|---|
| hl-client/models.rs LedgerRecord::parse / LedgerBatch::from_pages | Funding保留hash/time/raw和有符号usdc，event_id为None并记UnprovenIdentity；非空重复行不折叠；完整有限空窗可cursor_eligible | QueryComplete仅查询遍历；cursor不是财务最终性。不能把hash或raw摘要自行提升稳定金融ID。 |
| db.rs store_account_evidence_in_tx/prepare_cost_work | 原始批次和已确认tid事件分开；成本读取FillFees，不读Funding做分配；旧表缺原时间保持未知 | 当前手续费证据不能证明全部成本完整，旧六列归档不能补造原事件时刻。 |
| cost_attribution.rs FeeConclusion/evaluate | 仅Unallocated与FeesOnly，保留through_ms、部分费用和claims | FeesOnly是手续费侧账，不是net PnL或settled。 |
| db.rs commit_cost_work | 输入摘要/版本、claims与revision原子提交；证据冲突撤回当前结论但保留历史 | revision是审计序号，不是结算证明。60秒安全滞后不是官方更正终止保证。 |
| account_collector.rs run_worker_with_interval | 现有三源后台轮转、每次原始提交后处理一项成本 | 无需新建服务/平台或HTTP；本批不改采集频率/预算。 |
| quant-core/ledger.rs LiveTradeRecord及旧风险消费者 | 旧fee_total/funding_paid/盈亏未改，权益已反映交易所成本影响 | 侧账费用不能再从账户权益扣一次，未来连亏/现金流净值切换须另批。 |

## 官方资料核对及未证明事项

[官方永续信息接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals)列出userFunding的hash/time以及delta.coin、szi、usdc、fundingRate、nSamples，HIP-3示例保留完整DEX前缀；起止时间为包含端点。[官方Info说明](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)说明时间分页与真实账户地址语义。

在本轮核对页面中未找到“hash或自造复合键保证子事件唯一”“经过固定分钟后不可更正”的明确保证。这里是证据未建立，不宣称交易所全部资料永远不存在相关保证。首次空响应、重复多次响应或等待60秒/24小时，均不能凭本轮证据升级为财务最终结算。未来若要正式分配funding，须补可追溯的唯一身份契约和生命周期数量时序证据，不能仅按标的+小时窗口猜配。

## 本轮真实解析验证

探针直接#[path]包含当前models.rs，复用当前依赖rlib；使用真实LedgerBatch::from_pages和validate，禁网运行，不复刻解析表达式，不查询生产。源码、构建/运行命令、输出和警告完整归档在同名JSON；独立链接整个models会有unused-code警告，不冒称生产clippy结果。

- 单条资金费：查询完整，但UnprovenIdentity、cursor不可推进。
- 同hash相同两条、同hash不同DEX两条：均保留原条数，不误合并；仍不授予金融身份。
- 正负资金费：保留有符号原始金额，不按绝对值凑总费用。
- 有限完整空窗：可推进这段查询游标，但不推断无限历史零成本或不可再更正。
- 缺金额：MissingCost及身份未知；未来事件或NaN金额：Incomplete；均不变零成本。
- 同窗口稍后返回金额改变：两个原始观察均保留、未获得稳定ID；不能靠载荷摘要选择某个值为最终真值。

已有SQLite迟到平仓追加revision、冲突撤回留claims、25h后已登记关闭任务继续复核、重启幂等与并发数据版本变化拒绝提交等正式通过记录，本轮核对原始日志SHA并复用。当前quant-rs与受测06c8080零差异，不重复跑全量或同一整包。该复用不证明新资金费分配已实现。

## 下一批两文件可执行范围（建议，尚未实施）

1. **cost_attribution.rs**：补强类型可信性投影，明确区分缺失/不可读证据、当前手续费证据、资金费未归属、结算最终性未建立；不新增“完整”或“已结算”的默认真值。沿用现有FeeConclusion和历史载荷兼容，不能让旧FeesOnly自动成为全成本可信。正常零手续费/负返佣保留，不把未知填0。
2. **db.rs**：在现有成本读取/摘要边界消费投影，绑定实际head的scope/lifecycle/revision/input_digest，按同一读取快照返回；不存在成本表/head返回明确缺失，损坏或未知版本返回明确不可验证，不能为只读查询建表。现有cost_summary复用结构化判定，业务FeeConclusion和原子提交/claims消费语义保持。

不新增表/列、接口平台、服务、HTTP、依赖；不改engine.rs、main.rs、client/models、采集调度、原trades/equity/shadow、风控或模型。若真实闭包要求超出两文件，先停在具体证据上报范围，不默默扩大。

### 正式验收要求

- 私有真实SQLite和现有成本评估入口贯通验证：无库表/head、正常旧FeesOnly载荷、真实零值/返佣、Unallocated、坏JSON/未知状态、scope与生命周期隔离。
- 查询前后原库SHA/表列表及原交易/风控数据不变，缺失查询不创建数据库/表。
- 追加revision和旧head冲突撤回后可信性随当前head变化，不能把缓存旧结论留作“可信”；读取期间并发提交不能拼接不同版本元数据与结果。
- 资金费同hash同毫秒重复、正负/缺失/非有限、DEX命名空间始终不因手续费已核而获得“已结算”。
- 旧JSON兼容、实际cost_summary消费新类型，无测试自写替代算法；局部验证后含代码合main仍执行固定业务SHA全量，并取得合入批准。生产发布独立批准。

## 后续顺序和结束条件

1. 两文件可信性投影可本地实施，结束于类型/真实只读入口/回归与固定源码验证通过，不计为funding已分配。
2. Funding精确归属保持证据缺口：身份契约、持仓数量时序、同毫秒顺序及范围明确后才开分配；本轮不靠私造事件ID绕过。
3. 净PnL连亏消费、迟到更正如何影响已执行风险状态、现金流份额净值政策各须具体批准；不从这份文档推导自动重置峰值、连亏或解熔断。

本项报告只说明核查与范围已经准备好；两文件代码尚未修改，资金费和EF-03/04总项不勾完成。生产事实引用前次发布收据，未进行本轮实时健康核验。文档按链接/围栏/空白验证，不跑文档全量门禁。
