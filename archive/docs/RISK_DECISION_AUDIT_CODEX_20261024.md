# 风险决定依据审计（codex，2026-10-24 UTC）

## 范围与授权

user明确“开始吧”，本地实现风险决定当时的依据快照。远程主干基点2ee12b5；承接本人待合Doctor及资金费方案f448b01，旧候选不重复合。仅修改engine.rs、breaker.rs、db.rs和正式测试；未改变策略、PnL算式、估算费率、资金费未分配口径、部分平仓计数单位、阈值、Gate或现金流政策。核心路径合入仍需用户确认；没有生产操作。

## 实现

- 首次写审计时才建立risk_decision_audit表；trade_id为不可覆盖主键，JSON快照和SHA256保存当时交易19字段、实际数量、方向、毛盈亏、配置费用率、参数hash、账户范围（缺失则Unbound）、连亏前后及实际落盘状态。
- 普通退出沿用旧分步写入，标为LegacySeparateWrites；保存trade绑定、shadow观测及Persisted/MemoryOnly。不能将其升格为成交/风险/审计原子事务。审计失败另行日志及告警，不消耗关键风险持久化告警限流器、不改连亏内存处理。
- 外部退出、部分缩仓与缩仓期间内部退出在原有事务内追加审计，标为SameExecutionTransaction；失败回滚，恢复锚点仍在。外部迟到成交保留既有尾部重放方式，保存锚点和有序before/after事实，旧审计不被改写。
- 相同决定重试幂等；同trade_id不同依据拒绝覆盖。读取缺旧表/旧记录返回缺证据而不建表；损坏、未知版本、非法数值、摘要不符和超过1MiB拒绝，不能当正常或零。SHA仅检测完整性，不认证来源或防数据库管理员篡改。

## 反向与边界验证

正式risk_decision_audit_tests.rs通过真实引擎入口和私有SQLite控制交易所边界，覆盖多空/部分退出、分步写失败、外部事务回滚重试、迟到尾重放、重启与缩仓、账户绑定、重复冲突、旧库只读、损坏与大载荷。最初两项在旧实现失败（缺审计表），保留原输出。后续检查收据待最终冻结源门禁补齐。

## 未覆盖与后续

- 这是决定依据审计，不是完整kill-switch事件溯源，不修复普通成交/风险分步写入已有崩溃窗口；断电前没写出的快照不会在重启后根据迟到费用补造。首次DDL/审计写失败显式告警。
- 旧历史不回填；当前正常退出的已有交易ID/计算仍沿用，不把快照当交易所真实成交证明。费用侧账与真实资金费不进入连亏判定。
- 审计单条上限1MiB；异常长重放或证据不合规会使外部既有事务保留待处理。真实磁盘满、系统断电与Telegram送达没有生产演练。
- 资金费身份/归属/最终性、净PnL与计数政策、入出金中性NAV仍未完成；本单不替用户批准新政策。无新部署，运行产物未替换。

## 固定源码终验与审阅

受测源码：`fd8d67e8863fa951b6c4c551d2869a5404792f1b`，门禁前后工作树干净、源码未变。后续仅记录文档和收据。

- Rust全工作区：557 passed / 0 failed / 0 ignored；xnlh-real 313（包含本批10项真实入口回归）。check、clippy `-D warnings`、fmt及include测试文件格式检查通过。契约实盘ERROR 0/WARN 33，没有新增豁免隐藏警告。
- 最终全量13/13 PASS，子进程直接0，外部单调142.232s。Python 507 passed/5 skipped；单独提取确认三项既有旧Python种子/归档模块依赖、两项WSL缺Node，保持未验证。PARITY_CONTRACT 2通过/20 deselected，INTEGRATION 6/0，RUST_PARITY 0 discrepancies，OPS_PARITY、Go vet/test/build及参数52/52通过。
- 新release real仅本地构建：SHA256 `065c31b35b5b3da773379c6df943caa048f345d7ec7a5a3bbec166f06b1a4558`，7558424字节，gzip留存scratch。Ops/backtest-cli是既有缓存，实际摘要见verification-summary，不冒称本次全部重建。未运行生产服务。
- TDD旧实现两项失败、编译修正、clippy工具链/旧包装器告警、隔离代理和DAC权限失败、初次全量12/13及DNS两个失败详情均保留。修正验证环境后同一业务源码通过：空HOME、遮罩.env、无代理、仅私有loopback、撤DAC越权、临时离线hosts映射。两项DNS原断言实测恢复，再全量13/13；不是修改测试或真实DNS/TLS验收。
- 原始日志/JSON：[receipts.tar.gz](RISK_DECISION_AUDIT_20261024/receipts.tar.gz)，逐件摘要[index.json](RISK_DECISION_AUDIT_20261024/index.json)。不覆盖失败、不手改数字退出码。四份私有库前后摘要见verification-summary；不把缓存/临时文件/配置生成时间写入等门禁副作用说成全程纯读。

直接逐文件复核（非独立Agent验收）：C-01/02出场判定/门不改；C-03/08沿用订单身份，审计用已有trade_id拒冲突；C-04沿用计数及原内存保护/尾重放；C-05新快照UTC；C-06/07取整不改、数量强类型/金额有限/未知不变零；C-09记录已有参数hash不改常量；C-10单独告警不遮蔽关键持久化告警。未发现新增阻塞缺陷；普通分步崩溃窗口、长尾超限及旧证据缺失仍保留。技能中compare_rolling_rust_py.py当前不存在，未将其写为通过；不改组合/信号/出场判定，实际双引擎证据以全量RUST_PARITY为限。

统一候选承接前序Doctor修复及资金费方案，旧候选不重复合。资金费身份/归属/最终性、净PnL与计数政策、现金流中性NAV仍未完成；本轮未合main、未部署。

私有库副作用最终核对：仅trading_log.db中的strategy_config.config JSON内created_at生成时间变化，其他表内容及该行其余JSON/列不变；alpha_os、hyperliquid_1h、universe文件摘要不变。逐表对照见[独立明细](RISK_DECISION_AUDIT_20261024/private-input-change-detail.json)。这是私有验证输入，不是生产库；不将物理哈希变化隐去。
