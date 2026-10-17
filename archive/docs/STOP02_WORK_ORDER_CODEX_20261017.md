# STOP02 独立止损保护对账工单（codex；2026-10-17）

## 目的、现状与分步边界

修复“有真实持仓但保护缺失，对账仍显示全部匹配”。这属于观测工具正确性，不修改xnlh-real已部署的止损/下单逻辑。用户已明确开始STOP02；主审codex、执行agy，用户转发工单。突破模型、信号、策略参数、风控阈值冻结。

最新远程主干ac40d8d，业务源码e23f5db。主干已有agy部署记录；codex补充独立验收的f1540e7未被主干包含，不能误记已合。STOP01生产新SHA123815cb…、PID2548010已于05:07:22 UTC独立确认，后续状态不可据此无限外推。本单不部署、不连接生产数据库。

STOP02按A（Go真实对账入口）→B（Rust运维对账）分两小单推进，本轮只实施A。B不因A完成而勾掉；STOP03撤旧单失败追踪仍独立。不新建平台、面板、服务、调度或自动修复功能。

## 已证实入口与原反例

Go：quant-go/pkg/ops/reconcile.go RunReconcile→runReconcile；CLI在quant-go/cmd/xnlh-ctl/main.go runReconcileCmd。当前只遍历onchain.OpenOrders；当权益与持仓均匹配而OpenOrders为空时，不生成ORDER缺失行，IsMatched=true。

原真实入口反例来自agy@e15958d及codex@f0d489b：私有SQLite、本地与链上NBIS持仓1.27、权益789.64、订单空，JSON is_matched=true且只有EQUITY/POSITION两行。f0d489b:archive/docs/STOP_PROTECTION_EVIDENCE_CODEX_20261016.md留有输出；e15958d的TestRunReconcile_STOP02_MissingProtectionWhenHoldingPosition断言坏行为，不能原样合入修复回归。

## A：Go子项（T-FIX-20261017-STOP02-GO，P1）

### 文件责任

agy基于最新origin/main创建agy/T-FIX-20261017-STOP02-GO及独立worktree。主责quant-go/pkg/ops/reconcile.go、对应测试；必要的只读事实完整性透传可改quant-go/pkg/hyperliquid/client.go及对应测试；需要机器退出状态时最小修改CLI及其测试。不要改Go配置、生产交易Rust/hl-client、符号全局规则或其他平台。不要整支cherry-pick旧审计/独立验收分支。

### 必须满足的业务契约

1. 从可信远端非零持仓反向核对保护。完整查询得到订单空，或没有一张合格SL覆盖该持仓时，生成明确的缺保护项，JSON is_matched=false，表格也不得显示全部匹配。链上有仓、本地无仓也必须检查，不能只遍历本地持仓或现有订单。
2. “有订单”或“cloid相同”不等于有效止损。验证同一市场/标的、reduce-only、有效触发条件、平仓方向（多头卖出/below，空头买入/above）、数量足以覆盖、正且有限的价格/数量。已有cloid/stop-price证据时核对匹配，沿用现有价格/数量容差并写明来源，不新增无依据阈值。止盈触发单、错误方向/触发方向、数量不足、其他标的/DEX、无效数值不能充作SL。
3. 保留充分覆盖语义：reduce-only数量>=abs(position.size)允许覆盖；不要把减仓后旧SL数量偏大本身判缺陷。无需实现多张分单合计覆盖或重新设计订单所有权；一张明确匹配且充分覆盖的SL即可。若只有未归因但可能保护的单，明确区分“存在保护证据但归属未核实”和“确认缺失”，不得写成引擎已跟踪。
4. 不完整与缺失分开。当前Go FetchAllPositions/FetchAllOpenTriggerOrders在部分DEX失败时仅打印WARN并返回partial,nil；AccountSummary丢失完整性信息。需让真实runReconcile能识别，标未知或返回明确错误，不能成功空集合、假绿或在未知时断言缺单。可最小透传失败DEX/完整性或增加对账严格查询路径；共享方法还被account/doctor/probe调用，须核对调用闭包，不无意重写其全部行为。不要只在测试reader造完整性字段而真实HTTP路径继续丢失。
5. 保护按DEX+标的匹配；现有NormalizeSymbol会剥掉flx/io等namespace，因此不能只用其结果跨DEX互相顶替。局部使用事实中的DEX/原始标识保留市场边界；xyz:SMSN与内部SAMSUNG等合法别名仍匹配。勿借本单重构全仓符号表示。
6. 本地SQLite缺表/读取失败、必要字段缺失不可吞错当空仓；仅改本对账消费路径的错误传播，不扩大为数据库层重构。
7. 保持纯只读：不发下单/撤单/补挂/同步写库/修改Gate，不加Telegram或新后台调度。持仓保护缺失或核查未知须让CLI机器调用辨识（结构化状态，且相应失败非0），完整正常情况仍成功；保留既有EQUITY/POSITION/订单归因报告，不顺带改变无关权益差异等退出契约。JSON stdout须可解析，诊断走stderr，不混入客户端fmt.Printf的WARN污染。

### 验收与取证

先在旧实现复现原Go真实runReconcile反例，保存报告，再翻转为正确语义；不能只测新纯函数。使用固定reader/httptest和私有SQLite，禁止真实账户/外网。覆盖：

- 多/空持仓均匹配、无订单：缺保护、is_matched=false、CLI相应非0；链上有仓而本地无仓仍能检出。
- 真正匹配有效SL：正常；数量恰好覆盖与更大均有效，略不足按现有容差失败。
- 错side、非reduce-only、TP/错误触发方向、错symbol/DEX、匹配cloid但错误价格/数量、缺字段/NaN/无效值：不得保护假绿；无归因和明确缺单的文案不混淆。
- 完整空仓无单：无保护对象，不误报；无仓有孤儿/未归因单：保留原告警，不自动撤单。
- 订单或持仓全部失败、至少一个DEX失败（含“另一个DEX成功返回空”）：未知/失败，不归零、不PASS；完整查询恢复后才能正常判断。
- httptest实际client→summary→runReconcile覆盖一次，证明部分失败穿透链路被修，正常JSON不混WARN。私有库损坏/缺关键表明确失败。
- 真实CLI分派或最小既有CLI测试缝验证exit及stdout JSON，不只断言内部布尔。未接入测试的入口明确标未验证，别用源码字符串断言替代行为。

先跑受影响Go定向测试（-count=1）、gofmt与对应包vet，记录完整命令、原始结果、实际调用入口；不要全目录乱搜target/日志，也不此时跑最终code_check --full。新增失败先定位，不修改断言掩盖。

更新TASK_BOARD子项，详细证据归档archive/docs/STOP02_GO_20261017.md，含基点完整SHA、旧反例/修复后输出、实现/调用闭包、测试及未验证项。提交/显式推送分支交codex预审后停止。临时脚本仅scratch并随用随清；worktree留待返工/合入，结束后注销。报告不要把本子项写成整个STOP02或生产已修。

## B：Rust运维下一子项（T-FIX-20261017-STOP02-RS，当前不实施）

quant-rs/bins/xnlh-ops/src/reconcile.rs当前只分类已有订单；空订单时打印PASS，缺持仓反向覆盖检查。沿用A经确认的保护判据，区分订单归因与保护充分性；复用HlClient.positions_degraded()识别部分持仓，get_open_orders任一DEX失败已有Err，无需为此改Broker或hl-client。

需要为真实运维路径引入最小离线事实测试缝，使用模拟Broker/私有库；不能只测classify helper就声称CLI已修。不更改xnlh-real/参数/核心下单与撤旧链。A预审后再发B具体实现单与Rust定向要求；不要现在同时开工或提前跑Rust构建。

## 停止条件

A草稿实现、关键反例和定向回归完成即交codex；通过预审后再安排主干候选全量13/13及用户合入批准。生产部署另报批。发现无关主干缺陷单列，不无限扩大本单；若为保护判断所必需的事实完整性则须处理或明确阻塞，不能用缺证据假绿绕过。
