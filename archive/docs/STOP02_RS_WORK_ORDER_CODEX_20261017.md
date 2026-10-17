# STOP02 Rust 运维对账子项 B 工单（codex；2026-10-17）

## 目标、基线与责任

Go 子项已在 main：a195dec；最新远程主干8c1aaca另含GEMINI规则修订。codex本轮已fetch核对，未查询生产。原代码预审和最终门禁验收记录在2ba8b93，未因代码合入自动进入main；其中原样日志与进程收据不能称技术上“不可篡改”。

本单只修Rust运维工具：真实持仓缺少有效止损时，xnlh-ops reconcile必须明确报异常；事实不完整或读取失败时不得显示核查正常。突破模型、信号、参数、生产交易引擎保持现状。不是上线策略，也不是新增监控平台。

agy基于最新origin/main创建agy/T-FIX-20261017-STOP02-RS与独立worktree。主责quant-rs/bins/xnlh-ops/src/reconcile.rs及测试，必要时最小调整该bin的main.rs命令结果传播。优先复用既有Broker或仅查询所需的本地测试接口，不修改Broker公共签名、不新增依赖、不移动模块。

## 源码已确认的起点

1. run_reconcile只对orders分类；空orders打印PASS，没有从远端持仓反向检查保护。classify_open_orders仅凭cloid相同即可认定预期，缺本地键时仅is_trigger+reduce_only即显示OK，未验证覆盖、方向与触发价。
2. get_positions返回后未读positions_degraded；失败仅WARN，get_open_orders失败也仅WARN，可能整体Ok。客户端初始化失败、无地址不能当已完成核查。
3. Connection::open可能创建缺失数据库；query_local_positions与SL键读取有rows.flatten/if let Ok吞错。对本次必要事实改为只读且传播失败，不能把损坏记录变空仓。不得借此重写无关报表。

## 必须区分的结果

- 完整事实且每个非零持仓有充分有效保护；引擎归属核实后才能称“已跟踪”。
- 已确认缺保护：有真实非零持仓，无合格订单或覆盖不足；不得PASS，命令非0。
- 存在保护但归属未知：有效订单却缺一侧cloid或无法核实本地凭据；与“已确认无保护”分开，不能称引擎已跟踪，也不能总体正常。
- 未知/核查失败：查询Err、positions_degraded、必要字段/本地快照损坏、客户端不可用或无账户地址；命令非0，不能“空仓/无单/匹配”。至少用明确结果类型区分未知与缺保护，沿现有Result向CLI传播；不要求照搬Go的具体退出码编号，不加新JSON接口。

保留现有持仓与最近成交汇总；不能让后续trades表缺失分支的Ok覆盖前面保护/取数错误。已经显示部分已知事实时仍须标清整体未完成，不能先打印整体验证正常再报失败。

## 保护与数值边界

- 从可信远端持仓反查，不只遍历本地仓位或挂单。真正完整空仓无单可以正常；有仓无单必须异常；孤儿/未归因订单保留告警，不自动撤单。
- 同市场/标的、is_trigger、reduce_only、相反平仓方向、正且有限的触发价与数量；多仓SELL/Price below，空仓BUY/Price above，条件文本必须正向解析。TP、空条件、未知side、错标的/namespace不可充当有效保护。
- cloid只证明归属，不能绕过方向/数量/价格校验。读取必要sl_cloid/sl_px并核实；缺失/非法值明确归属未知或失败，不伪造正常。
- 沿用engine.rs confirms_owned_stop的来源：非零边界1e-8，覆盖epsilon=max(abs(size),1)*1e-8；数量>=仓位允许。价格按该函数解析trigger_condition中的实际触发价，与可信本地SL相对容差0.001核对，不能用limit_px冒充triggerPx。不改生产阈值或策略。
- 显式拒绝输入中的NaN/Inf/无效数量，不把数量对账容差1e-4当成零仓位阈值；小额仓位也检查保护。合法零、多、空有正对照。
- 保留合法SMSN/SAMSUNG、SKHX/SKHYNIX别名；不对所有冒号做split，不改全局符号解析。HlPosition/HlOpenOrder当前没有独立DEX字段，上游已抹掉的原始市场来源不能由mock补回后宣称真实路径已解决；无法区分的情况明确记录缺口，不扩大公共DTO。

## 源端继承风险：另项取证，不悄改共享交易客户端

codex本次源码核对发现hl-client/client.rs get_positions内仍有 `pos.szi.parse().unwrap_or(0.0)`，解析失败会在小额过滤中被跳过，且该分支本身不置any_failed。NaN也可能穿过客户端再被运维过滤。这是现有共享客户端的静态风险，尚未独立真实HTTP复现，不能标本次回归，也不能在B中以mock degraded=true代替真实源端已修证明。

另登记T-FIX-20261017-RS-POSITION-INPUT。agy本轮核对真实消费者与既有离线测试能力，提供不连接生产的最小复现/改造建议；不修改hl-client或xnlh-real。若正常测试接口无法触达真实解析，应写明未验证，不复制一段parse代码充当HTTP证据。涉及共享客户端修复须由codex另出最小工单，合入前按AGENTS核心路径单独确认。

B可以先完成运维消费层，但整条“脏HTTP输入绝不假绿”结论保留此源端缺口，不因B定向通过就打勾整项STOP02。不要另起直连交易所的第二套完整查询器来绕过它。

## 验证方法与停止条件

先记录旧实际运维编排路径有仓无单的反例，再修复。为run_reconcile引入最小离线查询与输出测试接口，生产入口实际调用该接口；模拟Broker写方法必须panic，确保纯只读。不得只测classify helper就称命令完成。

定向覆盖：多/空有仓无单、远端有仓本地无仓、真实有效SL、减仓后SL数量偏大、微小仓位/覆盖不足、错方向/触发/namespace、同cloid坏订单、保护存在但归属缺失、完整空仓、孤儿单；持仓Err/degraded、订单Err、缺库/缺表/坏行、NaN/Inf；未知之后新一轮完整恢复可正常。每个异常有正常对照，不能像旧Go fixture那样靠重复OID意外失败。既有本地持仓差异及成交汇总回归保留。

测试真实查询编排→本地私有SQLite→结果→命令错误传播；CLI没有离线注入能力时最小复用生产分派逻辑做行为测试，不读取.env私钥、不使用真实账户请求。明确列出实际覆盖到哪一层，不拿源码字符串断言替代行为。

仅在WSL quant-rs运行cargo test -p xnlh-ops、cargo clippy -p xnlh-ops --all-targets -- -D warnings、cargo fmt --check；先确认副作用与缓存来源。定向阶段不跑workspace全量、不跑code_check.py --full。发现无关历史失败记录并交codex，不随手修改断言。

详细证据归档archive/docs/STOP02_RS_20261017.md，更新TASK_BOARD为draft_ready_for_review，提交显式推送并交codex预审后停止。报告含完整基点/提交SHA、旧反例与修复后输出、定向命令/退出码、真实生产入口接入位置、未验证项及源端风险建议。不合main、不部署、不操作生产；预审后才安排最终全量门禁。临时脚本scratch随用随清，worktree待返工/合入后按规则清理。
