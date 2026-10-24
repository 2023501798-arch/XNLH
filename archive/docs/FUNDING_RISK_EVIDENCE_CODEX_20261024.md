# 资金费、连亏与资金流：证据核查（codex；2026-10-24 UTC）

## 本轮性质与身份

user让反重力整理任务2/3/4材料后明确“开始吧”。本轮落实证据核查与可执行设计，不推定已批准风险政策切换。

远程基点2ee12b57089eea23a1410c1a130457a9860301f4；统一后继候选承接本人已验Doctor修复9b638851cb2390757d2ced7d6a19a4c6cfc7e17e（仍待用户合入，旧分支不重复合）。本轮新增差分只为文档/收据，Rust与Go业务代码不再修改，没有查询真实账户或连接生产、读取生产库/凭据、转账、试单、部署。

## 已核实结论

| 层次 | 实际代码/契约 | 能证明什么 | 不能证明什么 |
|---|---|---|---|
| 原始资金费 | hl-client/models.rs LedgerRecord::parse保留hash/time/完整coin、原始有符号金额；event_id=None、UnprovenIdentity | 有该次来源响应的观察 | hash或自造复合键是稳定子事件ID；真实重复与重放可区分 |
| 查询调度 | account_collector.rs CollectionState与db.rs commit_collection_attempt | next_start_ms/observed_through_ms可随已遍历窗口推进；HTTP失败另留重试任务 | 观察进度是财务覆盖或最终结算 |
| 可靠证据覆盖 | account_evidence_checkpoints.query_end_ms/needs_revalidation | 非空身份未知不推进覆盖；完整、满足连通/重核条件且未与既有证据冲突的有限空窗可推进查询覆盖 | 全部历史没有费用；窗口以后不会更正 |
| 费用读取 | cost_attribution.rs CostEvidenceRead | 当前FeesOnly/Unallocated按head版本绑定；FundingEvidence::NotAttributed、SettlementEvidence::Unproven、risk_use Ineligible | 手续费可证就意味着全成本、资金费或风险输入可用 |
| 风险现状 | engine.rs普通退出、commit_external_risk/外部/减仓路径及breaker.rs | 已确认价格/数量，配置费率估算手续费，资金费未分配；原账户权益保护仍工作 | 当前trade净额是全成本最终净收益 |

身份、归属、查询覆盖、财务最终性是四个不同条件。原始批次摘要只能定位一份观察，不授予金融身份。保留未知不是采集整体卡死，也不能为了推进完成标记而合并未知重复。

## 官方材料核对

- [官方Funding说明](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding)：小时支付、影响账户余额；结算金额依据期末持仓数量、预言机价格、费率。因此不能把“费率的时间平均”混为“账户持仓时间积分”，也不能按持有分钟分摊账单就称精确归属。
- [官方永续Info接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals)：userFunding/userNonFundingLedgerUpdates与包含端点的毫秒窗口；示例有hash/time、coin/usdc/szi/fundingRate，nSamples可为null。示例字段本身未建立稳定子事件唯一性或更正终止保证；不能把时间取整到小时后自封稳定ID。
- 本次在上述公开说明和SDK入口核查中没有建立所需保证；不是断言交易所所有资料永远都没有。未请求真实账户接口，未证明生产非空事件出现或其实际形态。

## 对反重力材料的校准

1. “所有Funding批次cursor恒false”过宽：非空身份未知与有限完整空窗不同；调度观察进度与可靠证据检查点不同。
2. “多次加减仓必然数学不可分配”过强：若稳定事件身份与结算瞬间唯一持仓归属/数量有证据，可分配到该生命周期；同小时较早已平掉的生命周期不应凭持仓时长分走期末账单。多模型净仓、部分退出后分配及区间聚合另需明确规则。
3. “迟到更正只能审计、绝不影响以后风险”不是既定实施政策。历史决策与订单不能被事后改写；当前或以后是否因新的可靠成本证据限制开仓，是另外一个待批准的决定。不自动untrip与永不增加保护不是同义词。
4. 连亏统计粒度不能默认是一笔完整生命周期：普通路径的record_trade_result位于is_partial清理判断之前，部分平仓也会记录结果；外部/减仓另有事务与重放约束。改变粒度会改变6次阈值的含义，必须单独确认。
5. FEE_TAKER实值0.000086（万0.86）。资金费旧字段0是未分配兼容口径，不是资金费很小或真实为零的证据。
6. 充值后已触发的熔断不会立刻解除；仍处于Tripped且冷却未过时check返回false。充值掩盖的是尚未被检查确认的损失比例，或未经正确资金流调整的后续基准。提现误触及资金流扭曲基准确有设计依据，但没有本轮生产事件证明。
7. “分母增大所以过早熔断”推理不成立：同一金额损失除以更大分母，比例反而更小。应描述为外部本金改变风险基准，而不预设偏差方向。
8. NAV方案须保留迁移前已存在的回撤/日损、kill和连亏；只加Q/NAV四键不能构成完整方案。get_equity现用统一账户spot USDC total及可信性守卫，不能改为把spot和各DEX账面余额直接相加。

## 定向复核及原始收据

使用既有真实测试，没有新增/改写测试断言或自写替代算法；空HOME、固定工具链、cargo --offline --locked、独立user/network namespace。修正后的namespace只启用私有lo支持本地HTTP fixture，无外部路由；SQLite仅内存/临时文件。

| 真实测试过滤器 | 结果 | 核查范围 |
|---|---|---|
| hl-client ledger_ | 9通过，0忽略 | 真实金额/身份解析及本地HTTP分页、429、缺模式/后端、funding/nonfunding契约 |
| xnlh-real collector_unknown_funding_moves_observation_not_evidence | 1通过 | 非空资金费未知仍推进观察，可靠检查点不授予覆盖 |
| xnlh-real collector_nonfunding_and_mode_changes_never_grant_financial_coverage | 1通过 | 资金流未知分类与账户模式变化不洗成可靠财务覆盖 |
| xnlh-real cost_trust_ | 8通过 | 真实SQLite/head投影、读快照、版本/坏证据、零费/返佣、资金费/风险不可用 |

四次子进程真实退出码均0；现有serde/HTTP/SQLite入口贯通，证明这些夹具与当前实现，不证明外部唯一身份契约。

首次过严隔离连私有lo也未启用：4模型测试通过、5个127.0.0.1 HTTP fixture连接失败，进程101。原失败日志/收据保留；只修运行环境后重跑，未改代码迁就。不能把环境失败列为业务漏洞，也不能藏掉失败。

[机器收据与摘要](FUNDING_RISK_EVIDENCE_20261024/SHA256.json)包含失败/重跑、准确命令、工具链路径、源文件摘要和官方来源索引。日志gzip无损存储；JSON中的log_sha256为解压原文SHA，不修改原输出。Go Doctor业务候选的固定204cdf5全量13/13/直接0沿用既有完整收据，本轮增量纯文档不重跑全量。

## 任务2的停止条件与后续取证清单

本次证据核查已完成；资金费归属/最终性功能仍未完成。进入实现须分别补齐：

- 事件身份：来源官方契约/可验证原始事件索引，说明同账户、同DEX币种、同毫秒、同hash合法多条及重放如何区分；没有这个证据，不能给资金费增加可消费event_id。
- 时间与数量：支付时点含义、szi语义、是否区间聚合、同毫秒成交/资金费先后；与本地持仓生命周期/方向/数量可核对。无法唯一定位时仍未分配。
- 最终性：哪些来源修订可以追加、覆盖窗口含义、是否存在权威更正终止信号；固定等待60秒/24小时、连续空响应不算结算保证。
- 消费守恒：多源/多页/重启不重复扣款，部分平仓已消费与剩余份额可追溯；正负资金费、同名不同DEX、未知币种、丢页/429都保留真实状态。

补证可以来自进一步公开权威契约或以后有授权的真实事件副本；不要求现在转账/开仓造样本。本轮没有发现足以把以上缺口改成“已证明”的新外部依据。

下一步建议及政策选择见[三项共同实施草案](FUNDING_RISK_POLICY_OPTIONS_CODEX_20261024.md)。不是批准任一政策或要求立即修改核心代码。
