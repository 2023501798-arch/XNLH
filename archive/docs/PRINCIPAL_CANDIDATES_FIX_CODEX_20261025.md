# 本金候选分类与只读缺口摘要（codex；2026-10-25）

## 交付范围与授权

user在三文件范围报备后明确“继续吧”。基点origin/main@95f3985；承接本人待合本金核查文档d47d4be（本分支对应e49f6f7），旧核查分支不重复合。业务固定4839c14376ba862c34db20fda4e1f365c1e5454f，仅models.rs、db.rs、account_collector.rs及文件内正式测试。

这是本金**观察候选**，不是可消费本金。没有VerifiedPrincipal状态、可累计本金总额或NAV输出；所有候选risk_eligible()恒false。未改engine/breaker/config/gate/main/client传输，不改旧LedgerBatch.cursor_eligible、HTTP预算/5分钟调度、交易和风险公式，不连接生产或查询真实账户；原Funding身份/最终性与NAV政策仍开放。

## 实现闭包

| 位置 | 行为 |
|---|---|
| hl-client/models.rs：LedgerBatch::principal_candidates | 先从raw重构验证批次；仅支持当前同scope NonFunding完整查询批次。类型化区分充值/提现、账户间转移、spot/perp划转、spot资产转移、vault、清算、奖励、初始分配和未知类型。保持原十进制文本；未证明币种映射、提现金额/fee关系、事件身份、流前估值与最终性始终列缺口。 |
| models：地址与金额边界 | 转移检查user/destination格式并以当前真实账户比较，账户所有人相同也不合并scope；非USDC不套usdcValue换算；非法/缺失/numeric而非字符串/非有限或负本金字段不变0、不反转为另一方向。fee为原始候选文本，不声明其已获USDC计价证明或再次扣款。 |
| db.rs：read_principal_candidates | 精确绑定本次已落库batch的scope/source/window/内容摘要，不读“最近成功”替代。校验raw重构、内容一致、receipt冲突/反常游标、未来时间、缺失/重复/损坏；8MiB载荷与64KiB收据上限、2500观察上限。缺表只报错，不DDL；只读同快照，复用并保留调用者事务。 |
| account_collector：principal_observation_summary | 实际后台提交成功分支读取本批证据，显示分类/方向/资产标签/缺口、观察数、窗口和batch摘要；观察数不冒充唯一事件数，不计算金融总额。仅本轮NonFunding评价，其他来源明确not evaluated，当前失败不可用、不拿旧正常值兜底。先完成只读评估，再拿health互斥锁写字符串。 |
| 输出安全 | 新字段用有限枚举计数，错误摘要JSON转义且限256字符，不直接输出原始类型文本、账户地址或任意行情载荷。明确no financial coverage/totals、risk_eligible=false、NAV inactive。 |

完全空的有限窗口可以显示observations=0，但仍说明没有财务覆盖/总额、不可用来调整NAV；重复同hash/同毫秒/相同payload观察保留，不推断唯一事件、不累加本金。已有事件/游标规则未放宽。

## 反例与13项新增正式测试

- 旧实际worker经本地HTTP到SQLite后，只有原费用摘要，无本金证据边界；principal_real_worker_reports_candidate_boundary真实失败101，原输出保留。
- 初次测试编译因当前rusqlite没有total_changes方法失败；改用SQLite SELECT total_changes()进行等价验证，没有替换为语义更弱的单次changes()，日志保留。
- models 6项：充值/提现与fee分栏；账户间方向/无关账户/坏端点；非USDC/vault/奖励/清算/未知；非法/缺失/数字类型及负值；重复与空窗口；伪造DTO/模式/错误源/不完整批次。每项含多个反向子场景。
- db 5项：真实入库→只读→重试与风险哨兵/事件不变；scope/未来/摘要/receipt损坏；缺表与超限无DDL/旧值兜底；重复行和调用者事务；只读连接、WAL并发与重启后不可读状态不变正常。
- collector 2项：真实生产worker，经本地mock非空withdraw响应→既有解析/提交→同批重读→health字符串，明确不可消费与提现fee关系未知；新失败/缺批/坏收据不被旧候选洗白，SELECT total_changes()验证投影不写。

现有Rust定向与工作区过程收据保留；不要将private HTTP fixture称为交易所实测。Rust检查以去凭据的本地环境运行；最终发布门禁另在私有loopback网络与遮罩环境中执行，不混淆两个隔离等级。

## 固定源码验证

最终业务源 **4839c14376ba862c34db20fda4e1f365c1e5454f**，`python quant/scripts/code_check.py --full` **13/13 PASS / 子进程数字0**，单调耗时163.059秒；门禁前后源文件摘要不变、工作树干净。Python507 passed/5 skipped；另定向提取确认三项旧种子/已归档模块与两项Node缺失仍未验证。PARITY_CONTRACT2通过/20 deselected、INTEGRATION6/0、RUST_PARITY0 discrepancies、OPS_PARITY及Go均通过、参数52/52。

工作区check、clippy -D warnings、fmt及全Rust通过584项/0失败/0忽略（hl-client54及类型3，xnlh-real334）。新增13项全部实跑通过；无独立子Agent，本轮为codex直接逐文件复核。

契约ERROR0/WARN35。新增C-08正则警告落在collector传递当前观测时间的语句，不用于订单/生命周期/幂等身份；保留警告，不加豁免、不改契约规则。原警告仍未当成本轮修复。新类型使用候选枚举及LedgerAmount，不引入新的价格/数量取整或参数。

技能Rust评审按C-01..C-10检查：Result错误不变正常、读者不碰订单/换防、无资金风险状态写入、保持UTC毫秒协议、强类型有限十进制、batch摘要只标观察版本而非金融事件、原参数和告警出口不变。当前差分未发现新增阻塞项；全量门禁需以实际最终退出码为准。信号/撮合/组合层未改，不额外跑不存在的compare_rolling_rust_py.py或重复堆门禁。

## 验证输入与失败记录边界

- 基于本地scratch/fresh_data三库的只读backup重建私有四输入；原始库不修改。回测alpha保持冻结；hyperliquid单独副本补入公开真实BTC已收盘49根1H bars，原始响应/请求边界/摘要归档。没有改时间戳或断言；DATA仅证明现有聚合检查的最新时间，不冒称212标的全部新鲜。
- 全量首轮12/13、直接1，Python三项因私有offline hosts把api.hyperliquid.xyz映射到127.0.0.1，被既有URL公网校验正确拦截；旧失败收据保留。只修本地私有hosts测试夹具为公网地址标签，仍无外网路由；同三项定向3/3通过后以同一业务源重跑完整门禁。
- hosts夹具不是实际DNS或Hyperliquid连接证明；HTTP fixture仍走私有loopback，生产凭据未带入。
- OPS/backtest-cli为既有缓存构建产物；记录实际路径/大小/SHA，不把对账通过写成这些二进制本轮全新构建或生产版本证明。
- 私有门禁DB可由旧测试写入配置元数据；不把全量门禁包装成所有文件纯读。新增本金投影本身通过真实只读连接/无表DDL/事务与WAL验证。

## 限制与下一步

完整本金身份、提现费用语义、流前估值与全额出金政策未在本批获证明；真实生产非空资金流验收仍待证据。本功能只让观察和缺口可见，未修成资金流中性风控；EF-03总项不勾完成。无手动转账、试单、改变Gate或重启生产。

候选需要用户批准合main（含hl-client证据层核心路径确认），部署单独报备批准。后续仅在稳定身份/时点和政策闭合后再设计NAV核心切换，不因候选分类上线直接消费本金。

## 收据归档与门禁副作用复核

[逐文件索引](PRINCIPAL_CANDIDATES_20261025/index.json)｜[完整原始收据](PRINCIPAL_CANDIDATES_20261025/receipts.tar.gz)。包含旧worker缺字段失败101、初次测试编译API不适配、完整门禁DNS夹具失败1、三项修夹具前后定向及最终13/13的直接收据；未覆盖失败输出。

本地原始三库文件SHA前后不变。私有alpha、hyperliquid、universe及trading文件前后摘要另录；逐表比较仅私有trading.strategy_config一行不同，其他表内容相同。该行由既有Python配置测试更新，不属于本金候选投影写入；不能据此宣称全量门禁所有文件纯读。两个缓存后端SHA在两轮门禁期间复核保持一致，元数据见gate-backends.json。

本候选仅文档提交会接在固定业务源之后；源码变化只限三个已确认业务文件。承接本金审计材料的旧分支不再另合；生产仍保持上一部署，不自动替换。
