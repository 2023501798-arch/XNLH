# 旧仓退出与状态切换组合核查（codex；2026-10-21）

> **修复追加**：用户后续明确“修复”，两文件候选已实现并通过完整验证；此前“尚未实施”保留为核查时点事实，当前以[修复说明](EXIT_RESIDUAL_FIX_CODEX_20261021.md)为准。尚未合main/部署。

## 结论与范围

- T-AUD-20261021-EXIT-STATE限定核查完成，确认一项P1正确性问题；新修复工单T-FIX-20261021-EXIT-RESIDUAL，尚未实施。没有把“门禁关闭导致旧仓无法退出”定为缺陷，所测组合均能退出。
- 用户“嗯 继续吧”承接本地组合核查；基线main cc8e36fd31d7cbe4586cd7a533e011d4cd800384。业务源文件不改，所有新增测试仅注入scratch内Git导出副本的engine::tests。
- 后继文档候选已纳入前次发布授权/执行文档（原f5904d4、9459a04的自身cherry-pick）；旧发布收据分支不再重复合。本轮没有生产连接、读库、部署、通知或实际下单。
- [原始证据与完整探针/驱动](EXIT_STATE_COMBINATIONS_EVIDENCE_CODEX_20261021.json)。日志与退出码留在scratch/exit-state-audit-20261021；输出字段actual_exchange_size指模拟Broker的成交后事实，不指生产账户。

## 生命周期与实际入口

1. main::run_loop先boot run_cycle；常驻WS轨evaluate_exits_fast使用缓存，REST轨evaluate_exits_and_risk取持仓/核订单/退出/补保护/记录权益；整点入场轨sync_candles_and_evaluate_entries重读SQLite池并评估Gate/Breaker。
2. sync动态换池只变active_pool，不是旧仓退出过滤条件。Gate、Breaker及是否允许开空的限制用于evaluate_entries；退出函数按持仓列表迭代，不要求标的仍在新池。
3. 退出内部按真实成交量更新cached_positions，并调用publish_cached_position_snapshot；全平标记closed_this_cycle、清理持仓键和保护单身份；部分平仓保留剩仓/开仓时间/结构止损，进入后续周期。
4. 外层只从原positions剔除“全平”标的，未将“部分平”的新数量反馈进去，继续将原positions供ensure_exchange_sls及record_equity路径使用。这是本次确认的断点。

## 通过与缺口

| 场景 | 真实接线与证据 | 结论 |
|---|---|---|
| 旧仓移出池 + Gate关闭/Breaker熔断/两者同时 | 同一SQLite账本由第二连接提交换池，真实sync函数确认active_pool变化；真实BreakoutFactor对新池合成bar产生多信号，入口明确拦截；随后真实evaluate_exits_and_risk | 多空 x 三种守卫 x 止损/3h超时/止盈/EOD共24夹具变体通过；每次仅一笔正确方向/数量reduce-only IOC，无新入场或全平后孤儿SL，快照__FLAT__ |
| 订单查询429 + 首次平仓429 + 重试 | mock Broker只模拟IO失败；真实引擎首次保留仓位、entry_time，trades0；次轮真实退出成功 | 多空2变体通过，两次请求仅一次模拟成交/一条trade，无未知时盲目补SL |
| 部分平仓后重启 + 旧仓不在新池 + Gate/Breaker拦截 | 真实SQLite重开和RealTradingEngine::new；模拟交易所剩仓1.5，原entry_time/sl_pct保留，随后到原3h超时 | 多空2变体通过，重启按1.5退出，类型stop_loss→timeout；此通过不抹去重启前快照/挂SL错误 |
| 部分平仓 + record_equity=true/false | 真实完整风险周期，2份原仓实际成交0.5；多空两侧，直接读模拟Broker、cache、SQLite和OrderIntent | 4变体均证实同源旧数量缺陷，详见下节 |

- 原有engine::tests 126项定向通过（71项过滤，其中5项为当时新增探针；不是全部192项原始binary测试的全跑）。
- 首次clean组合：5个新增测试3通过/2失败，退出101；24矩阵+429重试+重启在此执行。
- 补充clean数量边界：5个测试1通过/4失败，退出101；包括重启重复验证及新增非equity周期反例。去重后新增7测试、32夹具变体，不把两轮数字相加冒充更多独立覆盖。
- 补充边界最初重用旧夹具目录，产生UNIQUE trades.trade_id警告，该轮不作新增缺陷证据；固定源码不变，改用全新夹具目录复核，警告消失，四反例仍失败。旧日志/收据保留，未修改断言求绿。
- 既有测试仅复用真实引擎方法；未做交易所HTTP协议端到端、真实WS调度/并发压力、长时429或主机杀进程恢复验证。保本/跟踪在本轮未新增完整组合场景；单项已有测试不升格为组合证明。
- 没有运行全量门禁、workspace全测、性能/收益研究、生产验证，也没有新安装依赖。CARGO为offline/locked、复用本机缓存；不宣称独立环境/release构建验证。
- 原始日志：existing-engine.log SHA543d00f80a338c0da1f2a4a124ecd3b91f60cfc418767a54bb77482cd126ba41；combinations.log SHA86ef5dda32365180fc35df34a2b04f4f2e7a0f0147723742f2bdbda2b731ff77；partial-boundary-fresh.log SHA0ed3c7bf92fbc497c0a2342144e1e16d3a7a0bd316799399175b7063b499f3a9。

## 确认工单 T-FIX-20261021-EXIT-RESIDUAL / P1

### 触发与观测

- 旧仓是否换出池、Gate/Breaker状态不是必要根因，本轮把它们组合进来确认这条风险周期确实可达。必要触发是evaluate_exits_and_risk内部发生部分平仓；挂SL分支还需要无有效保护/需要换防，快照覆盖分支需要record_equity=true（生产约30秒记录节拍）。
- 原仓+2或-2，真实模拟成交0.5；Broker和缓存剩+1.5或-1.5。record_equity=true时SQLite最终却为+2/-2，补挂SL quantity=2；false时残仓快照保持+1.5/-1.5，但SL仍按2补挂。
- 多单mid96、equity1000时敞口写19.2%，按剩仓应14.4%；空单mid104时写20.8%，按剩仓应15.6%。这些是合成夹具算术，不是实盘收益或真实账户观察。
- 后续可信刷新可能覆盖错误快照，本轮不声称固定错误持续时间。方向/reduce_only均正确；过大reduce-only保护数量不等于已证实多平、反向开仓或实际亏损；交易所具体裁剪行为本轮未联网验证。

### 代码位置与影响版本

- engine.rs:477退出返回；480只drop全平；483仍将旧positions交补保护；565-586仍按旧positions生成快照/敞口。
- engine.rs:1171缓存按实际剩仓更新；1173正确残仓快照先写入，随后可能被外层同ts批次替换。engine.rs:3421以旧pos.size生成新SL数量。
- 仓内cc8e36f已实测。与99cd4a6的xnlh-real、hl-client、sltp-engine、quant-core源码diff为空；本会话10:57部署取证仍运行99cd4a6来源的real80fb4cf1，因此该已部署源码具备相同缺陷。不能据此声称线上已实际触发；本轮未新连云，上次发布记录为空仓。
- 这是既有引擎缺陷，非刚发布Python/ops路径修复引入。此前发布没有替换real。

### 既有测试为何漏掉

- test_taud03_partial_close_keeps_remaining_size_in_full_batch直接调用evaluate_exits，只验证内部缓存与首次正确残仓快照，未继续外层补SL与record_equity同ts覆盖。
- reduce-only拒单与部分成交的既有单项测试，也不能替代“完整外层周期的后续消费者使用了哪个数量”证明。外层只防全平孤儿单，没有同样同步部分减仓。

### 最小修复范围（待用户确认）

| 文件 | 目标 |
|---|---|
| quant-rs/bins/xnlh-real/src/engine.rs | 将本周期已确认的剩仓结果传给后续SL/快照/敞口消费者；保留full-close过滤与降级合并、未知持仓语义；不以不完整快照或盲目复制cache来证明整账户空仓 |
| quant-rs/bins/xnlh-real/src/position_protection_tests.rs | 固化真实evaluate_exits_and_risk回归：多空、record_equity两值、部分成交与reduce-only后复核剩仓、多仓存活、全平无孤儿、查询失败与重启；保留原接口和参数 |

- 不调整模型/出场优先级/风控阈值、费率、交易所协议、Gate/Breaker规则或持仓键名，不新增平台/依赖或目录重构。
- 验收：模拟成交后残仓1.5时，同周期cache、最终完整快照、exposure及“新建/换防”的SL数量取同一确认剩仓；记录周期开关都满足；完整/部分/未成交/拒单/降级分开，其他标的不被抹掉，现有有效超额reduce-only保护不因此无必要反复换单；原入场去重、429与重启时长/保护归属保持。
- 先把本轮反例固化为正式测试，再最小修复/定向/独立审阅；含代码候选最后全量13/13。核心engine改动合入须用户单独确认；main合入、生产backup、部署和回滚均不继承此次核查授权。

## 重放材料与清理

证据JSON保存精确v1/v2探针源码及SHA、原始运行器和reproduce_audit.py。后者为重放便利入口，仅检查语法未再次执行，不冒称额外验收：在含该文档候选的checkout提取operators中的reproduce_audit.py到scratch后，用WSL解释器运行；它导出固定cc8e36f、仅追加测试include，禁网/清凭据、私有HOME/TMPDIR/SQLite，预期原始缺陷仍导致退出101。离线依赖缺失时应报构建不可用，不记通过。

本次私有导出目录、夹具DB、临时探针/脚本及自身worktree在脚本全文归档后清理；原始日志/JSON收据与源码指纹保留。构建后端是共享target，二进制SHA仅记录当时受测身份，不把可被后续构建覆盖的路径称为永久固定发布物。
