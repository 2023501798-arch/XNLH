# 资金费身份与归属：闭环条件和停止线（codex）

任务日2026-10-25（北京时间）；取证截至UTC 2026-10-24 16:50:44。基点699001f0d87e188861b86360a53fedaaf6d71263。

## 结论与增量

本轮完成公开权威契约、现役调用闭包和既有副本的核查，**没有证明足以授予Funding稳定身份、生命周期归属和结算最终性的条件**。资金费功能仍未完成，不因本审计完成而勾选。没有新增已证实的运行缺陷需要修改策略或生产，也没有本轮生产连接、真实账户接口、库读取/写入、凭据或部署。

区别于前轮：本轮补齐SDK是否提供身份、累计资金费快照替代方案、节点区块输出路线、同毫秒归属反例、已有非空样本是否存在，以及精确后继验收规范。前轮正确的fail-closed实现与真实测试不重做。

## 已有证据实际能证明什么

| 核查点 | 来源或代码 | 结果与限定 |
| --- | --- | --- |
| 支付口径 | 官方Funding说明 | 小时支付按期末持仓和oracle价格计算；不按本地持有时长分摊，也不使用mark猜账。不能仅据支付频率推出API每行唯一和永不更正。 |
| REST资金费 | 官方Perpetuals与Info分页说明 | 样例包含hash、time、带DEX的coin及金额/数量/费率，起止毫秒包含边界；通用分页限制为500条或不同数据块。未找到子事件索引或该接口hash唯一性范围的明确保证。完整遍历请求窗口不是全部历史可得。 |
| 官方Python SDK | info.py user_funding_history | 直接返回post响应，未增加可验证子事件ID、排序序号、块高或更正终止信号。SDK帮助函数不是身份保证；其宽泛返回说明不作为响应字段规范。 |
| 持仓累计快照 | clearinghouseState样例cumFunding | allTime/sinceOpen/sinceChange是累计快照字段。文档未在本轮给出其与本地trade_id的重启/同毫秒换仓边界和完整修订链契约；当前持仓消失后，也不能从现时快照恢复旧生命周期。不能直接替代逐笔事件或重复扣账户净值。 |
| 链上顺序与REST | 官方HyperCore overview/API servers | 链上有一致交易顺序，API服务维护节点状态。这不等于REST资金费行携带可重建跨源先后的证明，也不等于所有历史API索引永不修订。链上最终性与账本索引完整性应分开。 |
| 更强取证路线 | 官方node README和L1 schema | misc事件包含资金费类别，node支持带block_number/events的输出。可作为索取现成脱敏片段的路线；列表偏移是否可跨节点/版本稳定、账户归属映射及块内资金费/成交顺序仍需证明，不能现在就自造链上ID。未搭节点或增加服务/供应商。 |

官方资料未在这轮明确说明的事项，记为“本轮未证明”，不是声称交易所没有该能力。

## 本地既有副本核对

输入是反重力先前已下载的post backup；锚点2026-10-24 15:35:22 UTC，SHA256 `dcb97dd247bc48fdcfe737802eb106d166ed2bfae8a6c9a09f4d5443875ff7c5`。不是新取得的生产快照。

- 293个批次：userFunding 98、userFillsByTime 98、userNonFundingLedgerUpdates 97；全部raw page.body实际为[]，并非只看解析records计数猜空。
- account_evidence_events为0行，三个检查点只代表已有有限窗口；不能据此推断历史资金费总额为0，或验证真实非空事件的唯一性。
- 读前后源文件摘要一致；不导出账户地址及私有raw payload。[机器核查](FUNDING_IDENTITY_20261025/inventory.json)和[精确查询/解释](FUNDING_IDENTITY_20261025/REPRODUCTION.md)。

复用前轮19项真实模块/HTTP/SQLite定向证据：4份成功收据退出0及解压日志SHA匹配；初次失败101原日志亦匹配、保留。hl-client两文件、account_collector、cost_attribution与已验源无差分；db原资金费相关代码未改，仅新加风险审计尾部及Timelike import。不是本轮新跑19项或新验收生产非空成交，不重复全量门禁。映射已归档的initial-ledger.log时使用归档名，不能误拿原路径同名的成功ledger.log比较。

## 必须拒绝的替代推理

| 候选方法 | 为什么不足 | 本轮状态 |
| --- | --- | --- |
| 只用hash或hash+coin+time | 需明确其唯一性/重复/更正语义；散列存在本身不证明API行粒度。 | 不批准可消费event_id |
| 整行JSON摘要/页面行号 | 前者区分内容但不能区分相同事件重放与同内容多条；后者受页重叠、重新查询或更正影响。 | 仅可当观察定位，不得资金去重 |
| time取整小时后账户+coin | 会主动丢失毫秒；仍未证明每小时仅一条、无迟到更正。 | 不批准 |
| 仅按szi或持有区间匹配trade_id | 相同数量不保证相同生命周期；按时长分配与期末支付口径不同。 | 不批准 |
| 连续空窗/等60秒或24小时 | 未找到该等待时长保证不再修订或历史无遗漏的依据。 | 不标最终结算 |
| cumFunding差值直接进净值/连亏 | 累计快照的重置、范围和延迟未证实，且资金费已反映到账户权益。 | 不重复扣权益、不切风险输入 |

同毫秒归属反例（静态可识别性推演，不计作真实交易所复现）：旧生命周期A与新生命周期B可同方向、同数量，在同一毫秒内先平后开。若资金费只见该毫秒与相同szi，缺少资金费和fills的共同顺序，支付在A平仓前还是B开仓后有两种与可见字段相容的解释。不能用本地字符串时间或“最近一次开仓”裁决。现有风险审计记录决定依据，不是交易所块内次序证明。

## 后继实现准入与验收矩阵

这是一份待实施规范，不是新测试通过清单。

| 必备条件 | 足够进入实现设计的证据 | 反向验收 |
| --- | --- | --- |
| 事件身份 | 权威说明唯一范围和更正/重复规则；或可验证块/事件定位且稳定性已核实 | 跨页重叠、重复抓取、重启不重复；同键不同内容冲突；同内容不同子事件不能吞掉 |
| 支付时点与数量 | 同账户/网络/完整DEX wire coin的支付时点、szi语义；共同交易顺序及完整持仓锚点 | 同毫秒平开、部分退出、人工单、手工/强平与缺锚点均不得误归属；多空数量核对 |
| 生命周期唯一所有权 | 原始fills的oid/cloid与已有持久化归属可核实；支付时点净持仓只属于确定生命周期 | 账户净仓包含其他模型或外部单时不强分配；同名不同DEX分开 |
| 覆盖与更正 | 请求/分页/保留期限、失败重试、更正关联与结算定义有证据 | 丢页/429/饱和/迟到新增撤回拒绝误标完整；经济修订追加且旧风险决定不重写 |
| 消费守恒 | 一次账户账单只归属一次、正负金额保留；部分平仓与剩余费用明确 | 零费不等于缺失、返还不取绝对值；退出分摊与已消费总额守恒；账户权益不再扣一次 |

没有最终性信号时，可讨论“有版本的暂记经济账”，但不能把它叫最终净盈亏或自动接入断路器；需要独立政策与实施范围。

## 最小外部补证清单

优先索取公开契约或既有事件脱敏样本，不要求开仓/转账造数据，不建设新平台：

1. userFunding.hash的唯一范围是什么？同账户同coin/time/hash能否出现多条？精确重复、重放、更正如何区分，是否存在稳定子索引？
2. time与szi对应何时？同毫秒fills与funding的先后如何可靠恢复，nSamples是否改变行的聚合粒度？
3. 历史保留和修订规则是什么？能否验证一个窗口已完整、某条账单被更正及更正链的终止？若用节点输出，提供带块上下文的资金费/成交同段样例及稳定定位说明。

本轮未向他人发送消息、未请求真实账户。未来收到新契约或非空样本再推进；只有空账户心跳或相同资料时不重复本轮泛扫。当前可以独立推进净PnL/连亏政策的选择与验收设计，但不默认改变公式/计数单位或阈值。

## 看板收尾

前序风险审计已合b5afa4e并发布real065c31b3，执行文档已合699001f；本轮仅校准当前工单行，旧过程段保留其历史含义。首笔自然平仓审计仍待观察。Go Doctor已合，已做本地构建验证，不冒称云端ops也已更新。

## 官方来源（本轮读取）

- [Funding](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/funding)
- [Perpetuals接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals)
- [Info分页](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)
- [官方SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/hyperliquid/info.py)
- [HyperCore顺序](https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/overview)
- [API服务器](https://hyperliquid.gitbook.io/hyperliquid-docs/hypercore/api-servers)
- [官方节点输出](https://github.com/hyperliquid-dex/node/blob/main/README.md)
- [L1字段](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/nodes/l1-data-schemas)
