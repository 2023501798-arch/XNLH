# 真实手续费侧账与订单归属实现

codex；2026-10-24 UTC。五业务文件实现已冻结于 `af5fd313a515df477a26803a83629ffaa8c721cb`，本地整包验证通过，最终全量门禁待执行；未合入或部署。早期四文件草稿与全部失败证据保留于同名JSON。

## 范围与行为

- 五业务文件：main、account_collector、新cost_attribution、db、engine；依赖、模型、风险参数未修改。
- main把已有只读账户scope传给引擎。确认响应与既有订单查询提供oid，在原成交事务/事件内保存scope、oid、trade_id、确定性cloid、wire标的、持仓方向和开平类型；无新增HTTP。干跑、无scope、oid=0或身份不符不生成归属。
- 普通开仓与Filled/Cancelled/Open恢复分支接线；Unknown没有确认oid时不猜。先有成交、后确认oid时，同一原事务追加幂等entry_order_confirmed，不伪造增量或覆盖旧事件。主动多空平仓及既有减仓事务携带归属；不能证明的外部/历史退出保持未分配。
- 后台只归因唯一可证USDC手续费；支持官方不保证cloid的成交流水。按scope/完整wire/方向/oid/trade_id核对，原始cloid存在却矛盾、同cloid多oid、跨生命周期或跨账户均拒绝。builderFee不重复相加，负返佣保留。
- 部分退出按真实数量分摊开仓费并保留余费，tid跨生命周期唯一消费；head是当前结论，revision是不可加总历史审计，claim是保留的归属墓碑。迟到/冲突可追加修订或撤下当前可信结论，不改旧trade/权益/连亏或模型。
- 资金费继续未分配；FeesOnly不是全成本或最终净PnL证明。本批不切换旧盈亏、资金预算与风险输入。

## 有界与失败行为

每任务128批次、2048输入记录、8MiB上下文、256生命周期上下文行；超限仍未分配，没有超大生命周期分片实现。首次发现近24h生命周期，已登记任务继续重查；不自动覆盖全历史。证明全平后重查窗口止于该生命周期。

原始证据与侧账分别提交；源版本/CAS冲突、锁竞争或侧账失败不推进消费、不停止三源采集。仍共享SQLite/CPU/磁盘，不承诺零I/O竞争。归属新增字段与原成交落盘同事务；普通退出沿用原有事件写入路径，丢失事件仍为未知，未借本批重构退出记账。

## 定向与整包验证

- 无cloid官方形态正例与无独立绑定反例；错误账户/网络/标的命名空间/方向/oid/cloid/trade_id、重复归属反例；部分/全平、负费用、缺覆盖和未知成本守恒。
- 真实evaluate_entries与OPEN01查询恢复→原事务/事件→关闭并重开SQLite→真实LedgerBatch→侧账；直接成交、Filled、Cancelled部分成交、Open部分成交、Unknown迟到确认五路径，止损保持武装。
- 真实多空evaluate_exits→退出归属→无cloid成交流水→手续费分配，原trades的pnl/fee_total前后不变；事务注入失败全回滚，重放不重复消费。
- 冻结业务源码：客户端48＋类型3＋引擎291＝342通过、0跳过；workspace check、生产两包clippy -D warnings、fmt通过；契约ERROR0/WARN32，未新增豁免；release real/ops/backtest-cli构建通过。
- 本轮codex自审C-01..C-10，无子Agent，不声称独立审阅。整包期间仅TASK_BOARD状态文字未提交，五业务文件均与冻结commit一致；最终门禁将基于干净提交执行。
- 本轮新测试初始漏字段/窗口clone编译失败及周末夹具被休市门禁拦截均保留原日志，修正测试输入后通过。此前C-05/代理环境失败与退出码命令问题也保留，不覆写历史失败记录。旧包装器曾按HHMMSS选择前一天收据；最终报告按UTC日期选取真实本轮收据，不使用那段误选汇总作证。

## 协议与后续

[官方Info接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)示例提供oid/tid但未保证cloid；[官方WS类型](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions)区分WsFill与订单结构。本实现不将额外夹具字段当协议保证。

最终全量结果和产物身份待追加。私有验证库来自上一采集批次保存快照，没有写原始本地或生产库；不存在真实生产持仓/迟到费用验收。本候选承接部署932f908与规划4ebb2ac，旧分支不重复合。没有连接生产、取新生产副本、合main、部署、发送真实消息或试单。
