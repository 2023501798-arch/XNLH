# 真实手续费归因实现草稿与协议缺口

codex；2026-10-23 16:46:30 UTC。状态：draft_four_file_checks_passed_identity_binding_gap_pending_scope。未完成终验，不请求合入或部署。

## 已实现：限定四文件

main注册cost_attribution；新模块纯评估；db同库account_cost_heads/revisions/claims；既有collector独立连接每轮至多处理一份成本工作，不新增HTTP。仅唯一可证开仓/退出分配真实USDC费用，builderFee不再相加；负返佣保留符号。部分退出按实际数量分摊开仓费，余费留仓，份额守恒；同一tid只能归一个生命周期。未知、缺币种、人工/歧义成交、同毫秒顺序不明、缺历史、反向穿零或覆盖/身份冲突均不归因。

head是当前观察结论，revision是不可加总的历史审计，claim是生命周期归属墓碑；不得把历次revision相加当实际费用。迟到成交追加修订，冲突撤下当前归因结论但不覆盖旧证据；不重写旧trade/PnL或自动解除熔断。Funding继续未分配，FeesOnly不是全成本或最终净PnL证明。

当前模块边界：
- 每任务128批次、2048输入记录、8MiB上下文、256生命周期上下文行上限；超限保留该生命周期为未分配/待续，后续新证据/上下文变化重新评估，**未实现超大生命周期的分片归因**。
- 首次发现最近24h的引擎生命周期，已登记任务保持重查资格；不自动回填所有历史。已证全平的重查窗口收窄到该生命周期，保留迟到/冲突重核。
- 原始证据提交与侧账提交分离；侧账失败、写锁竞争或源版本变化不推进消费，不停止三源轮转。仍共享宿主CPU/磁盘/SQLite资源，不承诺零I/O竞争或硬实时。
- 未改engine/config/breaker/gate/hl-client/quant-core/Cargo.lock，未修改旧trades、权益、shadow风险键、模型/阈值。

## 最后复核发现：四文件计划漏算订单OID归属

[官方Info接口](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)成交流水示例有oid/tid，但未承诺cloid；[官方WS数据类型](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions)也区分WsFill与含cloid的订单结构。不能把“本地夹具额外提供cloid时能分配”升格为“真实普通响应一定能分配”。

现役开仓EntryFillCommit原子保存trade_id/累计数量，但未保存确认订单oid；普通退出既有事件也没有这条持久化归属。实际响应缺cloid时，本实现按设计Unknown，不猜同名/时间窗归属。正式用例cost_documented_fill_shape_without_cloid_requires_independent_order_binding已在真实LedgerBatch→evaluate固化此缺口。

**需要用户确认的具体扩项**：追加engine.rs，保留已经取得的确认响应/订单状态里的oid与本地trade_id/cloid归属；main传入已有只读账户scope。优先将归属字段加入现有开仓提交/平仓事件，不新增HTTP、后台服务或额外保护路径阻塞写；不改变EntryFillCommit旧调用者接口、发单判定或风险输入。缺归属、重启前未落盘、冲突仍Unknown，不能靠猜测反推。原四文件计划明确不改engine/main只注册mod，因此这两处尚未修改，async具体范围确认待回复。

扩项后验收必须加入：官方无cloid但有效oid映射正例；错误账户/网络/方向/标的/OID复用反例；正常与OPEN01恢复开仓、普通部分/全平、保护动作不等待归因、缺失/失效归属留Unknown；已有SQL原子/幂等及侧账失败不阻采集用例保持。

## 已运行的本地验证（不是最终门禁）

- 固定干净793964ce9a2b3ba641e1b77c4590764471f55fd5：禁外网/本地loopback的客户端48+类型3+引擎286=337通过，0跳过；workspace check、生产两包clippy、全局fmt、契约ERROR0/WARN32通过；release real/ops/backtest-cli构建成功。
- 后续只加官方无cloid形态的正式测试，最新cost过滤24通过/0跳过；运行逻辑相对793964c未变，不能把这份增量测试冒称已测完整新提交。
- 先占位TDD日志1通过/3预期失败保留；首次shell外层退出码捕获格式错误，不把它当直捕cargo退出码证据。其后验证均Python subprocess直接捕获数字退出码。
- 中间C-05时间解析及测试UUID命名触发契约失败已修，无新豁免；首次整包14个本地HTTP失败，移除隔离测试进程继承代理/设置NO_PROXY后相同客户端夹具及整包通过；原始失败日志保留。取消后health可变为cancelled，测试改在取消前采样已观测失败，未修改业务绕过错误。
- 自审核对生产者→解析→持仓身份→部分消费→事务→重启/迟到链；本轮未使用子Agent，不冒称独立审查。
- 最终code_check.py --full尚未运行，等归属范围决定与差分收敛后再跑；目前不是13/13主干候选。
- 本地私有验证库来自上一采集批次保存的初始gzip快照，没有写原始本地/生产库。脚本、源码指纹、命令、直接收据及失败日志在同名JSON；发布物仅中间产物，不用于生产。

旧部署932f908与规划4ebb2ac已纳入本草稿历史，不重复合这些旧分支。没有连接生产、取新生产库副本、合main、部署、发送真实消息或试单。
