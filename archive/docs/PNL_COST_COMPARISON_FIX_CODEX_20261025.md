# 风险决定与核实手续费的只读差异（codex，2026-10-25任务日）

## 范围与授权

user明确“就按这个范围修”；基点699001f，承接待合的资金费核查与政策规格a2a388a，不重复合旧候选。仅db.rs、cost_attribution.rs两个业务文件及文件内正式测试；不改engine/breaker/config/main、HTTP、预算、表结构、策略信号、PnL/连亏/阈值、Gate或NAV。没有生产连接、读库/凭据、发布或试单。

## 实现及数据路径

既有run_cost_attribution → prepare_cost_work/evaluate/commit_cost_work沿用；首次版本提交与同输入重试两个返回点都改用cost_report_summary。该摘要在同一SQLite读快照绑定read_cost_evidence与load_risk_decision；已有调用者事务保持不结束，外部自动事务只做读。

费用投影必须匹配原输入摘要及同一scope/lifecycle；复用原费用归属检查核实实际输入与不可变head。仅原claimed fill身份参与开仓成交均价计算，closing份额排除，不能以未知币种/手工单/不同DEX或生命周期借配。额外对账失败不改变已写费用结论。

每个退出片段核对原风险审计与当前19字段交易绑定、方向、数量、真实开平价格和时间，再计算gross减该片段的实际开仓费用份额与平仓费。返佣保留负号，不再扣账户权益、不重复builderFee；字段明确fee_adjusted_pnl_excluding_funding，不称最终净PnL。

结构结果保存head revision/input_digest、原参数hash/审计版本/配置费用口径、当时net与连亏前后、Persisted/MemoryOnly及分步/事务/尾重放标识；迟到经济差异不回写历史决定、连亏或kill，不新增开仓冻结。Funding仍NotAttributed、Settlement仍Unproven、risk_use仍Ineligible。

旧记录无审计、损坏、超限、重复审计行、当前交易或输入不匹配均明确Unavailable，不给0或沿用旧正常结果。只读总审计读取上限沿用8MiB、单行原审计上限1MiB；摘要给出可核实/不足/正负变化数量，优先举正负变化的样例，样例截取最多4096字符，完整决定仍在原审计表。新诊断和生命周期标识使用JSON转义，避免新字段伪造日志换行。

## 正式验证与证据边界

- 初始真实后台用例在旧实现失败：能报fees-only，但未暴露missing risk decision；原输出保留。
- 初稿中损坏审计表重复ID可读到第一行，正式反例失败后增加LIMIT 2唯一性断言，原输出保留；没有修改原审计写入或旧全局读取策略。
- 新增14项定向测试，真实生产摘要/现有费用模块/私有SQLite贯通：多空部分退出及返佣、正负变化、输入/当前交易/有效但错误成交不匹配、版本撤回、MemoryOnly与既有重放元数据、旧表缺失、损坏/NaN/Inf/版本/摘要、超大载荷、损坏表重复、只读WAL并发及重启、0与负0的原清零语义、新字段换行转义。
- 零/负零为合法审计记录的纯投影夹具，不声称通过真实撮合构造了精确零收益；重放元数据夹具验证展示，原外部恢复行为由既有引擎回归覆盖。当前读者没有可写breaker或下单接口。
- 14项均通过，Rust全工作区571通过/0失败/0忽略，workspace clippy -D warnings、fmt及契约审计通过。均私有loopback、去代理、遮罩环境、撤DAC越权；无外部网络路线。
- 最终全量与release收据将在固定提交完成后追加；本段不提前把未跑检查列为通过。

## 未做与限制

没有真实平仓/非空资金费线上验收。资金费身份/归属/最终性和本金分类、NAV仍后续；原普通分步落盘崩溃窗口保留。只读摘要的经济数字是某一版本的手续费后损益，不能接入当前断路器，也不证明历史决策错误。

本候选需要用户批准合入；生产部署另批。新只读接口不建表/修数据；旧记录缺审计不补造。未来如果要改变连亏单位、零PnL处理、真实成本消费或新增未来入场限制，另定政策。

## 固定源码最终收据

业务固定 `6d0b06a7d83cb1e803effd8f821ad68bd0089e32`，门禁前后干净、两业务文件摘要不变；后继仅文档/收据。全量`python quant/scripts/code_check.py --full`为13/13，子进程直接数字0，单调247.209s；Python507 passed/5 skipped。五项定向提取原因为旧Python种子/已归档模块三项、WSL无Node两项，保持未验证；未重复全套pytest。PARITY_CONTRACT 2通过/20 deselected，INTEGRATION6/0，RUST_PARITY0 discrepancies，OPS_PARITY及Go vet/test/build均通过，参数52/52。

完整Rust工作区571通过/0失败/0忽略（xnlh-real327，含本批14项），check/clippy `-D warnings`/fmt通过。契约实盘ERROR0/WARN34；新增一个C-08警告位于WAL测试的私有临时文件名时间戳，不参与业务幂等键，人工核对保留原警告，不加豁免或放宽扫描。其他C-03/07/08警告为既有记录，未当成修复完成。

新release real本地SHA256 `5b25d037754ac2f2b8130f21c39e01df0a3295e72e9dfb8586be4affb0bd3d0c`，7583288字节；gzip `e66610b2e03510e3629ccf8f081c06475b20e9d3be95a65709ae64f7b06c4804`。只构建/留存，不上传或启动生产。Ops/backtest-cli复用既有缓存，实际SHA及工具链见verification-summary；不冒称所有产物本次重建。新代码不涉及策略/信号/出场判定/精度或组合层；技能所引compare_rolling_rust_py.py当前不存在，不把该命令标通过，双引擎证据以实际全量RUST_PARITY为限。

[原始日志/直接退出码收据](PNL_COST_COMPARISON_20261025/receipts.tar.gz)与[逐文件摘要](PNL_COST_COMPARISON_20261025/index.json)保留旧入口缺失、初稿重复审计反例和最终通过输出；不覆盖/修改失败日志。复现入口使用已提交engineering_validation_20261024.py的command/save；完整argv、源摘要、私有loopback/环境遮罩/撤DAC越权与数字退出码均在JSON内。最终门禁采用临时离线hosts供既有DNS前置校验，不代表真实DNS/交易所连接验证。

四份私有数据前后摘要见verification-summary：仅trading_log.db内strategy_config.config JSON的created_at生成时间变化，其他表内容与该行其余数据相等；不把全量门禁概括成纯读。新只读投影则单独验证了全部私有业务/成本/审计表不变、WAL一致读取和主库文件字节不变。SQLite读锁/共享内存不是持久化业务写入证明，未声称系统全部临时文件不变。

直接逐文件审阅（非独立子Agent）：C-01/02/03出场/门/发单未动；C-04无risk状态写入或新增门控；C-05新展示UTC；C-06不新增取整；C-07强类型有限值/缺损不变零；C-08复用已有决定/退出/生命周期身份并拒绝重复；C-09引用原审计口径/参数；C-10明确缺口且新字段转义。未发现本批新增阻塞缺陷；不是确认整个系统无问题。

本候选承接前两批待合的资金费证据与政策规格，旧分支不重复合。当前只读对账实现完成，不代表Funding/最终净PnL、计数政策改造或NAV任务完成；真实生产退出验证仍在发布后自然事件范围，不试单造证据。
