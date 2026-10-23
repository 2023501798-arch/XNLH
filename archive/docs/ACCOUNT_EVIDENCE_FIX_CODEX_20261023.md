# 账户流水与真实成本证据基础（codex；2026-10-23）

## 交付范围

用户对[四文件方案](CASHFLOW_COST_POLICY_CODEX_20261023.md)回复“可以！”。基于最新远程main abbc64b创建隔离工作树；本候选统一承接此前自有的状态、研究环境、发布与设计文档，旧候选不重复合。

业务源码固定`dcdf5fd347daeb2b29bfc90018d2cd9e8e18c9ed`，只改models.rs、client.rs、broker.rs、db.rs。无新依赖、无Cargo.lock变化，不改engine/breaker/gate/config、信号、下单、旧成交解析与风控参数。测试放这四文件的原有或新增内部test模块。

这批完成的是可调用的只读证据接口和原子入库基础：未接运行引擎，不修改trade结果，不启用资金流中性净值，不认为EF-03/EF-04整体完成。

## 实现及调用关系

```text
Broker::get_account_evidence / HlClient::get_account_evidence
  -> 共享只读read_account_evidence（无签名密钥）
  -> userAbstraction + Funding / NonFunding / FillFees有限窗口
  -> LedgerBatch：原始响应、归一化记录、缺口、分页状态
  -> store_account_evidence_batch：重建验证原始证据
  -> 同一SQLite短事务：批次收据 + 稳定事件 + CAS检查点
  -> 关闭/重开 -> load_account_evidence_checkpoint -> 重叠续查
```

- **金额与来源**：LedgerAmount保留原始十进制文本，校验有符号、有限、未下溢；缺失不变0。保留feeToken及原始builderFee，不重复相加，不把非USDC费用折成美元；保留完整DEX名。新字段不进入旧HlFill或OrderFillSummary，不改变成交确认行为。
- **范围**：使用config中的真实账户，拒绝vault静默退到master；首批仅unifiedAccount。网络、来源origin、实际账户与模式共同隔离。其他/未知模式明确未知，未查询本金或将不同账户流水混合。
- **只读传输**：每请求8秒、每响应8MiB、最多5页；原端点各自500/2000分页边界、固定endTime、包含边界重叠、校验窗口/时序与稳定tid去重。429不重试本轮，并在HlClient层使用共享冷却。默认Broker不支持时返回错误，不是空成功。
- **覆盖分级**：QueryComplete只表示有限窗口遍历结束，绝非历史完整或结算最终。非资金费delta暂不推断本金和净额；资金费/非资金费流水的hash不作为已证实唯一事件身份，重复观察原样保留，阻止确认游标推进。
- **持久化**：显式store接口才建立3张account_evidence_*表，open_db未加入新表或采集调用。SHA256标识不可变批次；稳定成交事件按scope/source/tid保存，冲突保留观察、不覆盖；事务失败全部回滚，版本CAS拒绝过期写者。
- **迟到/矛盾**：后来的空响应不能抹去已见成交。重叠窗口损坏/缺项后保留历史高水位但标needs_revalidation，窄窗口成功不能清除；须覆盖原起点重新核对。重放旧批次只返回历史收据，不伪装一次新核查，调用方须重新读取当前检查点。

## 验证与证据边界

- 原有功能没有本能力入口，本轮新增正式反向用例，不声称在旧实现上复现一个不存在的接口。金额、缺字段、非法/非有限值、负返佣、多币种、源隔离、未知类型、冲突、缺页、同毫秒饱和、页数上限和篡改元数据均经真实生产解析函数验证。
- HTTP用例调用真实客户端/只读传输，不复刻被测聚合逻辑；真实本地HTTP→解析→SQLite→关闭/重开整条链通过。真实双连接锁竞争、CAS旧写者、SQLite触发器注入写失败验证无部分提交；原trade/peak记录保持原值。
- 最终Rust回归禁外网，只放行该网络命名空间的loopback：hl-client 45、原类型接口3、xnlh-real 253通过，0跳过。共16项新增test函数，其中不少含参数矩阵；不把子场景冒充更多独立测试。
- workspace check、生产hl-client/xnlh-real clippy、fmt和契约审计通过。契约ERROR 0/WARN22；新增时间告警来自收集时间与未来校验，不用于订单身份。未增加契约豁免或放宽断言。
- 额外all-targets clippy尝试遇15条未改旧测试文件的lint，退出1，不列为通过；位于engine.rs、position_protection_tests.rs、open_lifecycle_audit_tests.rs、external_close_evidence_tests.rs。本轮不顺手修改；生产目标clippy另行通过，不将两者混称。

### 保留的失败与纠正

1. 初期真实HTTP用例暴露旧fixture只读取一次TCP的问题：改为按Content-Length收完整请求，不再将坏/半包JSON兜底为空对象。原业务解析与旧断言不改。
2. 首次禁网全包回归的本地请求被宿主代理转发，14项连接失败。保留原日志；只在验证进程清理代理环境后，原用例与新增用例一同通过，未修改生产代理配置。
3. 首轮全量12/13、数字退出1，唯一失败为本地验证行情7.9天过期；其余504 Python用例与对账通过。原日志/收据不覆盖。只刷新私有hyperliquid副本的官方公开行情，保留原alpha及源三库摘要；当前未收盘小时不入库，无伪造日期/行情或断言变更。

## 官方协议参考

- [信息接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)：实际账户地址、分页及成交费用字段约定。
- [资金费/非资金费接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals)：窗口包含端点，资金费记录的字段约定。

测试数据合成，未向交易所发账户查询、未读取签名凭据。唯一真实外网调用是验证副本的公开行情刷新，不是生产访问。

## 保留工作

- 本批无运行期自动采集、成本生命周期分配、换算、成本修订消费或连亏口径切换，资金费/非资金费流水身份和本金语义还需后继验证。
- 只有有限查询游标，无历史保留/迟到结算最终性保证。资金流水未经唯一身份确认，不入稳定事件表；原始响应仍完整留在批次中。
- 核心四文件合main仍需用户明确确认；不据本轮实施同意推导合main、生产读库、部署、重启或回滚。当前无任何新的生产连接/写操作。
- 本轮自审，未启动独立审阅Agent；未将自审写成独立验收。

## 固定候选全量结果

- 同一业务dcdf5fd最终13/13，子进程直捕退出0，155.285秒；Python504通过/5跳过，PARITY_CONTRACT 2通过/20未选择，其他对账均通过。5个Python跳过原因未由门禁逐项输出，本轮不声称已验证；本批Rust301项均执行、0跳过。
- 原12/13失败轮与本次通过轮日志及数字退出码收据分别保留；没有修改日志结果、时钟或门禁代码。
- 私有hyperliquid库通过现有官方公开行情入口刷新108个去重wire输入，对应212个原库标识；排除107根未收盘观察，最新已收盘UTC 2026-10-23 08:00:00。原alpha、universe、trading三源摘要未变，业务源码及受测三个后端摘要前后相同。
- 新real395f09b0、ops57269660为本地构建验收产物，**不代表线上部署**。没有连接生产、读生产数据库、部署或合main。
- [完整原始日志、运行器、源与输入摘要](ACCOUNT_EVIDENCE_FIX_CODEX_20261023.json)。私有验证输入gzip副本留scratch/ledger-evidence-20261023，正式源码及文档提交；临时执行脚本归档后删除。
