# 成本只读可信性接口实施与验证

codex；2026-10-24 UTC。user在两文件范围报备后明确“开始”。固定受测业务`02168c9231ba0cb429d55b40c5e26dbc2b57f0d0`；只改cost_attribution.rs/db.rs，未连接生产、新读生产数据库、合main或部署。承接设计71011d9的自有cherry-pick，原设计分支不重复合。

## 改了什么

新增强类型Missing/Unverifiable/Recorded与不可由外部JSON反序列化授信的CostEvidenceSnapshot。Recorded绑定scope/lifecycle/revision/input_digest及原始FeeConclusion；明确FundingNotAttributed、SettlementUnproven、RiskIneligible。这是已保存版本的投影，不重验当前全部外部证据，不等于最终净PnL，也不授权后续风险消费者自动放行。

read_cost_evidence借用已有连接，只读查询不建库表。单条SELECT把head和相同版本审计payload/digest一起读取；最多读取两行，损坏schema重复结果拒绝取首条，缺表/head与损坏记录区分。限制摘要与载荷读取长度，拒绝未知状态/字段/版本、重复JSON字段、非法数值/时间/身份、份额不守恒、缺审计或版本不匹配。正常旧零费/负返佣与Unallocated仍可读取。

现有commit_cost_work原写入/CAS/claims/提交保持；提交后的健康摘要实际消费新读取投影，显示as-recorded、资金费未归属、结算未证及risk-ineligible。该展示读取失败不能回滚已提交原始证据，后台原有异常路径不变。未新增表/列/依赖/HTTP或平台；未改engine/client/main、模型、trades/equity/shadow或风控消费。

## 测试与自审

- 8个新增真实SQLite用例：无表/head不建表，版本绑定及账户/生命周期隔离，原文件SHA不变，真实WAL读事务遇到另一连接提交仍保持原快照、结束读事务后看到新版本；冲突撤回后读取当前Unallocated且审计/claims保留；旧零值/返佣；损坏JSON/字段/数值/摘要/审计；超限/坏schema；重复head与审计不能任取一行。
- 测试先行缺API编译失败保留，不当成旧生产bug复现。初轮通过后，自审追加损坏schema重复行场景，实测7通过1失败，改LIMIT2拒歧义后通过；clippy大枚举告警以Box减少variant体积，无豁免。失败日志原样留存。
- 固定干净业务全套Rust：hl-client48＋类型3＋real303＝354通过/0跳过。workspace check、生产包clippy -D warnings、fmt通过；契约ERROR0/WARN33，未新增豁免。
- 用现有已授权历史sidecar.db只读打开，真实db/cost/collector模块禁网探针，返回Recorded/Unallocated/NotAttributed/Unproven/Ineligible，原文件SHA未变；未执行open_db业务维护。这是历史真实结构兼容验证，不是本轮线上查询或真实成交成本验证。
- 固定业务最终全量13/13、子进程数字退出0，外部耗时163.326秒；Python504通过/5跳过，跳过不算验证。release real/ops/backtest-cli已构建，本地固定产物SHA与全部命令/收据在同名JSON。
- 私有验证库来自已留存隔离输入，压缩源SHA前后不变；没有共享原库挂接。clippy/契约/构建及gate在固定同源业务完成，不因文档追加重跑。

## 边界与下一步

本项只是成本可信性接口完成；资金费稳定身份/持仓归属和最终性仍是证据缺口，净PnL连亏与现金流净值政策未启用。旧原始权益不能再次扣费、不会重置连亏或解熔断。本轮codex自审，未启用子Agent，不称独立审阅。

候选待用户明确合入；无本轮生产连接或发布。需要发布时只real新产物按新基线/授权流程处理，不能套用上一批执行许可。原主仓.claude/settings.json与CLAUDE.md删除保留。详细来源、代码探针全文、所有初始失败和最终直捕日志均保留于JSON。
