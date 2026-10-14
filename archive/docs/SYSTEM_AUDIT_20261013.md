<!-- 原审核正文作为历史快照保留；以下收尾说明更新工单状态，不把旧基线结论当当前运行状态。 -->

## 2026-10-14 收尾索引（codex；2026-10-14 01:10:18 UTC）

- 原审核来源提交1c71502e7f7c45e7d717e08c9581dabe88ccb783，审核业务基线0a292ba；正文中的“未修复/未部署”只对应审核发生时点。
- 后续15项处理见主看板T-AUD-01/02/03及对应修复记录。F07/F08/F11/F12、F01/F02/F09及相关生产路径已随T-DEP-20261014上线；F03/F05/F06及离线工具修复在本地使用；F04完成环境实体契约澄清，符号/软链改造仍独立为T-OPS-32，不能写成已经拔链。
- 当前生产与资金/Gate证据以DEC-20261014-01及PRODUCTION_DEPLOYMENT_ACCEPTANCE_20261014.md为准。未把历史审核重新跑成当前八块全通过。
- 13项原标准保留；Q1连续20次、Q3实际源码突变、L3独立干净重建、L4当前版本成交/滑点样本仍有证据缺口。运行观察和独立环境验证不能由文档收尾替代。

# XNLH 现役系统审核 — 2026-10-13

## 基线、交接与结论边界

- 主审 **codex**，返工更新时间 **2026-10-13 09:51:27 UTC**；分支 `codex/T-AUD-20261013-review-rework`，由最新远程主干 `0a292bae26dcf08235f8fe785426402eadb5fcfe` 创建。业务源码固定该 SHA；只有本报告与 TASK_BOARD 修改。
- OMP 在 `cf7fc2504c25bd8ff11426de3dbb26671b71fefc` 补 A2–A8 的材料。codex 独立复核后否决其“八块业务通过 / 无新增 P1 / 账本与面板一致”结论。本版保留有效的入口、测试与历史证据，替换失实结论；不把历史通过移写为本轮实测。
- 生产 Rust 来源依据 DEC-20261009-01 为 `bbedbc3`；运行/磁盘 SHA256 `bfdbcd4839759edf95703d126f73ef819a0484fef71f84b9da8ad7c35767ae90`，上午 03:07:24 UTC 已核对。Python `data_refresh.py` 单文件来源 `e32b3af`、源码 SHA `d78828bcc5e438fd1c7b27574459a09a6488fb99ad2ecc8f2c73e24f76c7fade`；不能把整台服务器归到同一个 main。
- 生产四库既有副本采集于 10-12 14:45:27–31 UTC；上午日志/调度证据截止 10-13 03:12:39 UTC。本轮返工未连接生产、未重新读取生产主库或取得新快照。四库非跨库原子快照。
- **审核交付与业务验收分开**：八块均有范围、结论和未验证项，逐文件清单完整；D1 仅为静态入口/依赖核对，D2 为指定关键函数逐段追踪。D1 不代表文件已经深审，更不代表全部业务场景通过。
- **已确认 15 项：11 项 P1、4 项 P2。没有证据确认正在发生的 P0 事故。** P1 需分单修复，现有门禁通过不覆盖这些缺口；本报告不保证系统安全或策略盈利。
- 研究课题、目录搬迁、面板撤除、业务修复、main 合入及生产控制不在本轮。今日 T-OPS-46 观察优先；未创建自动任务或后台监控。

## 八块记录

| 块 | 覆盖与结论 | 验证边界 / 未验证原因 |
|---|---|---|
| A1 资金风控 | 权益信任、仓位/杠杆、日损/回撤/连亏、冷却/重启；F01/F02 有 P1，F11 为入场侧交叉缺口 | 原模块 5 个反向断言失败；109 项既有 Rust 测试在本会话先前通过，不能替代新场景 |
| A2 交易与持仓 | 下单结果、重复请求、部分成交、reduce-only、SL、BE/跟踪/超时、恢复；F07/F08/F09/F11/F12 | 新原函数探针失败；OMP B1–B4 独立重跑通过；未模拟真实交易所限流、网络包丢失及所有订单组合 |
| A3 数据与持久化 | 四库读写入口、schema、锁/事务、UTC、K线关闭、符号、实体路径；F03/F04/F09 | 单库事务不等于跨库原子性；掉电级耐久、全宇宙缺口传播与读写竞争未端到端注入，需独立故障环境 |
| A4 选股换池 | 扫描/拉新/评分/到期/目标复核/桥接/引擎加载；F10 有 P1 | 11 项桥接/轮换定向用例通过；实际主流程忽略桥接失败已隔离复现；本轮未手动触发真实换池 |
| A5 回测与因子 | 主入口、因果截断、冷启动、门禁/退出、费用/滑点/资金费、分仓、落库/比较 | 定向测试与完整 Python/Rust 净值曲线对账通过；真实资金费/成交滑点与全历史信号对账未验证，见 L1/L4 |
| A6 运维发布告警 | Go 控制、Rust ops、部署/回滚、默认副作用、退出码、版本与告警；F02/F05/F14/F15 | 控制确认参数与 SQL 测试通过≠运行期生效；Python 部署 SHA 不匹配并未硬阻断；未真实部署/回滚/发告警 |
| A7 面板接口 | Python/Go 认证与监听、只读连接、缺库/损坏/旧记录、凭据入口；F09/F13 | 实验页错误路径通过≠整个面板正确；普通面板缺库行为失败；未做完整渗透测试或验证现场进程环境 |
| A8 测试构建边界 | 真入口、空跑/跳过、陈旧扩展、编译归属、文档、手动CLI、归档寻址；F05/F06 | 保留原 Q/E/L 13 项；未独立干净环境重建、20 次门禁连跑；D1 深审范围明确留缺口，非通篇已审 |

## 确认问题与修复工单

统一约束：每单从最新 origin/main 开独立分支，不改阈值、不夹带目录整理；先用隔离复现验收。核心风控/下单/仓位改动合入前单独确认；任何 main 合入需用户“合”，部署、重启、回滚、配置和生产库写入另行报备。下列工单均未修复、未合入。

### F01 / T-AUD-F01 — P1：修复日损锚点的跨日、取数恢复及资金时代生命周期

- **触发 / 结果**: 前日 1000→1200，下一 UTC 日起点 1200，随后降至 1100（日内 -8.33%、峰值回撤不足 10%），实际 `check_and_update` 仍返回允许；原因是 `day_start_equity.min(current_equity)` 保留 1000。跨日不可信启动后恢复可信值也仍保留前日锚点。可信零权益三周期触发 FRESH-START 后，同日再入金 500 又被旧日损锚点 1000 误判为 -50% 并熔断。
- **位置 / 版本**: `quant-rs/bins/xnlh-real/src/breaker.rs:179–210,236–282,340–386,468–479`。部署来源 `bbedbc3` 与审核基线的前 690 行 SHA256 相同：`ec5fab1d66e6efe165a7af3e8004140370d31732e044b22109ee4ebae351c896`。仓内与已部署源码均受影响；未在生产模拟亏损/清零/再入金。
- **复现**: 使用原始模块的 `audit_daily_loss_after_profitable_previous_day`、`audit_prior_day_anchor_after_untrusted_restart`、`audit_fresh_start_redposit_same_day`，三个期望行为断言均失败，实际允许结果依次 true / true / false。
- **为何漏测**: 已有跨日测试验证的是可信重启初始化；日损边界测试固定同日 100 锚点；零权益测试只验证 peak/连亏/熔断重置，没有继续验证再入金与日损。连续运行跨日和不可信重启后的首个可信周期没有覆盖。
- **最小修复范围**: 仅修 BreakerMonitor 日损锚点建立/恢复/重置及对应事务，保持 5%/10%/6 次等阈值；保留同日重启不洗白日损、不可信值不建立锚点、真实资金时代切换的既有契约。
- **验收**: 上述三个边界转为通过；已有同日重启、4.9%/5%/5.1%、回撤、零值确认、写锁重试、连亏冷却用例保持通过；验证锚点日期与金额同事务保存并可重启恢复。
- **审批**: 修改 breaker 属核心风控，合入前单独确认；生产部署另行报备。该工单未派修、未修改业务代码。

### F02 / T-AUD-F02 — P1：让运维 trip/untrip 与运行中的 Rust 状态达成可验证的一致

- **触发 / 结果**: 正常运行的 BreakerMonitor 装载后，模拟 Go `BuildTripSQL` 写入 stopped=1，下一次原函数仍返回允许、内存仍 Normal；模拟外部 untrip 后，内存仍 Tripped 并返回禁止。不是 SQL 写失败，而是运行期仅使用内存状态。
- **位置 / 版本**: `quant-go/pkg/ops/control.go:31–51,237–267` 承诺下一周期生效但只写三个影子键；`breaker.rs:291–490` 没有消费外部控制变更；引擎 `engine.rs:639–644` 直接调用该对象。breaker 部署源码与基线运行逻辑相同，生产 Go 二进制本轮未独立取证，不能把本地 CLI 实现版本冒称线上已部署版本。
- **复现**: `audit_ops_trip_is_observed_by_running_breaker`、`audit_ops_untrip_is_observed_by_running_breaker`，实际允许结果 true / false，与期望 false / true 相反。未调用真实 Go 控制命令或写生产库。
- **为何漏测**: Go 测试关注 SQL/确认参数，Rust 测试关注内部 trip/cooldown，缺运行中跨语言外部命令到内存执行状态的验证。
- **最小修复范围**: Go 请求、Rust 消费与可观测确认；明确与 `pending_persist`、内部熔断及冷却的冲突裁定。不能简单每拍重载所有影子键，从而洗掉尚未持久化的内存熔断。CLI 不得在未确认执行状态时声称已经停止/恢复开仓。
- **验收**: 外部 trip 被运行期采纳且存量退出继续；untrip 被确认但真实超限仍拦截；数据库忙/持久化待重试、重复命令、重启与冷却均有交叉用例；输出区分已写入、已采纳和失败。
- **审批**: Rust 风控/资金路径合入前单独确认；变更生产控制协议、部署或数据库写入另行报备。本轮仅审核，未执行控制。

### F03 / T-AUD-F03 — P2：回测报告生成时间使用无时区本地时间

- **触发 / 结果**：在非 UTC 环境生成报告，generated_at 使用 datetime.now().isoformat()，读方无法识别 UTC；不改变交易收益。
- **位置 / 影响版本**：quant/backtest/engine.py:601。仓内报告路径；本轮未确认生产 Python 该文件版本，不把 Rust 部署当回测文件已部署。
- **复现证据**：代码中的 naive now 已确认；OMP 的 CST/UTC 差 8 小时是其环境证据。本轮不把所有 WSL 主机假定为同一时区。
- **已有测试为何漏掉**：现有撮合/收益断言不验证报告元数据时区。
- **最小修复范围**：仅报告时间序列化；显式 UTC，沿用字段既定格式。
- **验收**：在 TZ=Asia/Shanghai 和 TZ=UTC 生成元数据均可唯一解析到 UTC；既有报告读取保持兼容。
- **单独审批动作**：一般局部代码单；无需调整策略参数或操作生产。

### F04 / T-AUD-F04 — P2：本地逻辑库职责与软链实体关系需要澄清

- **触发 / 结果**：本地 hyperliquid_1h.db -> alpha_os.db，两条逻辑路径由不同写方落到同一实体。不能按两个独立备份/权限域描述。软链本身不证明数据库损坏，也不是重复物理副本。
- **位置 / 影响版本**：data/hyperliquid_1h.db、quant/universe/config.py、CLAUDE.md 数据库矩阵。仅本地布局；既有生产四库副本是四个不同实体。
- **复现证据**：OMP 本地软链与同 MD5 取证；T-OPS-32 已有登记。本轮不读写原镜像，实体观察时间标为 OMP 时点。
- **已有测试为何漏掉**：普通单库测试不会检查路径别名与真实物理源；数据库矩阵把生产与本地布局混用。
- **最小修复范围**：优先明确路径/写权限/备份契约；独立评估是否保留别名，不自动拔链、分库或搬目录。
- **验收**：列出每环境 canonical path/实体/写方；已有调用均可解析，备份和只读查询不将同实体误当独立源。
- **单独审批动作**：CLAUDE/README 修改须单独展示 diff；路径重写/目录搬迁先审批计划。

### F05 / T-AUD-F05 — P2：Go 对账结构单测依赖真实外网

- **触发 / 结果**：离线、网络抖动或超时会让结构输出校验失败；测试错误与业务正确性混在一起。
- **位置 / 影响版本**：quant-go/pkg/ops/reconcile_test.go:28–59，RunReconcile 调用真实链上 HTTP。仅仓内测试，非生产交易缺陷。
- **复现证据**：代码有真实账户地址、10s context 和失败即 Fatal；OMP 报告超时。返工定向选择明确排除此网络用例，不写成 go test ./... 全通过。
- **已有测试为何漏掉**：该测试自身就是漏隔离的入口；标题/EQUITY 输出不需要真实链上数据。
- **最小修复范围**：给结构用例注入 mock transport；真实连通检查独立标记为集成用例。
- **验收**：禁外网时结构用例仍能覆盖输出；集成用例只显式启动，不静默当成验证完成。
- **单独审批动作**：测试改动局部单；不读取私钥、不运行生产对账。

### F06 / T-AUD-F06 — P2：真实可变数据库被硬编码成黄金测试快照

- **触发 / 结果**：选股库内容变化后 sha256 必然改变，黄金值测试变红；不能据此归因为代码回归，也不能直接更新断言洗白。
- **位置 / 影响版本**：quant/tests/test_modular_backtest_pipeline.py:42–43 及其收益断言。仅仓内测试；TASK_BOARD 的旧 SHA 是历史记录，不直接认作错误。
- **复现证据**：源码锁定两库 SHA 与96笔/26.95等指标；OMP 补数据路径后剩一项指纹失败。本轮未对可变原库跑该测试或改写黄金值。
- **已有测试为何漏掉**：数据更新被当成恒定 fixture；缺少数据样本固定与回归指标分层。
- **最小修复范围**：固定不可变 fixture 验证黄金值；可变输入只验证来源记录/显式期望 SHA，不借返工改策略收益锚点。
- **验收**：刷新真实选股库不影响黄金 fixture 单测；破坏撮合/费用/聚合仍使黄金回归失败。
- **单独审批动作**：只改测试/fixture，后续代码主干候选仍需全量门禁。

### F07 / T-AUD-F07 — P1：止盈触发单被误识别为有效止损

- **触发 / 结果**：多仓入场100、应有止损97已消失，链上仅有同标的 reduce-only 止盈110；价格96时引擎仍认为有交易所止损，压制本地结构止损。
- **位置 / 影响版本**：quant-rs/bins/xnlh-real/src/engine.rs:364–381、evaluate_exits 的 has_exchange_sl；hl-client/models.rs:57。仓内与 bbedbc3 对应匹配语句一致；未在生产模拟掉单。
- **复现证据**：audit_take_profit_is_not_a_stop_loss 实际平仓意图0（期望非0）；原 engine body 未改，只有假 Broker/附加测试。
- **已有测试为何漏掉**：tops43 只覆盖无订单和匹配有效 SL；未放入同币 TP、错误cloid/方向/数量。
- **最小修复范围**：核对引擎拥有的cloid、平仓方向、触发方向与有效保护数量，TP不能替代SL；维护先挂新保护再撤旧保护的约束。
- **验收**：仅TP/外部单/反向触发/不足数量不压制应有本地止损；真正有效SL仍避免重复平仓；部分扫描失败保持明确降级状态。
- **单独审批动作**：核心交易/hl-client 路径，合入前单独确认；部署另审批。

### F08 / T-AUD-F08 — P1：入场后刷新用降级结果覆盖旧持仓缓存

- **触发 / 结果**：DEX查询部分失败返回 Ok([]) 且 positions_degraded=true；evaluate_entries 尾部仍覆盖 cached_positions，未知旧仓消失，WS快轨无法继续保护它。即使门禁关闭也会走此尾部。
- **位置 / 影响版本**：quant-rs/bins/xnlh-real/src/engine.rs:1635–1637；风险对账入口有降级合并，但此处没有。evaluate_entries 与部署源 bbedbc3 规范化 token 完全相同。
- **复现证据**：audit_degraded_entry_refresh_keeps_unknown_positions：已有1仓，刷新后retained=0（期望1）。
- **已有测试为何漏掉**：原 degraded 测试只调用风险对账入口，没覆盖小时入场尾部的第二次查询。
- **最小修复范围**：共享持仓刷新裁定：完整可信结果才整体替换；降级结果只合并可靠部分，保留未确认旧仓。
- **验收**：风险/小时/WS三入口一致；空/部分降级保留未知持仓，完整可信空结果才确认平仓；新成交与重启恢复也覆盖。
- **单独审批动作**：核心仓位路径，合入前单独确认。

### F09 / T-AUD-F09 — P1：单只平仓写入账户级空仓快照

- **触发 / 结果**：ARM与NBIS同时持仓，仅ARM平仓后仍写__FLAT__；最新快照批次只有零仓标记，Python/Go面板按MAX(ts)读取而暂时隐藏NBIS。
- **位置 / 影响版本**：quant-rs/bins/xnlh-real/src/engine.rs:1042–1061；dashboard/app.py:152–168；quant-go/pkg/db/trading_log.go:84–128。evaluate_exits 与 bbedbc3 规范化 token 相同。
- **复现证据**：audit_one_exit_does_not_publish_account_flat：survivors=1、flat_rows=1（期望0）。两个真实面板消费者的最新批次/零量过滤已核对。
- **已有测试为何漏掉**：单仓出场和静态面板fixture没有覆盖多仓中只平一只、WS快轨到下一REST快照之间的窗口。
- **最小修复范围**：只有可信确认账户全部空仓才写账户级FLAT；单仓退出更新完整残余批次或明确单仓事件，不让事件冒充完整快照。
- **验收**：两仓仅平一只，Python/Go立即展示残余；最后一只平仓才显示空仓；部分成交与同秒批次不丢残仓。
- **单独审批动作**：引擎快照/仓位路径，合入前单独确认；不修改原交易库。

### F10 / T-AUD-F10 — P1：桥接失败仍盖章完成并阻断后续重试

- **触发 / 结果**：注册池收敛后step4先写last_rotation_date；step45写交易池失败返回False，main忽略返回值并打印Done；再运行due=False，桥接被跳过。周频cron可导致旧交易池多留一个周期。
- **位置 / 影响版本**：quant/universe/run_daily.py:264–280,338–341,539–548。仓内源码已复现；云端run_daily完整文件版本本轮未核对，生产路径适用需再确认。
- **复现证据**：原step4_rotate/main通过AST编译、仅依赖与IO隔离：bridge=False，rotation_stamp=2026-10-13，main正常返回，next_due=False；未在实盘触发换池。
- **已有测试为何漏掉**：OMP只测step45返回False和未收敛不盖章；没有把收敛盖章→桥接失败→main→再次运行串起来。
- **最小修复范围**：区分注册池决策完成与交易池提交；失败产生非成功状态并可重试桥接，不能被轮换间隔误挡。不要盲目重新评分/强制换股。
- **验收**：桥接写失败/空池后退出状态明确，后续能仅重试桥接；同池续期、成功换池、部分崩溃/重启均不误盖章或双重轮换；核对引擎实际装载。
- **单独审批动作**：一般选股/桥接局部单；若涉及生产调度/库写入须另批。本轮不抢在今晚节点改生产。

### F11 / T-AUD-F11 — P1：同一轮多笔成交能突破五仓上限

- **触发 / 结果**：已有4个小仓，换入池两个不同标的同轮出信号；at_max_positions只在进入循环前算一次，两笔都成交后总数6。部分成交同样占一个仓位。
- **位置 / 影响版本**：quant-rs/bins/xnlh-real/src/engine.rs:649–657,1089–1109,1219–1245 与成交后状态；evaluate_entries 部署源 token 相同。
- **复现证据**：audit_same_cycle_respects_max_positions_after_fills：4旧仓+2新标的实际成交（期望最多1）；用真实BreakoutFactor并先断言合成行情信号非零。
- **已有测试为何漏掉**：已有用例只覆盖初始已满5时拦截及20%计算，未覆盖循环内4→5→6、轮出旧仓与部分成交。
- **最小修复范围**：每次成交或待确认委托占用仓位名额；按当前持仓+本轮成交+in-flight重新裁定，可信对账后释放；保持5上限和20%不变。
- **验收**：4旧仓多信号仅1新仓，3旧仓最多2；部分成交占位，拒单不永占位，未知成交不得立即释放；换池旧仓计入总量。
- **单独审批动作**：下单/仓位核心路径，合入前单独确认。

### F12 / T-AUD-F12 — P1：reduce-only 拒单后把降级空查询当成平仓确认

- **触发 / 结果**：平仓拒单后查询缺失该DEX，结果Ok([])但degraded=true；代码认定仓位零并清缓存/entry键及保护单，使未知残仓失去本地保护。
- **位置 / 影响版本**：quant-rs/bins/xnlh-real/src/engine.rs:861–921 的拒单闭环；evaluate_exits 部署源 token 相同。
- **复现证据**：audit_reduce_only_rejection_does_not_treat_degraded_empty_as_flat：retained=0、entry_key_exists=false（期望1/true）；日志却写Confirmed position fully closed。
- **已有测试为何漏掉**：tops43只覆盖可信残仓与可信零仓；没有把拒单和DEX查询降级组合。
- **最小修复范围**：只有完整可信仓位查询才能确认零仓；降级保留缓存/关键键/保护并留痕，下拍重试；与F08共享可信度裁定，不能只改一种入口。
- **验收**：空/部分降级不能清理；可信零确认可清；可信残仓更新数量；不同reduce-only错误文案、查询异常/超时均覆盖。
- **单独审批动作**：核心退出/仓位路径，合入前单独确认。

### F13 / T-AUD-F13 — P1：面板数据不可用被展示为正常且Python读查询会建库

- **触发 / 结果**：Python query_db用普通sqlite3.connect后才query_only，父目录存在而库缺失时创建空库；缺表返回error后风控API显示1000资金、未熔断且无有效性标志。Go保持mode=ro不建库，但同样把缺库输出为HTTP200的正常默认风控。
- **位置 / 影响版本**：dashboard/app.py:127–136,1304–1400；quant-go/pkg/serve/api.go:322起、pkg/db/trading_log.go:54。仓内已复现；生产面板服务与Go版本本轮未核对，不冒称线上已触发。
- **复现证据**：AST执行原Python查询/风控函数：missing_database_created=true、is_stopped=false、current_equity=1000、has_validity_flag=false；Go真实APIHandler+httptest缺库响应200/1000/false，文件未创建。
- **已有测试为何漏掉**：只读测试使用预建schema；实验页的mode=ro和缺库404被错误推广到整个面板；空默认测试把未知值直接接受为正常。
- **最小修复范围**：统一只读连接避免建库，异常路径保证关闭连接；Python/Go区分缺库/损坏/陈旧/未知与可信正常数据，不伪造资金和风险状态。
- **验收**：已有父目录缺库不创建文件；损坏/缺表/陈旧数据有明确不可用状态，既有正常库仍正确；所有手写连接与状态接口逐一检查，实验页回归不破坏。
- **单独审批动作**：一般面板/API局部单；不撤除面板、不改认证规则或读取主.env凭据。

### F14 / T-AUD-F14 — P1：dry-run 冒烟仍调用真实账户杠杆修改

- **触发 / 结果**：主.env存在有效代理凭据时main即使--dry-run也选HlClient；Engine.new在dry_run判断之外对池内标的update_leverage。部署脚本check_local_binary调用该冒烟路径，模拟命令可改真实账户杠杆/保证金模式。
- **位置 / 影响版本**：xnlh-real/main.rs:60–106、engine.rs:117–135；deploy_rust_binary.py:119–136,280–291。Engine.new运行逻辑需后续核对部署源；仓内调用链与副作用已实证。
- **复现证据**：audit_dry_run_does_not_mutate_account_leverage：cfg.dry_run=true，真实构造函数对fake Broker产生2次杠杆写调用（期望0）；未加载真实凭据或调用HlClient。
- **已有测试为何漏掉**：无凭据时落NullBroker掩盖问题；已有dry-run测试主要观察place_order，未监视账户写方法与构造阶段。
- **最小修复范围**：使离线smoke显式使用模拟Broker/隔离库/清除凭据；dry-run入口屏蔽所有交易所写方法，保持真实运行参数不变。
- **验收**：假凭据/有效格式凭据环境下dry-run无杠杆、下单、撤单、账户写调用；冒烟不触及真实账本/锁；真实模式仍按策略初始化。
- **单独审批动作**：核心引擎构造/客户端与发布路径，合入前单独确认；禁止用真实账户验证该缺陷。

### F15 / T-AUD-F15 — P1：Python发布工具遇SHA不匹配仍继续激活

- **触发 / 结果**：上传产物SHA不同或远端sha命令失败，仅打印WARN；脚本此前已mv覆盖目标，随后仍覆盖service并请求restart，末尾可以声称成功。
- **位置 / 影响版本**：quant/scripts/deploy_rust_binary.py:304–319,339–354。手动CLI工具，实际历次部署未据此推断已错；Go DeployBinary有独立校验逻辑，不与Python混作同一强校验。
- **复现证据**：AST执行原execute_cutover，仅SSH/SCP/构建/时钟等IO为桩：local=aaaa…、remote=bbbb…，mismatch_logged=true、restart_requested=true、正常返回；完全未连生产。
- **已有测试为何漏掉**：部署审查仅搜到sha256sum而未检查控制流；缺传输破坏/取证失败后不得激活的反向用例。
- **最小修复范围**：在替换目标前校验暂存产物与来源；任何无法核验或不匹配硬失败，不继续service/重启；涉及恢复动作仍按逐条审批，不悄悄自动回滚。
- **验收**：错误SHA/sha取数失败/scp失败均在激活前退出非零，旧文件与service保持；正确SHA才继续；输出不可把异常步骤称成功；Go/Python分别验。
- **单独审批动作**：一般发布工具局部单；真实部署、重启、回滚必须另报备批准。

## 跨块结论与今日换池观察

| 主题 | 有限结论 | 缺口 |
|---|---|---|
| 换池后旧持仓退出 | exits不要求池内成员，B1实跑有退出；本次触发实际为EOD，不能冒称专门验过超时 | F08/F12会在降级场景丢未知仓；F11旧仓+新池突破仓数 |
| 门禁关闭后退出 | B2表明已有仓可出场、新开仓被门禁拦截；回测三后端定向用例通过 | 并不消除SL误确认与缓存失效；B3组合锁不能证明两个守卫分别独立 |
| 行情截止与信号 | client排除未收盘bar；因子未来追加免疫与撮合陷阱用例通过 | 任意自定义因子不会因框架截断自动变成无前视；未来免疫需逐因子验；全宇宙缺口/实际行情延迟未验证 |
| 账本与面板 | 普通最新批次读取已追踪；实验接口缺字段/损坏区分有测试 | F09最新空标记可隐藏残仓；F13错误被默认正常；撤回“全局只读、一致且如实” |
| 源码与构建 | 输入/源码/已安装PyO3有来源记录；entry_allowed能力守卫存在，完整双端曲线复跑通过 | 没有证据证明安装扩展来自当前commit；无独立干净环境重建；F14/F15表明发布副作用及SHA控制流有缺口 |
| 风控状态 | 同日重启保留、可信降级拦入场、固定阈值测试具有支持 | F01生命周期、F02运行期外部控制、F11循环内名额均未修 |
| 轮换提交 | 非轮换周跳桥接、桥接事务、空池拒绝具有支持 | F10盖章/桥接/进程退出并非一体提交；step45返回False不等于主流程失败 |

今晚时点沿既有批准流程：19:45 北京时间（11:45 UTC）前置取证；20:15（12:15 UTC）既有cron；20:30查看是否运行/失败；21:00–21:15观察整点加载，若延迟则22:00–22:15再看。此处是检查计划，不是已执行记录或自动任务。

成功必须分别核对：评分/行情新鲜度；注册PRODUCTION目标；交易库pool_symbols五标的及权重；引擎日志实际Loaded新池；旧持仓仍被管理；门禁与风控按原状态生效；无异常退出。**last_rotation_date、Done、preflight 8/8均不能单独证明换池成功。** 失败先保留证据，不自行force-rotate、重置门禁、重启或回滚。

## 原 Q/E/L 13 项准则证据索引

保留用户原目标，不新增替代13条。旧 `claude-pro-upgrade.md` 未获仓内锚点；本节明确保存对话中的原标准。满足固定fixture的测试不等于满足持续观察目标。

| 项 | 原目标 / 测法 | 证据版本 / 时间窗 | 当前状态与缺口 |
|---|---|---|---|
| Q1 | code_check连续20次13/13；快速≤25s | 既有T-OPS-45分级代码；T-BT-07历史全量候选记录 | 部分支持。无20次记录/当前耗时证明；F05/F06外网与可变输入可致假红。本轮不跑全量文档门禁 |
| Q2 | workspace test零失败、clippy零警告、fmt零差异 | 本会话固定基线xnlh-real/hl-client既有109项通过；10-08/09历史clippy/fmt记录 | 部分支持。不是全workspace当次复跑；本轮新probe失败是漏洞证据，不应混成既有单测回归 |
| Q3 | 5%日损、10%回撤、6连亏、20%单标的、3h超时100%反向用例 | breaker/engine已有边界用例；本轮生命周期及循环内成交probe | 静态边界有支持，但F01/F11表明真实生命周期/开仓循环未覆盖；未对五项全部做系统突变证明 |
| Q4 | 每端标的表示≤1种、冗余源为0 | 三端canonical/wire转换与别名单测；本地F04/生产四实体取证 | 部分支持。转换实现≠全路径canonical证明；范围与环境须定义，软链不等于重复副本 |
| E1 | 每日>90s丢点0、NRestarts=0 | 副本10-11 14:45:51→10-12 14:45:19 UTC最大35s；10-13 03:07:24服务NRestarts=0 | 仅该窗口支持；没有今天全日连续证据，不用旧本地镜像推线上 |
| E2 | 每日panic/ERROR/SL-Guard失败0、429降级有效 | 10-13晨间日志检索/限速源码；10-12单文件限速补部署记录 | 历史与局部支持。没有今日全日留档；F07/F08/F12代码缺口仍在，今晚真实429行为待观察 |
| E3 | 关键事件≤60s Telegram、一记录一推送 | T-DRILL-01历史message_id8813/HTTP200；异步与降级通知单测 | 部分支持。本轮没实发；HTTP成功不独立证明端到端收件≤60s；6秒属于回滚而非告警；去重只覆盖特定通知器 |
| E4 | 部署十要素完整、一次原子回滚<5min | DEC-20261003-01/DEC-20261009-01及T-DRILL-01历史6秒演练 | 历史支持，未新演练；F15说明另一手动发布入口不能被历史演练证明安全 |
| E5 | 双周二12:15UTC换池平稳、preflight8/8 | 10-13晨间既有preflight；下一节点10-13 12:15UTC | 等待运行观察。preflight是静态/账户检查，不是换池专项；F10需明确验证交易池及引擎加载 |
| L1 | 同一K线Rust/Python信号逐笔0差异 | compare_rust_py历史门禁；本轮完整曲线fixture独立通过 | 部分支持。曲线fixture不能代替全历史信号；本轮未独立重跑release信号CLI，产物commit归属未证实 |
| L2 | 回测生产15字段参数哈希等于实盘Param Hash | presets/config签名口径及原哈希回归；bd92ed9d历史部署/看板锚点 | 仓内契约支持；不混用实验fingerprint。未新读取线上启动Param Hash；52/52为历史审计口径，不冒称当次复跑 |
| L3 | 同commit独立干净环境构建行为一致 | 传输双SHA、历史Go重复构建；本轮源码函数对照/安装扩展记录 | 尚未证实Rust独立重建。传输一致不等于构建可复现；F14/F15发布工具缺口另列 |
| L4 | ≥30真实成交后平均滑点≤0.02%×1.5；每笔可回放对应信号 | 10-12既有副本20笔，09-14→09-28，全部早于现役Rust版本 | 不满足。当前版本样本不足；要按引擎/参数/数据版本分层，先确认信号/行情快照完整性，不拼旧版本凑30笔 |

## 验证收据与未验证项

- 返工Python定向16文件：115 passed / 1 skipped（缺隔离alpha库）。随后从既有baseline副本online backup到**本worktree独立库**，完整入口曲线用例单独重跑通过；不建立指向原库的可写软链。测试中conftest隔离数据目录、清凭据、阻断真实网络。
- 完整曲线用例真实调用Python backtest_window和Rust run_rust_rolling_backtest，固定分仓/联合时间轴；既有容差rtol=1e-5、atol=1e-5，final atol=1e-4，交易总数相等；突变聚合公式断言在同一用例生效。只证明这组输入，不宣称全历史0误差。
- Go pkg/config、db、serve、hyperliquid独立定向通过（HTTP使用httptest）；ops仅6项控制/manifest/压缩/校验测试通过，明确未运行真实网络reconcile。CLI打印“下周期恢复”只是待修承诺，见F02。
- 原始模块风险+交易probe：4 passed / 11 failed，退出101。11个期望行为失败分布在F01三场景、F02两场景、F07/F08/F09/F11/F12/F14各一。原engine源主体与固定基线一致，只附加fake Broker/测试；临时Cargo缺thiserror导致的早先编译失败不当成业务证据。
- Python原函数AST隔离复现F10/F13/F15、Go真实APIHandler复现F13；所有外部写IO替身，无生产连接/交易所请求/告警收件人。
- 未做：workspace全量clippy/fmt/test、20次门禁稳定性、独立干净环境重建、真实交易所故障组合、掉电耐久/跨库一致性、全端口与API渗透、今日换池及≥30现役成交统计。原因分别为文档返工验证分级、需要独立环境/外部样本、需要等待既定观察节点；不写通过。

## 文件覆盖与调用关系

**D1**：固定树读取、函数定义/AST导入/IO入口与调用归属静态登记；未逐段深审，行为未验证。**D2**：指定高风险函数已逐段追踪，范围见“核查内容”；也不意味着整文件全部路径通过。测试实际执行在上节登记，测试执行与源码审阅深度分开。

所有现役目录中的源码/配置/服务/模板/前端/活跃文档均纳入，研究目录排除；归档只纳入可达的12个历史交易依赖。路径无import但具有main/CLI者记手动入口，不判废弃。下表每文件只有一个主审块，共享关系由用途、依赖清单及跨块节补充。D1剩余函数的完整深审仍是已明确的证据缺口，本轮不以清单覆盖冒称深审覆盖。

固定树登记 **286 项**（274项现役目录资源 + 12项可达归档依赖），主审块数量：A1 4；A2 13；A3 43；A4 19；A5 50；A6 48；A7 16；A8 93。

| 文件 | 主审 | 用途 / 调用方类别 | 深度 | 核查内容 / 明确缺口 |
|---|---|---|---|---|
| `quant-rs/bins/xnlh-real/src/breaker.rs` | A1 | 手动CLI | D2 | load_or_init/check_and_update/fresh_start/persist/record_trade_result |
| `quant-rs/bins/xnlh-real/src/config.rs` | A1 | 手动CLI | D2 | 参数签名/配置环境入口 |
| `quant-rs/bins/xnlh-real/src/gate.rs` | A1 | 手动CLI | D2 | 状态读取/损坏/时效/退出隔离 |
| `quant/trading/risk.py` | A1 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/src/engine.rs` | A2 | 手动CLI | D2 | new/risk/entries/exits/SL/reconcile; F07-F12/F14 |
| `quant-rs/bins/xnlh-real/src/main.rs` | A2 | 手动CLI | D2 | 启动锁/真实客户端选择/小时与WS调度 |
| `quant-rs/crates/hl-client/src/broker.rs` | A2 | Rust交易/回测共享依赖；crate路径引用 | D2 | trait/NullBroker边界 |
| `quant-rs/crates/hl-client/src/client.rs` | A2 | Rust交易/回测共享依赖；crate路径引用 | D2 | 权益/持仓降级/订单结果/撤单/K线/元数据 |
| `quant-rs/crates/hl-client/src/config.rs` | A2 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/hl-client/src/lib.rs` | A2 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/hl-client/src/models.rs` | A2 | Rust交易/回测共享依赖；crate路径引用 | D2 | 类型/保护触发单判定 |
| `quant/hl/README.md` | A2 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/__init__.py` | A2 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 符号导入隔离/显式交易子模块 |
| `quant/hl/broker.py` | A2 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/client.py` | A2 | 回测依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/signer.py` | A2 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/engine.py` | A2 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/bar_watch.py` | A3 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/daily_report.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/drawdown_monitor.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/event_log.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/exchange.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/exit_rules.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/monitor.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/order_manager.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/portfolio.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/portfolio_manager.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/shadow_exchange.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `archive/legacy/trading/snapshot.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/config/paths.go` | A3 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/db/trading_log.go` | A3 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D2 | mode=ro/最新批次/FLAT过滤 |
| `quant-go/pkg/hyperliquid/symbols.go` | A3 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/hl-sync/src/main.rs` | A3 | 手动行情同步CLI；非主交易进程 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/src/db.rs` | A3 | 手动CLI | D2 | schema/timeout/交易与快照/关键键写入 |
| `quant-rs/bins/xnlh-real/src/market_calendar.rs` | A3 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/quant-core/src/ledger.rs` | A3 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/quant-core/src/lib.rs` | A3 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/quant-core/src/types.rs` | A3 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/config/__init__.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/config/market_calendar.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/config/paths.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 数据源选择/导入建目录 |
| `quant/config/session_detect.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/config/settings.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 旧配置用途/路径/真实参数源提示 |
| `quant/config/symbol_pool.py` | A3 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/config/universe_hyperliquid.json` | A3 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/README.md` | A3 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/__init__.py` | A3 | 手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/data_cleaner.py` | A3 | 包/配置/文档/资产；现场在役状态未核实；手动数据CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/fetch_crypto_perp.py` | A3 | 包/配置/文档/资产；现场在役状态未核实；手动数据CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/hl_meta.json` | A3 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/market_calendar.py` | A3 | 手动数据CLI；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/market_store.py` | A3 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/data/universe_rolling_v2.json` | A3 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/symbols.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 别名/元数据/默认精度 |
| `quant/scripts/init_trading_db.py` | A3 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/README.md` | A3 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/__init__.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 归档兼容__path__ |
| `quant/trading/db.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 路径解析/事务/回滚 |
| `quant/trading/models.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/state.py` | A3 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 门禁镜像/关键键/只读调用的DDL边界 |
| `quant-rs/bins/xnlh-real/src/pool.rs` | A4 | 手动CLI | D2 | load_symbols/set_pool/跨连接读取 |
| `quant/trading/pool_bridge.py` | A4 | 手动CLI依赖；测试依赖；选股在役依赖 | D2 | 精度解析/同步事务/空池拒绝 |
| `quant/universe/README.md` | A4 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/__init__.py` | A4 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/asset_score_v2.py` | A4 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/config.py` | A4 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/context_features.py` | A4 | 选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/data_refresh.py` | A4 | 回测依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/db.py` | A4 | 测试依赖；选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/hyperliquid_selector.py` | A4 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/models.py` | A4 | 测试依赖；选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/momentum_selector.py` | A4 | 测试依赖；选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/quality_scorer.py` | A4 | 选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/registry.py` | A4 | 测试依赖；选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/report.py` | A4 | 选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/rolling_backtest.py` | A4 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/rolling_engine.py` | A4 | 测试依赖；选股在役依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/universe/run_daily.py` | A4 | 选股在役依赖 | D2 | step15/step4/step45/step46/main; F10 |
| `quant/universe/taxonomy.py` | A4 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/README.md` | A5 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/backtest-cli/src/main.rs` | A5 | 手动回测CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/portfolio-cli/src/main.rs` | A5 | 手动回测CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/rolling-cli/src/main.rs` | A5 | 手动回测CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/portfolio-engine/data/breadth_gate_windows.json` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/portfolio-engine/src/lib.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/portfolio-engine/src/rolling.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/quant-pyo3/src/lib.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/signal-builder/src/lib.rs` | A5 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/sltp-engine/src/guards.rs` | A5 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/sltp-engine/src/lib.rs` | A5 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/sltp-engine/src/multi_res.rs` | A5 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/universe-engine/src/asset_score_v2.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/universe-engine/src/lib.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/universe-engine/src/main.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/universe-engine/src/registry.rs` | A5 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/README.md` | A5 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/__init__.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D2 | 惰性动态导出 |
| `quant/backtest/adapter/__init__.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/adapter/duckdb_catalog.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/engine.py` | A5 | 回测依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/__init__.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/base.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/engine.py` | A5 | 回测依赖；测试依赖；面板依赖 | D2 | 截断/期内门禁/分仓/来源记录 |
| `quant/backtest/pipeline/operators/__init__.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/operators/exit.py` | A5 | 回测依赖；测试依赖；面板依赖 | D2 | Python/Rust调度/陈旧扩展拒绝 |
| `quant/backtest/pipeline/operators/gate.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/operators/signal.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/operators/universe.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/provenance.py` | A5 | 回测依赖；测试依赖；面板依赖 | D2 | 输入/WAL/源代码/原生扩展签名 |
| `quant/backtest/pipeline/reporter.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/pipeline/storage.py` | A5 | 回测依赖；测试依赖；面板依赖 | D2 | 只读连接/写守卫/比较口径 |
| `quant/backtest/pipeline/types.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/portfolio_engine.py` | A5 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/backtest/presets.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/core/rust_accel.py` | A5 | 回测依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/signal_auditor.py` | A5 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/backtest_hl_baseline.py` | A5 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/compare_rust_py.py` | A5 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/compare_trades.py` | A5 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/export_to_parquet.py` | A5 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/run_modular_backtest.py` | A5 | 回测依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/alpha_engine.py` | A5 | 手动CLI依赖；测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/factor_base.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/factors/README.md` | A5 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/factors/__init__.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/factors/breakout.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/factors/template_factor.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/signal_builder.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/strategy_config.py` | A5 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/README.md` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/cmd/xnlh-ctl/main.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/hyperliquid/client.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/account.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/breadth.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/check.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/compare.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/control.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D2 | 确认/SQL/运行期生效承诺; F02 |
| `quant-go/pkg/ops/db_diag.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/deploy.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/diff.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/doctor.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/liquidity.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/logs.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/probe.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/reconcile.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/sync.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/trades.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/output/output.go` | A6 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/breadth.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/heartbeat.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/main.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/preflight.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/reconcile.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/refresh.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/src/signals.rs` | A6 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/src/alert.rs` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/src/degrade.rs` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/src/lock.rs` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/src/tslog.rs` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/feed_watch.py` | A6 | 回测依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/hl/rotation_driver.py` | A6 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/README.md` | A6 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/audit_hl_account.py` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/audit_hl_liquidity.py` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/backfill_hl_history.py` | A6 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/check_breadth.py` | A6 | 回测依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/deploy.py` | A6 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/deploy_rust_binary.py` | A6 | 手动CLI | D2 | dirty/build/smoke/SHA/切换/回滚; F14/F15 |
| `quant/scripts/healthcheck.py` | A6 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/market_collector.py` | A6 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/sync_market_data.py` | A6 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/verify_integration.py` | A6 | 手动CLI依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/services/xnlh-dashboard.service` | A6 | 服务定义；本轮未现场核对单元字节 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/services/xnlh-market-collector.service` | A6 | 服务定义；本轮未现场核对单元字节 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/services/xnlh-real.service` | A6 | 服务定义；本轮未现场核对单元字节 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/alert.py` | A6 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/trading/health.py` | A6 | 手动CLI依赖；测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/api.go` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/assets/static/css/panel.css` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/assets/static/js/panel.js` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/assets/static/manifest.json` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/assets/templates/terminal_v6.html` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/embed.go` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D2 | 嵌入资产边界 |
| `quant-go/pkg/serve/server.go` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D2 | 监听/认证例外/路由/超时 |
| `quant-go/pkg/serve/system.go` | A7 | 手动运维CLI/面板依赖；现场Go产物版本未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/README.md` | A7 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/app.py` | A7 | 测试依赖；面板依赖 | D2 | 认证/环境隔离/query_db/持仓/风控/实验接口; F09/F13 |
| `quant/dashboard/experiment_gaps.py` | A7 | 测试依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/static/css/panel.css` | A7 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/static/js/panel.js` | A7 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/static/manifest.json` | A7 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/templates/experiments.html` | A7 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/dashboard/templates/terminal_v6.html` | A7 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `.claude/settings.json` | A8 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `AGENTS.md` | A8 | 规则/文档/任务证据；不是运行源码 | D2 | 执行规程全文与授权/验证/整洁约束 |
| `CLAUDE.md` | A8 | 规则/文档/任务证据；不是运行源码 | D2 | 架构与数据矩阵/现役参数全文 |
| `GEMINI.md` | A8 | 规则/文档/任务证据；不是运行源码 | D2 | 沟通/代码规程全文 |
| `README.md` | A8 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/cmd/xnlh-ctl/main_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/config/paths_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/db/trading_log_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/hyperliquid/client_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/hyperliquid/symbols_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/breadth_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/compare_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/control_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/db_diag_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/deploy_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/diff_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/doctor_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/liquidity_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/logs_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/reconcile_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/ops/sync_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/output/output_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-go/pkg/serve/server_test.go` | A8 | 测试 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/Cargo.toml` | A8 | 包/配置/文档/资产；现场在役状态未核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/backtest-cli/Cargo.toml` | A8 | 手动回测CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/hl-sync/Cargo.toml` | A8 | 手动行情同步CLI；非主交易进程 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/portfolio-cli/Cargo.toml` | A8 | 手动回测CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/rolling-cli/Cargo.toml` | A8 | 手动回测CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-ops/Cargo.toml` | A8 | Rust运维CLI；具体子命令现场调度未逐项核实 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/bins/xnlh-real/Cargo.toml` | A8 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/hl-client/Cargo.toml` | A8 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/hl-client/tests/test_hl_types.rs` | A8 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/portfolio-engine/Cargo.toml` | A8 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/quant-core/Cargo.toml` | A8 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/quant-pyo3/Cargo.toml` | A8 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/signal-builder/Cargo.toml` | A8 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/sltp-engine/Cargo.toml` | A8 | Rust交易/回测共享依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant-rs/crates/universe-engine/Cargo.toml` | A8 | Rust回测/PyO3/选股库依赖；crate路径引用 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/README.md` | A8 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/__init__.py` | A8 | 回测依赖；手动CLI依赖；测试依赖；选股在役依赖；面板依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/docs/DECISIONS.md` | A8 | 规则/文档/任务证据；不是运行源码 | D2 | 近期决策/部署来源；非全历史通读 |
| `quant/docs/STATUS.md` | A8 | 规则/文档/任务证据；不是运行源码 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/docs/TASK_BOARD.md` | A8 | 规则/文档/任务证据；不是运行源码 | D2 | 现役锚点/任务与历史验证；非全历史通读 |
| `quant/scripts/code_check.py` | A8 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/param_audit.py` | A8 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/rust_contract_audit.py` | A8 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/scripts/verify_ops_parity.py` | A8 | 手动CLI | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/conftest.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_alpha_refresh.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_backtest_audit_regressions.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_backtest_entry_readonly.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_backtest_fixes.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_backtest_legacy_db_readonly.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_backtest_presets.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_backtest_traps.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_bar_watch.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_breadth_engine_gate.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_breadth_judge.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_breakeven_exit.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_crypto_session_decouple.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_custom_factor_acceptance.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_dashboard_env_isolation.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_dashboard_readonly.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_data_refresh.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_duckdb_parquet_pipeline.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_engine_exchange_switch.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_engine_fixes_20260816.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_exit_rules_and_chaos.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_experiment_page_readonly.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_factor_pluggable.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_fill_path_finalize.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_hl_infra_hardening.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_hl_signal_auditor.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_hyperliquid_broker.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_hyperliquid_signer.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_init_trading_db.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_market_calendar.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_max_positions_gate.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_modular_backtest_pipeline.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_pool_bridge.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_pool_rotation_roundtrip.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_pyo3_acceleration.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_risk_review_regressions.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_rotation_freeze.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_run_real_hl.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_session_detect.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_signal_builder_contract.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_signal_unification.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_strategy_profile.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_submit_confirm_chain.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_task_board_regressions.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_template_factor.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |
| `quant/tests/test_volume_gate_keys.py` | A8 | 测试依赖 | D1 | 静态文件/定义/导入/IO入口核对；不宣称逐段深审 |

### Python保守调用闭包与归档边界

静态闭包包含函数内条件import与父包初始化，是可能依赖上界，不是现场已执行证明；外部库不在仓内清单。run_daily 的 check_breadth 动态文件导入另显式接入，backtest惰性导出不以零静态import判废弃。

- **选股在役依赖（33项）**：`quant/__init__.py`、`quant/backtest/__init__.py`、`quant/backtest/engine.py`、`quant/backtest/presets.py`、`quant/config/__init__.py`、`quant/config/paths.py`、`quant/config/session_detect.py`、`quant/config/settings.py`、`quant/hl/__init__.py`、`quant/hl/client.py`、`quant/hl/feed_watch.py`、`quant/hl/symbols.py`、`quant/scripts/check_breadth.py`、`quant/trading/__init__.py`、`quant/trading/alert.py`、`quant/trading/db.py`、`quant/trading/pool_bridge.py`、`quant/trading/signal_builder.py`、`quant/trading/state.py`、`quant/trading/strategy_config.py`、`quant/universe/__init__.py`、`quant/universe/asset_score_v2.py`、`quant/universe/config.py`、`quant/universe/context_features.py`、`quant/universe/data_refresh.py`、`quant/universe/db.py`、`quant/universe/models.py`、`quant/universe/momentum_selector.py`、`quant/universe/quality_scorer.py`、`quant/universe/registry.py`、`quant/universe/report.py`、`quant/universe/rolling_engine.py`、`quant/universe/run_daily.py`
- **面板依赖（49项）**：`quant/__init__.py`、`quant/backtest/__init__.py`、`quant/backtest/adapter/__init__.py`、`quant/backtest/adapter/duckdb_catalog.py`、`quant/backtest/engine.py`、`quant/backtest/pipeline/__init__.py`、`quant/backtest/pipeline/base.py`、`quant/backtest/pipeline/engine.py`、`quant/backtest/pipeline/operators/__init__.py`、`quant/backtest/pipeline/operators/exit.py`、`quant/backtest/pipeline/operators/gate.py`、`quant/backtest/pipeline/operators/signal.py`、`quant/backtest/pipeline/operators/universe.py`、`quant/backtest/pipeline/provenance.py`、`quant/backtest/pipeline/reporter.py`、`quant/backtest/pipeline/storage.py`、`quant/backtest/pipeline/types.py`、`quant/backtest/presets.py`、`quant/config/__init__.py`、`quant/config/paths.py`、`quant/config/session_detect.py`、`quant/config/settings.py`、`quant/core/rust_accel.py`、`quant/dashboard/app.py`、`quant/dashboard/experiment_gaps.py`、`quant/data/__init__.py`、`quant/data/market_calendar.py`、`quant/hl/__init__.py`、`quant/hl/client.py`、`quant/hl/feed_watch.py`、`quant/hl/symbols.py`、`quant/scripts/check_breadth.py`、`quant/trading/__init__.py`、`quant/trading/alert.py`、`quant/trading/db.py`、`quant/trading/factor_base.py`、`quant/trading/factors/__init__.py`、`quant/trading/factors/breakout.py`、`quant/trading/factors/template_factor.py`、`quant/trading/health.py`、`quant/trading/models.py`、`quant/trading/signal_builder.py`、`quant/trading/state.py`、`quant/trading/strategy_config.py`、`quant/universe/__init__.py`、`quant/universe/asset_score_v2.py`、`quant/universe/config.py`、`quant/universe/data_refresh.py`、`quant/universe/rolling_backtest.py`
- **回测依赖（45项）**：`quant/__init__.py`、`quant/backtest/__init__.py`、`quant/backtest/adapter/__init__.py`、`quant/backtest/adapter/duckdb_catalog.py`、`quant/backtest/engine.py`、`quant/backtest/pipeline/__init__.py`、`quant/backtest/pipeline/base.py`、`quant/backtest/pipeline/engine.py`、`quant/backtest/pipeline/operators/__init__.py`、`quant/backtest/pipeline/operators/exit.py`、`quant/backtest/pipeline/operators/gate.py`、`quant/backtest/pipeline/operators/signal.py`、`quant/backtest/pipeline/operators/universe.py`、`quant/backtest/pipeline/provenance.py`、`quant/backtest/pipeline/reporter.py`、`quant/backtest/pipeline/storage.py`、`quant/backtest/pipeline/types.py`、`quant/backtest/presets.py`、`quant/config/__init__.py`、`quant/config/paths.py`、`quant/config/session_detect.py`、`quant/config/settings.py`、`quant/core/rust_accel.py`、`quant/hl/__init__.py`、`quant/hl/client.py`、`quant/hl/feed_watch.py`、`quant/hl/symbols.py`、`quant/scripts/check_breadth.py`、`quant/scripts/run_modular_backtest.py`、`quant/trading/__init__.py`、`quant/trading/alert.py`、`quant/trading/db.py`、`quant/trading/factor_base.py`、`quant/trading/factors/__init__.py`、`quant/trading/factors/breakout.py`、`quant/trading/factors/template_factor.py`、`quant/trading/models.py`、`quant/trading/signal_builder.py`、`quant/trading/state.py`、`quant/trading/strategy_config.py`、`quant/universe/__init__.py`、`quant/universe/asset_score_v2.py`、`quant/universe/config.py`、`quant/universe/data_refresh.py`、`quant/universe/rolling_backtest.py`
- **手动CLI依赖（45项）**：`archive/legacy/trading/daily_report.py`、`archive/legacy/trading/drawdown_monitor.py`、`archive/legacy/trading/event_log.py`、`archive/legacy/trading/exchange.py`、`archive/legacy/trading/exit_rules.py`、`archive/legacy/trading/monitor.py`、`archive/legacy/trading/order_manager.py`、`archive/legacy/trading/portfolio.py`、`archive/legacy/trading/portfolio_manager.py`、`archive/legacy/trading/shadow_exchange.py`、`archive/legacy/trading/snapshot.py`、`quant/__init__.py`、`quant/backtest/__init__.py`、`quant/backtest/presets.py`、`quant/config/__init__.py`、`quant/config/market_calendar.py`、`quant/config/paths.py`、`quant/config/session_detect.py`、`quant/config/settings.py`、`quant/data/__init__.py`、`quant/data/market_store.py`、`quant/hl/__init__.py`、`quant/hl/broker.py`、`quant/hl/signer.py`、`quant/hl/symbols.py`、`quant/scripts/verify_integration.py`、`quant/trading/__init__.py`、`quant/trading/alert.py`、`quant/trading/alpha_engine.py`、`quant/trading/db.py`、`quant/trading/engine.py`、`quant/trading/factor_base.py`、`quant/trading/factors/__init__.py`、`quant/trading/factors/breakout.py`、`quant/trading/factors/template_factor.py`、`quant/trading/health.py`、`quant/trading/models.py`、`quant/trading/pool_bridge.py`、`quant/trading/risk.py`、`quant/trading/signal_builder.py`、`quant/trading/state.py`、`quant/trading/strategy_config.py`、`quant/universe/__init__.py`、`quant/universe/asset_score_v2.py`、`quant/universe/config.py`

Python生产选股/面板保守闭包未指向归档交易执行层；verify_integration 与历史测试会经 trading.__path__ 调用归档模块。归档兼容存在不等于生产Python引擎在役。export_to_parquet是独立CLI，不因无import判退役。本轮不移动/删除任何候选。

## 复现材料（随审核记录保存）

以下是隔离验证源码与收据；属于审核材料，不新增业务入口。收据SHA为原始文件指纹，展示仅清理行尾空白。恢复时将探针放scratch，Cargo path替换为固定基线工作树，清除真实凭据。故意失败的断言用于揭示缺口，不改断言来制造通过。

### 收据 `probes.log`

SHA256 `dfd26c73832edace2622b0ef4a9a537183a18a54f35f746472c7de8cca3e574f`。

```text
Compiling codex-xnlh-audit-risk-probe v0.0.0 (/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/scratch/risk-probe)
warning: use of deprecated method `chrono::NaiveDate::and_hms`: use `and_hms_opt()` instead
    --> src/engine_probe.rs:4946:31
     |
4946 | ...ay.and_hms(13...
     |       ^^^^^^^
     |
     = note: `#[warn(deprecated)]` on by default

warning: use of deprecated method `chrono::NaiveDate::and_hms`: use `and_hms_opt()` instead
    --> src/engine_probe.rs:4999:26
     |
4999 | ...ay.and_hms(13...
     |       ^^^^^^^

warning: use of deprecated method `chrono::NaiveDate::and_hms`: use `and_hms_opt()` instead
    --> src/engine_probe.rs:5089:88
     |
5089 | ...ay.and_hms(15...
     |       ^^^^^^^

warning: use of deprecated method `chrono::NaiveDate::and_hms`: use `and_hms_opt()` instead
    --> src/engine_probe.rs:5115:82
     |
5115 | ...ay.and_hms(15...
     |       ^^^^^^^

warning: use of deprecated method `chrono::NaiveDate::and_hms`: use `and_hms_opt()` instead
    --> src/engine_probe.rs:5154:82
     |
5154 | ...ay.and_hms(16...
     |       ^^^^^^^

warning: `codex-xnlh-audit-risk-probe` (lib test) generated 5 warnings
    Finished `test` profile [unoptimized + debuginfo] target(s) in 5.99s
     Running unittests src/lib.rs (/home/man_shan_ji/.cargo_target_cache/xnlh/debug/deps/codex_xnlh_audit_risk_probe-d994e37f6da518be)

running 15 tests
test audit::audit_daily_loss_after_profitable_previous_day ... daily_after_gain: day_anchor=1000 peak=1200 equity=1100 allowed=true expected=false

thread 'audit::audit_daily_loss_after_profitable_previous_day' (688) panicked at src/lib.rs:32:9:
new UTC day loses 8.33%, below 10% max drawdown, daily 5% must block
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace
FAILED
test audit::audit_fresh_start_redposit_same_day ... 2026-10-13 09:20:29 [Breaker] Trusted zero/negative equity 0.00 (1/3) — 待连续确认后再做时代重置
2026-10-13 09:20:29 [Breaker] Trusted zero/negative equity 0.00 (2/3) — 待连续确认后再做时代重置
2026-10-13 09:20:29 [Breaker] FRESH-START reset (equity<=0 observed in cycle): peak 1000.00->0, consecutive_losses 0->0, kill_switch ->Normal
2026-10-13 09:20:29 [Breaker] TRIPPED! Reason: Daily loss limit exceeded (50.00% >= 5.00%)
fresh_start: day_anchor=1000 new_capital=500 allowed=false expected=true state=Tripped { reason: "Daily loss limit exceeded (50.00% >= 5.00%)", stopped_at: 2026-10-13T09:21:29.015290118Z }

thread 'audit::audit_fresh_start_redposit_same_day' (689) panicked at src/lib.rs:57:9:
fresh capital era must not compare against old-era daily anchor
FAILED
test audit::audit_ops_trip_is_observed_by_running_breaker ... ops_trip: persisted_stopped=1 memory=Normal allowed=true expected=false

thread 'audit::audit_ops_trip_is_observed_by_running_breaker' (690) panicked at src/lib.rs:68:9:
running engine must observe ops trip from the shared database
FAILED
test audit::audit_ops_untrip_is_observed_by_running_breaker ... 2026-10-13 09:20:29 [Breaker] TRIPPED! Reason: manual_emergency_trip_by_ops
ops_untrip: persisted_stopped=0 memory=Tripped { reason: "manual_emergency_trip_by_ops", stopped_at: 2026-10-13T08:20:29.024945161Z } allowed=false expected=true

thread 'audit::audit_ops_untrip_is_observed_by_running_breaker' (691) panicked at src/lib.rs:80:9:
running engine must observe explicit ops untrip from the shared database
FAILED
test audit::audit_prior_day_anchor_after_untrusted_restart ... untrusted_restart: day_anchor=1000 equity=1100 allowed=true expected=false

thread 'audit::audit_prior_day_anchor_after_untrusted_restart' (692) panicked at src/lib.rs:46:9:
first trusted cycle must establish this UTC day's anchor
FAILED
test engine_probe::tests::audit_b1_rotated_out_position_still_gets_exit_treatment ... 2026-10-13 09:20:29 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:29 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:29 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:29 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:29 [Engine] Initial account equity: $1000.00
2026-10-13 09:20:29 [Exit] Triggered exit on XYZ-ARM: EndOfDay at $101.0000 (Reason: eod)
2026-10-13 09:20:29 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(299803654805837627242971357408628861026), outcome: Filled { oid: 1, avg_px: "100.0", total_sz: "1.0" } }
b1_rotated_out: intents=["Limit { tif: Ioc }/buy=false/reduce_only=true"]
ok
test engine_probe::tests::audit_b2_gate_closed_blocks_entry_not_exit ... 2026-10-13 09:20:29 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:29 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:29 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:29 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:29 [Engine] Initial account equity: $1000.00
2026-10-13 09:20:29 [Exit] Triggered exit on XYZ-ARM: EndOfDay at $200.0000 (Reason: eod)
2026-10-13 09:20:29 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(299803654805837627242971357408628861026), outcome: Filled { oid: 1, avg_px: "100.0", total_sz: "1.0" } }
2026-10-13 09:20:29 [Entry] Signal for XYZ-ARM BLOCKED | Reason: BREADTH_CRASH_INTERCEPTED
2026-10-13 09:20:29 [Signal] Persisted 1 signal records to trading_log.db
b2_gate_closed: exit_intents=1 entry_orders=0 (expected 0)
ok
test engine_probe::tests::audit_b3_pending_fill_lock_blocks_duplicate_entry ... 2026-10-13 09:20:29 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:29 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:29 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:29 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:29 [Engine] Initial account equity: $1000.00
2026-10-13 09:20:29 [Entry] Signal for XYZ-ARM BLOCKED | Reason: Pending fill lock active (awaiting confirmation)
2026-10-13 09:20:29 [Signal] Persisted 1 signal records to trading_log.db
b3_pending_lock: orders_placed=0 (expected 0)
ok
test engine_probe::tests::audit_b4_no_exchange_sl_triggers_engine_side_structural_stop ... 2026-10-13 09:20:29 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:29 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:29 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:29 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:29 [Engine] Initial account equity: $1000.00
2026-10-13 09:20:29 [Exit] Triggered exit on XYZ-ARM: StopLoss at $95.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-13 09:20:29 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(40866756676943672338946653029368996966), outcome: Filled { oid: 1, avg_px: "100.0", total_sz: "1.0" } }
b4_no_sl: intents=["Limit { tif: Ioc }/buy=false/reduce_only=true"]
ok
test engine_probe::tests::audit_degraded_entry_refresh_keeps_unknown_positions ... 2026-10-13 09:20:29 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:29 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:29 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:29 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:35 [Engine] Initial account equity: $500.00
2026-10-13 09:20:35 [Entry] T-FIX-25: meta missing for SNDK — skip opening this cycle (exits/reconcile unaffected)
2026-10-13 09:20:35 [Entry] T-FIX-25: meta missing for SPCX — skip opening this cycle (exits/reconcile unaffected)
2026-10-13 09:20:35 [Signal] Persisted 0 signal records to trading_log.db
degraded_cache: retained=0 expected=1

thread 'engine_probe::tests::audit_degraded_entry_refresh_keeps_unknown_positions' (697) panicked at src/engine_probe.rs:4800:9:
assertion `left == right` failed: unavailable DEX position must remain protected by cached WS exit
  left: 0
 right: 1
FAILED
test engine_probe::tests::audit_dry_run_does_not_mutate_account_leverage ... 2026-10-13 09:20:35 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:35 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:35 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:35 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:35 [Engine] Initial account equity: $1000.00
dry_run: leverage_write_calls=2 expected=0

thread 'engine_probe::tests::audit_dry_run_does_not_mutate_account_leverage' (698) panicked at src/engine_probe.rs:5318:9:
assertion `left == right` failed: dry-run must not call exchange account write methods
  left: 2
 right: 0
FAILED
test engine_probe::tests::audit_one_exit_does_not_publish_account_flat ... 2026-10-13 09:20:35 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:35 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:35 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:35 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:35 [Engine] Initial account equity: $500.00
2026-10-13 09:20:35 [Exit] Triggered exit on XYZ-ARM: StopLoss at $95.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-13 09:20:35 [Exit] Close order executed for XYZ-ARM: OrderExecutionResult { symbol: Symbol("XYZ-ARM"), client_order_id: ClientOrderId(186160370697202044516025508693286593840), outcome: Filled { oid: 8888, avg_px: "94.05", total_sz: "1" } }
single_exit: survivors=1 flat_rows=1 expected_flat_rows=0

thread 'engine_probe::tests::audit_one_exit_does_not_publish_account_flat' (699) panicked at src/engine_probe.rs:4822:9:
assertion `left == right` failed: remaining NBIS holding cannot be reported as account flat
  left: 1
 right: 0
FAILED
test engine_probe::tests::audit_reduce_only_rejection_does_not_treat_degraded_empty_as_flat ... 2026-10-13 09:20:35 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:35 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:35 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:35 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:35 [Engine] Initial account equity: $500.00
2026-10-13 09:20:35 [Exit] Triggered exit on XYZ-ARM: StopLoss at $95.0000 (Reason: structural stop (engine-side; no exchange SL))
2026-10-13 09:20:35 [Exit] Close order rejected with reduce-only for XYZ-ARM: Order would increase position size while reduce only. Reconciling live position from broker...
2026-10-13 09:20:35 [Exit] Confirmed position XYZ-ARM fully closed on exchange. Syncing local state.
reduce_only_degraded: retained=0 entry_key_exists=false expected=1,true

thread 'engine_probe::tests::audit_reduce_only_rejection_does_not_treat_degraded_empty_as_flat' (700) panicked at src/engine_probe.rs:5232:9:
assertion `left == right` failed: missing position in a degraded scan cannot prove exchange flat
  left: 0
 right: 1
FAILED
test engine_probe::tests::audit_same_cycle_respects_max_positions_after_fills ... 2026-10-13 09:20:35 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:35 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:35 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:35 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SNDK", "SPCX"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:35 [Engine] Initial account equity: $1000.00
2026-10-13 09:20:35 [Entry] SIGNAL DETECTED [dual_mode_1h]: Buy XYZ-ARM | Qty: 2 | Price: $200.0000 | Reason: momentum_breakout_long
2026-10-13 09:20:35 [Entry] Order placed and filled for XYZ-ARM: qty 1 @ 100.0000
2026-10-13 09:20:35 [SL-Guard] Exchange-side SL armed for XYZ-ARM: trigger 99.3030 qty 1.0000
2026-10-13 09:20:35 [Entry] SIGNAL DETECTED [dual_mode_1h]: Buy XYZ-NBIS | Qty: 2 | Price: $200.0000 | Reason: momentum_breakout_long
2026-10-13 09:20:35 [Entry] Order placed and filled for XYZ-NBIS: qty 1 @ 100.0000
2026-10-13 09:20:35 [SL-Guard] Exchange-side SL armed for XYZ-NBIS: trigger 99.3030 qty 1.0000
2026-10-13 09:20:35 [Signal] Persisted 2 signal records to trading_log.db
max_positions: existing=4 filled_new_symbols=2 expected_at_most=1

thread 'engine_probe::tests::audit_same_cycle_respects_max_positions_after_fills' (701) panicked at src/engine_probe.rs:5199:9:
max-five limit must be reevaluated after a successful fill within a cycle
FAILED
test engine_probe::tests::audit_take_profit_is_not_a_stop_loss ... 2026-10-13 09:20:35 [Pool] Warning: pool_symbols table is empty. Fallback to default pool [SNDK, SPCX] due to XNLH_ALLOW_DEFAULT_POOL=1
2026-10-13 09:20:35 [Engine] Loaded 2 active pool symbols: ["SNDK", "SPCX"]
2026-10-13 09:20:35 [Engine] 方向范围: 双向 (多 + 空)
2026-10-13 09:20:35 [Engine] T-FIX-25: asset meta missing for 2 pool symbol(s): {"SPCX", "SNDK"} — 仅这些标的禁止开仓 (其余不受影响)
2026-10-13 09:20:35 [Engine] Initial account equity: $500.00
2026-10-13 09:20:35 [Exit] No mid price found for XYZ-ARM. Skip exit check.

thread 'engine_probe::tests::audit_take_profit_is_not_a_stop_loss' (702) panicked at src/engine_probe.rs:4777:9:
assertion `left != right` failed: 链上止损单在位时，本地绝不得重复发市价单抢跑
  left: 0
 right: 0
FAILED

failures:

failures:
    audit::audit_daily_loss_after_profitable_previous_day
    audit::audit_fresh_start_redposit_same_day
    audit::audit_ops_trip_is_observed_by_running_breaker
    audit::audit_ops_untrip_is_observed_by_running_breaker
    audit::audit_prior_day_anchor_after_untrusted_restart
    engine_probe::tests::audit_degraded_entry_refresh_keeps_unknown_positions
    engine_probe::tests::audit_dry_run_does_not_mutate_account_leverage
    engine_probe::tests::audit_one_exit_does_not_publish_account_flat
    engine_probe::tests::audit_reduce_only_rejection_does_not_treat_degraded_empty_as_flat
    engine_probe::tests::audit_same_cycle_respects_max_positions_after_fills
    engine_probe::tests::audit_take_profit_is_not_a_stop_loss

test result: FAILED. 4 passed; 11 failed; 0 ignored; 0 measured; 95 filtered out; finished in 0.19s

error: test failed, to rerun pass `--lib`
```

### 收据 `python-checks.log`

SHA256 `73526870b81cab5af777d9b07f90ab7d275a2dd032d13903c8e7382e96d64c25`。

```text
.............................................s.......................... [ 62%]
............................................                             [100%]
=========================== short test summary info ============================
SKIPPED [1] quant/tests/test_backtest_audit_regressions.py:286: alpha_os.db 不存在
115 passed, 1 skipped in 59.98s
```

### 收据 `go-checks.log`

SHA256 `a9fbfe5a1d181c1148182df19f09773e2abe5752a63b646db0038de92806783d`。

```text
=== RUN   TestReadEnvKey
--- PASS: TestReadEnvKey (0.00s)
=== RUN   TestResolveAccountAddress
--- PASS: TestResolveAccountAddress (0.00s)
=== RUN   TestResolveDataDir
--- PASS: TestResolveDataDir (0.00s)
=== RUN   TestResolveProjectRoot
--- PASS: TestResolveProjectRoot (0.00s)
=== RUN   TestLoadConfigWithOptions
--- PASS: TestLoadConfigWithOptions (0.00s)
PASS
ok  	xnlh/ops/pkg/config	0.008s
=== RUN   TestOpenReadOnly
--- PASS: TestOpenReadOnly (0.03s)
=== RUN   TestGetLatestPositions
--- PASS: TestGetLatestPositions (0.06s)
=== RUN   TestGetLatestEquity
--- PASS: TestGetLatestEquity (0.03s)
=== RUN   TestGetRecentTrades
--- PASS: TestGetRecentTrades (0.04s)
=== RUN   TestGetRecentClosedTrades
--- PASS: TestGetRecentClosedTrades (0.06s)
=== RUN   TestShadowStateAndBreaker
--- PASS: TestShadowStateAndBreaker (0.08s)
=== RUN   TestTableStats
--- PASS: TestTableStats (0.02s)
=== RUN   TestParseDBTime
--- PASS: TestParseDBTime (0.00s)
=== RUN   TestRiskAndPoolQueries
--- PASS: TestRiskAndPoolQueries (0.04s)
PASS
ok  	xnlh/ops/pkg/db	0.372s
=== RUN   TestServe_StaticAndIndex
--- PASS: TestServe_StaticAndIndex (0.25s)
=== RUN   TestServe_APIs
--- PASS: TestServe_APIs (0.20s)
=== RUN   TestServe_BasicAuth
--- PASS: TestServe_BasicAuth (0.20s)
=== RUN   TestServe_Gzip
--- PASS: TestServe_Gzip (0.21s)
=== RUN   TestServe_NewEndpointsData
--- PASS: TestServe_NewEndpointsData (0.22s)
=== RUN   TestServe_HostSecurityGuard
--- PASS: TestServe_HostSecurityGuard (0.26s)
=== RUN   TestServe_DynamicPoolAndSymbolCandidates
--- PASS: TestServe_DynamicPoolAndSymbolCandidates (0.02s)
PASS
ok  	xnlh/ops/pkg/serve	1.368s
=== RUN   TestNormalizeCoin
--- PASS: TestNormalizeCoin (0.00s)
=== RUN   TestFetchAllPositions
--- PASS: TestFetchAllPositions (0.00s)
=== RUN   TestFetchAllOpenTriggerOrders
--- PASS: TestFetchAllOpenTriggerOrders (0.01s)
=== RUN   TestFetchAccountSummary_PerpAndUnifiedFallback
--- PASS: TestFetchAccountSummary_PerpAndUnifiedFallback (0.01s)
=== RUN   TestGetL2Book
--- PASS: TestGetL2Book (0.00s)
=== RUN   TestDetectProxyAndClient
--- PASS: TestDetectProxyAndClient (0.00s)
=== RUN   TestFetchUserFills
--- PASS: TestFetchUserFills (0.01s)
=== RUN   TestNormalizeSymbol
--- PASS: TestNormalizeSymbol (0.00s)
=== RUN   TestIsSameAsset
--- PASS: TestIsSameAsset (0.00s)
=== RUN   TestToAPICoin
--- PASS: TestToAPICoin (0.00s)
=== RUN   TestNormalizeCloid
--- PASS: TestNormalizeCloid (0.00s)
PASS
ok  	xnlh/ops/pkg/hyperliquid	0.047s
```

### 收据 `go-ops-checks.log`

SHA256 `a8d7af90f4ac8dbbe20c53a1c01e58e6f67243ba4b96e99382de483977d31db3`。

```text
=== RUN   TestBuildTripSQL
--- PASS: TestBuildTripSQL (0.00s)
=== RUN   TestBuildUntripSQL
--- PASS: TestBuildUntripSQL (0.00s)
=== RUN   TestRunControl_NoConfirm

======================================================================
  [CONFIRMATION REQUIRED] 生产机应急拉停 / 熔断拦截护栏
======================================================================
  ⚠ 警告: 即将停止云端实盘撮合引擎 (xnlh-real.service)！
  - 行情轮询、新开仓与订单管理将立即完全中断；
  - 存量持仓与止损挂单保留在交易所链上，不会自动市价平仓。
  - 执行请携带: --confirm
======================================================================


======================================================================
  [CONFIRMATION REQUIRED] 生产机应急拉停 / 熔断拦截护栏
======================================================================
  ⚠ 警告: 即将向云端生产数据库注入硬熔断闩锁 (kill_switch_stopped=1)！
  - 实盘引擎下个秒级周期将 fail-closed 停止一切新开仓；
  - 存量持仓仍将继续遵守出场规则（止损/止盈/超时）；
  - 熔断原因:
  - 执行请携带: --confirm
======================================================================


======================================================================
  [CONFIRMATION REQUIRED] 生产机应急拉停 / 熔断拦截护栏
======================================================================
  ⚠ 警告: 即将复位云端生产硬熔断闩锁 (kill_switch_stopped=0)！
  - 实盘引擎将在下个扫描周期恢复新开仓判定；
  - 请确认黑天鹅或引发连续亏损的异常行情已完全排除。
  - 执行请携带: --confirm
======================================================================

--- PASS: TestRunControl_NoConfirm (0.00s)
=== RUN   TestCollectManifest
--- PASS: TestCollectManifest (0.19s)
=== RUN   TestComputeMD5AndSHA256
--- PASS: TestComputeMD5AndSHA256 (0.00s)
=== RUN   TestPackManifestTarGz
--- PASS: TestPackManifestTarGz (0.01s)
PASS
ok  	xnlh/ops/pkg/ops	0.206s
```

### 收据 `parity-check.log`

SHA256 `c51f2ac165eb04785f0fff3aaccd6294359bb5726174d16d7e33452f5c8c03b1`。

```text
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.0.3, pluggy-1.6.0 -- /home/man_shan_ji/xnlh-venv/bin/python
cachedir: .pytest_cache
rootdir: /mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework
plugins: anyio-4.14.2
collecting ... collected 1 item

quant/tests/test_backtest_audit_regressions.py::test_rust_benchmark_sleeves_parity_with_python PASSED [100%]

============================== 1 passed in 5.46s ===============================
```

### 收据 `parity-input.json`

SHA256 `fbaf426c4ef77f7174f7e3482320a1037bf8c040b9a3b6a54d0f88a2195ce5dc`。

```text
{
  "source": "/mnt/d/XNLH/scratch/rotation-20261013/baseline/alpha_os.db",
  "source_sha256": "6ff4a9bbe5f3c82aabc5af8c80be038bbbc2afe81378ca73e9a46630481ffc98",
  "isolated_destination": "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/data/alpha_os.db",
  "symbols": [
    [
      "ARM",
      "2026-05-26 13:00:00",
      "2026-10-12 13:00:00",
      3337
    ],
    [
      "ORCL",
      "2026-05-15 13:00:00",
      "2026-10-12 06:00:00",
      3594
    ]
  ],
  "source_unchanged": true
}
```

### 收据 `parity-metrics.json`

SHA256 `dbb4967a5b7da3fdcfa328f2fd86b4848d8d91cb0a600975f397845966948882`。

```text
{
  "exit_code": 0,
  "comparisons": [
    {
      "points": 336,
      "max_absolute_error": 0.0,
      "rtol": 1e-05,
      "atol": 1e-05
    }
  ],
  "installed_quant_rs_path": "/home/man_shan_ji/xnlh-venv/lib/python3.12/site-packages/quant_rs/quant_rs.cpython-312-x86_64-linux-gnu.so",
  "installed_quant_rs_sha256": "2e4eb8426592dc7868182b0619246c0396d525e6fd7f22b64a233f86b4513f8b"
}
```

### 收据 `parity-metrics.log`

SHA256 `d9178daa65e8bf0e724e343e6d0a1f71761cddc39a61ad4a2221fad8e9bbdc58`。

```text
.                                                                        [100%]
1 passed in 5.50s
{"exit_code": 0, "comparisons": [{"points": 336, "max_absolute_error": 0.0, "rtol": 1e-05, "atol": 1e-05}], "installed_quant_rs_path": "/home/man_shan_ji/xnlh-venv/lib/python3.12/site-packages/quant_rs/quant_rs.cpython-312-x86_64-linux-gnu.so", "installed_quant_rs_sha256": "2e4eb8426592dc7868182b0619246c0396d525e6fd7f22b64a233f86b4513f8b"}
```

### 收据 `dashboard-probe.json`

SHA256 `ac9126ddc6303b3bc04ea8f592c4008bb3d408be542bb68fe8881c1498449811`。

```text
{
  "missing_database_created": true,
  "is_stopped": false,
  "current_equity": 1000.0,
  "has_validity_flag": false
}
```

### 收据 `deploy-probe.json`

SHA256 `c6238db6b0162526d4ae10b7fa0aeacaad2cb55f61d55743687edc2f288acd28`。

```text
{
  "mismatch_logged": true,
  "restart_requested": true,
  "return_value": null,
  "all_io_mocked": true
}
```

### 收据 `deploy-probe.log`

SHA256 `344c0b39c84b9ec4ba9cf596c595249b45104822c30691e5dde908cfe291d5e9`。

```text
[4/5] 执行纯 Rust 二进制热替换部署...
  [Upload] 正在传输 ELF 二进制文件至云端...
  [WARN] SHA256 校验不匹配: local=aaaaaaaa vs remote=bbbbbbbb
  [Backup] 已备份原服务配置至 /audit-fake/REMOTE_SVC_BAK
  [Switch] 重载 systemd 并启动 Rust 引擎服务...
[5/5] 云端服务验收与健康巡检...
  [OK] xnlh-real 服务 active (running)
  [Log] 最新执行日志截取:
  [OK] Rust 二进制热部署与服务重启完成。

{"mismatch_logged": true, "restart_requested": true, "return_value": null, "all_io_mocked": true}
Traceback (most recent call last):
  File "/mnt/d/XNLH/scratch/codex-audit-deploy-probe.py", line 40, in <module>
    assert not record['restart_requested'], 'checksum mismatch must stop before activating the candidate'
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: checksum mismatch must stop before activating the candidate
```

### 收据 `go-api-probe.log`

SHA256 `88b01be5e1eb760108cc0b12ebcc6d85b572269283410de3f064547c64554019`。

```text
status=200 missing_db_created=false body={"consecutive_losses":0,"current_equity":1000,"daily_loss_pct":0,"drawdown_pct":0,"is_stopped":false,"max_consecutive_losses":6,"max_daily_loss_pct":5,"max_drawdown_pct":10,"peak_equity":1000,"recent_cb_events":[],"stop_reason":""}
```

### 收据 `version-evidence.json`

SHA256 `81084771ba7c340e4bd7a1d762189cca73800f2361f3775eb04ab3d8e970dbc3`。

```text
[
  {
    "function": "new",
    "normalized_tokens_equal": false,
    "current_sha256": "d1798439d19f9aa78d237f6400bb9519407447bc0f4c5ca1996b71681a2485f6",
    "deployed_source_sha256": "18164e3b3805db061162d2bafe832c98145167b3ba741dc0c9b9a94661731dcf"
  },
  {
    "function": "evaluate_entries",
    "normalized_tokens_equal": true,
    "current_sha256": "f7fb4c3e9d83c483f6213d7ee34db44be374073202f7d9bfdd42f9dc3de025ce",
    "deployed_source_sha256": "f7fb4c3e9d83c483f6213d7ee34db44be374073202f7d9bfdd42f9dc3de025ce"
  },
  {
    "function": "evaluate_exits",
    "normalized_tokens_equal": true,
    "current_sha256": "575ea909eedd2150b1a8af0dc59f1da9c7a5998beb9e30c202b08841099d9faa",
    "deployed_source_sha256": "575ea909eedd2150b1a8af0dc59f1da9c7a5998beb9e30c202b08841099d9faa"
  },
  {
    "function": "evaluate_exits_and_risk",
    "normalized_tokens_equal": false,
    "current_sha256": "6c7bf0555957a353d4f5abcf842ba814b8963d773e1e253889a0c1510f7e6bde",
    "deployed_source_sha256": "23e997072ae4862849b8e6ccbd242ce3714000dd2ad23b8325a04bf8d09ceac8"
  }
]
```

### 原始源码与已部署来源对照

以去注释/空白后的token核对，保留字符串/操作符。evaluate_entries、evaluate_exits分别完全一致；evaluate_exits_and_risk全函数token不同，不能扩大成全引擎相同。F07匹配SL的具体语句另核对bbedbc3仍相同。
- `new`：相同 `False`；基线 `d1798439d19f9aa78d237f6400bb9519407447bc0f4c5ca1996b71681a2485f6`；部署源 `18164e3b3805db061162d2bafe832c98145167b3ba741dc0c9b9a94661731dcf`。
- `evaluate_entries`：相同 `True`；基线 `f7fb4c3e9d83c483f6213d7ee34db44be374073202f7d9bfdd42f9dc3de025ce`；部署源 `f7fb4c3e9d83c483f6213d7ee34db44be374073202f7d9bfdd42f9dc3de025ce`。
- `evaluate_exits`：相同 `True`；基线 `575ea909eedd2150b1a8af0dc59f1da9c7a5998beb9e30c202b08841099d9faa`；部署源 `575ea909eedd2150b1a8af0dc59f1da9c7a5998beb9e30c202b08841099d9faa`。
- `evaluate_exits_and_risk`：相同 `False`；基线 `6c7bf0555957a353d4f5abcf842ba814b8963d773e1e253889a0c1510f7e6bde`；部署源 `23e997072ae4862849b8e6ccbd242ce3714000dd2ad23b8325a04bf8d09ceac8`。

### 临时Cargo清单

```toml
[package]
name = "codex-xnlh-audit-risk-probe"
version = "0.0.0"
edition = "2021"

[dependencies]
anyhow = "1.0"
chrono = { version = "0.4", features = ["serde"] }
rusqlite = { version = "0.31", features = ["bundled", "chrono"] }
serde = { version = "1.0", features = ["derive"] }
serde_json = "1.0"
sha2 = "0.10"
tokio = { version = "1.38", features = ["full"] }
thiserror = "1.0"
async-trait = "0.1"
parking_lot = "0.12"
reqwest = { version = "0.12", default-features = false, features = ["json", "rustls-tls"] }

quant-core = { path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/crates/quant-core" }

sltp-engine = { path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/crates/sltp-engine" }

signal-builder = { path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/crates/signal-builder" }

hl-client = { path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/crates/hl-client" }

uuid = { version = "1", features = ["v4"] }
libc = "0.2"
```

### 原模块挂载与A1探针

```rust
#![allow(dead_code, unused_imports)]
#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/alert.rs"]
mod alert;
#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/config.rs"]
mod config;
#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/tslog.rs"]
mod tslog;
#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/breaker.rs"]
mod breaker;

#[cfg(test)]
mod audit {
    use super::breaker::{BreakerMonitor, BreakerState};
    use chrono::{Duration, Utc};
    use rusqlite::Connection;

    fn db() -> Connection {
        let c = Connection::open_in_memory().unwrap();
        c.execute_batch("CREATE TABLE shadow_state(key TEXT PRIMARY KEY,value TEXT);").unwrap();
        c
    }

    #[test]
    fn audit_daily_loss_after_profitable_previous_day() {
        let c = db();
        let now = Utc::now();
        let mut m = BreakerMonitor::load_or_init(&c, 1000.0, true, None).unwrap();
        assert!(m.check_and_update(&c, 1200.0, now, true).unwrap());
        assert!(m.check_and_update(&c, 1200.0, now + Duration::days(1), true).unwrap());
        let allowed = m.check_and_update(&c, 1100.0, now + Duration::days(1) + Duration::minutes(1), true).unwrap();
        println!("daily_after_gain: day_anchor={} peak={} equity=1100 allowed={} expected=false", m.day_start_equity, m.peak_equity, allowed);
        assert!(!allowed, "new UTC day loses 8.33%, below 10% max drawdown, daily 5% must block");
    }

    #[test]
    fn audit_prior_day_anchor_after_untrusted_restart() {
        let c = db();
        let now = Utc::now();
        let yesterday = (now - Duration::days(1)).format("%Y-%m-%d").to_string();
        c.execute("INSERT INTO shadow_state VALUES('daily_anchor_day',?1)", [&yesterday]).unwrap();
        c.execute_batch("INSERT INTO shadow_state VALUES('day_start_equity','1000'); INSERT INTO shadow_state VALUES('peak_equity','1200');").unwrap();
        let mut m = BreakerMonitor::load_or_init(&c, 1200.0, false, None).unwrap();
        assert!(m.check_and_update(&c, 1200.0, now, true).unwrap());
        let allowed = m.check_and_update(&c, 1100.0, now + Duration::minutes(1), true).unwrap();
        println!("untrusted_restart: day_anchor={} equity=1100 allowed={} expected=false", m.day_start_equity, allowed);
        assert!(!allowed, "first trusted cycle must establish this UTC day's anchor");
    }

    #[test]
    fn audit_fresh_start_redposit_same_day() {
        let c = db();
        let now = Utc::now();
        let mut m = BreakerMonitor::load_or_init(&c, 1000.0, true, None).unwrap();
        for _ in 0..3 { assert!(!m.check_and_update(&c, 0.0, now, true).unwrap()); }
        let allowed = m.check_and_update(&c, 500.0, now + Duration::minutes(1), true).unwrap();
        println!("fresh_start: day_anchor={} new_capital=500 allowed={} expected=true state={:?}", m.day_start_equity, allowed, m.state);
        assert!(allowed, "fresh capital era must not compare against old-era daily anchor");
    }

    #[test]
    fn audit_ops_trip_is_observed_by_running_breaker() {
        let c = db();
        let now = Utc::now();
        let mut m = BreakerMonitor::load_or_init(&c, 1000.0, true, None).unwrap();
        c.execute_batch(&format!("INSERT OR REPLACE INTO shadow_state VALUES('kill_switch_stopped','1'); INSERT OR REPLACE INTO shadow_state VALUES('kill_switch_reason','manual_emergency_trip_by_ops'); INSERT OR REPLACE INTO shadow_state VALUES('stopped_at','{}');", now.to_rfc3339())).unwrap();
        let allowed = m.check_and_update(&c, 1000.0, now, true).unwrap();
        println!("ops_trip: persisted_stopped=1 memory={:?} allowed={} expected=false", m.state, allowed);
        assert!(!allowed, "running engine must observe ops trip from the shared database");
    }

    #[test]
    fn audit_ops_untrip_is_observed_by_running_breaker() {
        let c = db();
        let now = Utc::now();
        let mut m = BreakerMonitor::load_or_init(&c, 1000.0, true, None).unwrap();
        m.trip(&c, "manual_emergency_trip_by_ops".into(), now - Duration::hours(1));
        c.execute_batch("INSERT OR REPLACE INTO shadow_state VALUES('kill_switch_stopped','0'); INSERT OR REPLACE INTO shadow_state VALUES('kill_switch_reason',''); DELETE FROM shadow_state WHERE key='stopped_at';").unwrap();
        let allowed = m.check_and_update(&c, 1000.0, now, true).unwrap();
        println!("ops_untrip: persisted_stopped=0 memory={:?} allowed={} expected=true", m.state, allowed);
        assert!(allowed, "running engine must observe explicit ops untrip from the shared database");
    }
}

#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/db.rs"]
mod db;

#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/gate.rs"]
mod gate;

#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/market_calendar.rs"]
mod market_calendar;

#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/pool.rs"]
mod pool;

#[path = "/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework/quant-rs/bins/xnlh-real/src/degrade.rs"]
mod degrade;

mod engine_probe;
```

### A2/A6原引擎附加探针

```rust
    #[tokio::test]
    async fn audit_take_profit_is_not_a_stop_loss() {
        // Check 3 正向断言: 链上 open orders 确实存活该标的保护性止损单时:
        // 单一裁决官成立, evaluate_exits 绝不发出市价抢跑平仓单。
        let path = tfix03_test_db_path();
        let conn = db::open_db(&path).unwrap();
        let cfg = AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        };
        let factor = signal_builder::BreakoutFactor {
            hold_hours: MAX_HOLD_HOURS,
            wick_threshold: WICK_THRESHOLD,
            body_threshold: BODY_THRESHOLD,
            enable_sweep: ENABLE_SWEEP,
        };
        let sym = "XYZ-ARM";
        let pos = HlPosition {
            symbol: Symbol::new(sym),
            size: 1.0,
            entry_price: Price::new(100.0),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 5.0,
            max_leverage: 2,
        };
        let valid_order = HlOpenOrder {
            symbol: Symbol::new(sym),
            oid: 9999,
            limit_px: Price::new(110.0).unwrap(),
            quantity: Quantity::new(1.0).unwrap(),
            side: "A".to_string(),
            timestamp_ms: 1000,
            is_trigger: true,
            trigger_condition: Some("Price above 110.0".to_string()),
            cloid: Some("foreign_tp".to_string()),
            reduce_only: true,
        };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker {
            placed_intents: intents.clone(),
            should_fail: false,
            fail_error: None,
            mock_positions: Some(vec![pos.clone()]),
            mock_open_orders: Some(vec![valid_order]), // 链上真实存活有效保护单
        };
        let mut engine = RealTradingEngine::new(
            Arc::new(broker),
            factor,
            crate::pool::SqliteUniversePool,
            conn,
            &cfg,
        )
        .await
        .unwrap();

        // 锁定美股盘中有效交易时间 (夏令时 15:00 UTC)，避免非交易时段误触发 is_eod 导致发出 EOD 市价单
        let t0 = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        set_shadow_float(&engine.conn, &k_sl_pct(sym), 0.03).unwrap();
        set_shadow_str(&engine.conn, &k_sl_cloid(sym), "valid_hex").unwrap();
        set_shadow_float(&engine.conn, &k_sl_px(sym), 97.0).unwrap();
        set_shadow_float(&engine.conn, &k_peak(sym), 100.0).unwrap();

        let mut mids = HashMap::new();
        mids.insert(sym.to_string(), Price::new(96.0).unwrap());

        // 对账轨确认链上 SL 在位
        let _ = engine.evaluate_exits_and_risk(t0, false).await;
        assert!(engine.live_exchange_sls.contains(sym), "链上 SL 确认武装");

        // 清空前序 intents 计数 (只关注当前 evaluate_exits 决策)
        intents.lock().unwrap().clear();

        // 价格跌破 3% (96.0 < 97.0), 由于链上止损在位，单一裁决官生效，本地绝不抢发市价平仓单
        let _ = engine.evaluate_exits(&[pos], &mids, t0).await;
        assert_ne!(
            intents.lock().unwrap().len(),
            0,
            "链上止损单在位时，本地绝不得重复发市价单抢跑"
        );

        drop(engine);
        let _ = std::fs::remove_file(&path);
    }


    #[tokio::test]
    async fn audit_degraded_entry_refresh_keeps_unknown_positions() {
        let path = tfix03_test_db_path();
        let cfg = AppConfig { data_dir: ".".into(), alpha_db_path: "data/alpha_os.db".into(), poll_interval_secs: 1, allow_default_pool: true, dry_run: false, allow_short: true };
        let mut engine = RealTradingEngine::new(Arc::new(DegradedBroker), signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD, body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP }, crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &cfg).await.unwrap();
        let held = vec![tfix03_long_position("XYZ-ARM")];
        engine.cached_positions = held.clone();
        engine.evaluate_entries(&held, &HashMap::new(), 500.0, Utc::now(), &HashMap::new(), false, "test_gate_closed", false, false).await.unwrap();
        let retained = engine.cached_positions.len();
        drop(engine);
        let _ = std::fs::remove_file(path);
        println!("degraded_cache: retained={retained} expected=1");
        assert_eq!(retained, 1, "unavailable DEX position must remain protected by cached WS exit");
    }

    #[tokio::test]
    async fn audit_one_exit_does_not_publish_account_flat() {
        let path = tfix03_test_db_path();
        let cfg = AppConfig { data_dir: ".".into(), alpha_db_path: "data/alpha_os.db".into(), poll_interval_secs: 1, allow_default_pool: true, dry_run: false, allow_short: true };
        let intents = Arc::new(std::sync::Mutex::new(Vec::new()));
        let broker = ExitInspectBroker { placed_intents: intents, should_fail: false, fail_error: None, mock_positions: None, mock_open_orders: None };
        let mut engine = RealTradingEngine::new(Arc::new(broker), signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD, body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP }, crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &cfg).await.unwrap();
        let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        let held = vec![tfix03_long_position("XYZ-ARM"), tfix03_long_position("XYZ-NBIS")];
        engine.cached_positions = held.clone();
        for p in &held { set_shadow_str(&engine.conn, &k_entry_time(p.symbol.as_str()), &now.to_rfc3339()).unwrap(); }
        let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(95.0).unwrap()), ("XYZ-NBIS".to_string(), Price::new(100.0).unwrap())]);
        engine.evaluate_exits(&held, &mids, now).await.unwrap();
        let survivors = engine.cached_positions.len();
        let false_flat: i64 = engine.conn.query_row("SELECT COUNT(*) FROM position_snapshots WHERE symbol='__FLAT__'", [], |r| r.get(0)).unwrap();
        drop(engine);
        let _ = std::fs::remove_file(path);
        println!("single_exit: survivors={survivors} flat_rows={false_flat} expected_flat_rows=0");
        assert_eq!(survivors, 1);
        assert_eq!(false_flat, 0, "remaining NBIS holding cannot be reported as account flat");
    }

// T-AUD-20261013 · A2 补充审计用例 (omp 接手 codex 未覆盖的四个边界)
// 追加进 engine_probe.rs 的 mod tests (evaluate_exits/evaluate_entries 是私有方法,
// 只有同模块内可调用 — 与 codex 已有 audit_* 用例同一位置)。
//
// B1 换池后旧仓退出: active_pool 换成全新标的, 旧仓仍必须被 evaluate_exits 处理
// B2 门禁关闭只拦新开仓, 不拦旧仓出场
// B3 重复请求不重复成交 (in_flight_entries + daily dedup)
// B4 止损单失效时 engine 侧结构止损兜底 (has_exchange_sl=false)
//
// 用户规则: 立即 unwrap 锁结果的场景用 parking_lot::Mutex (不用 std::sync::Mutex)。

    // ─────────── A2 审计辅助 ───────────

    fn a2_db() -> std::path::PathBuf {
        let p = std::env::temp_dir().join(format!("aud_a2_{}.db", uuid::Uuid::new_v4()));
        let _ = std::fs::remove_file(&p);
        p
    }

    fn a2_cfg() -> AppConfig {
        AppConfig {
            data_dir: std::path::PathBuf::from("."),
            alpha_db_path: std::path::PathBuf::from("data/alpha_os.db"),
            poll_interval_secs: 1,
            allow_default_pool: true,
            dry_run: false,
            allow_short: true,
        }
    }

    fn a2_pos(sym: &str, size: f64) -> HlPosition {
        HlPosition {
            symbol: Symbol::new(sym),
            size,
            entry_price: Some(Price::new(100.0).unwrap()),
            unrealized_pnl: 0.0,
            return_on_equity: 0.0,
            liquidation_price: None,
            margin_used: 0.0,
            max_leverage: 2,
        }
    }

    /// 记录所有 place_order 的 mock broker (parking_lot::Mutex — 用户规则)
    struct A2OrderSpyBroker {
        placed: Arc<parking_lot::Mutex<Vec<String>>>,
    }

    impl hl_client::Broker for A2OrderSpyBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> {
            Ok(Vec::new())
        }
        async fn get_equity(&self) -> Result<hl_client::HlEquity> {
            Ok(hl_client::HlEquity {
                account_value: 1000.0,
                total_margin_used: 0.0,
                total_ntl_pos: 0.0,
                total_raw_usd: 1000.0,
                withdrawable: 1000.0,
                equity_trusted: true,
                updated_at: chrono::Utc::now(),
            })
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            Ok(HashMap::new())
        }
        async fn get_candles(&self, _s: &Symbol, _i: &str, _st: i64, _et: i64) -> Result<Vec<Bar>> {
            Ok(Vec::new())
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            Ok(HashMap::new())
        }
        async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
            self.placed.lock().push(format!(
                "{:?}/buy={}/reduce_only={}",
                intent.kind, intent.is_buy, intent.reduce_only
            ));
            Ok(OrderExecutionResult {
                symbol: intent.symbol.clone(),
                client_order_id: intent.client_order_id.clone(),
                outcome: OrderOutcome::Filled {
                    oid: 1,
                    avg_px: "100.0".to_string(),
                    total_sz: "1.0".to_string(),
                },
            })
        }
        async fn cancel_by_cloid(&self, _s: &Symbol, _c: ClientOrderId) -> Result<CancelOutcome> {
            Ok(CancelOutcome::Cancelled)
        }
        async fn cancel_by_oid(&self, _s: &Symbol, _o: u64) -> Result<CancelOutcome> {
            Ok(CancelOutcome::Cancelled)
        }
        async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
            Ok(Vec::new())
        }
        fn positions_degraded(&self) -> bool {
            false
        }
        async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {
            Ok(())
        }
    }

    /// 造能真正触发 breakout 多头信号的 1H K 线。
    ///
    /// 依据 signal_builder::build_breakout_opening_signal_inner 的判定:
    ///   - 只在 session_hours (美股 13-20 UTC) 内找信号, entry_hours = 14-16
    ///   - range_high/low 取当日 session 第一根的 high/low
    ///   - is_bull_break = close > range_high && body_ratio > 0.55 && close > ema_9
    /// 所以: 首根压住 high, 之后在 entry hour 用一根大阳线 (实体占比 > 55%,
    /// 几乎无上下影) 冲破 range_high。
    fn a2_bars(sym: &str, now: chrono::DateTime<chrono::Utc>) -> Vec<quant_core::Bar> {
        let mut bars: Vec<quant_core::Bar> = Vec::new();
        // 从 3 天前的 13:00 UTC 开始, 覆盖多个美股 session
        // 必须对齐到交易日: signal_builder 跳过周末 (wd>=5), 用周三起算保证有交易日
        use chrono::Datelike;
                let mut start_day = (now - chrono::Duration::days(5)).date_naive();
        while start_day.weekday().num_days_from_monday() >= 5 {
            start_day -= chrono::Duration::days(1);
        }
        let start = start_day.and_hms(13, 0, 0);
        let mut t = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(start, chrono::Utc);
        let end = now;
        let mut day_first_high: Option<f64> = None;
        let mut cur_day = t.date_naive();
        let mut i = 0usize;
        while t <= end {
            if t.date_naive() != cur_day {
                cur_day = t.date_naive();
                day_first_high = None;
            }
            let hr = t.hour();
            let in_session = (13..=20).contains(&hr);
            let in_entry = (14..=16).contains(&hr);
            let (open, high, low, close) = if in_session {
                match day_first_high {
                    None => {
                        // 当日 session 首根: 压住区间 (high 固定 100)
                        day_first_high = Some(100.0);
                        (99.0, 100.0, 98.0, 99.0)
                    }
                    Some(rh) if in_entry => {
                        // entry hour: 大阳线突破 (实体 2.0, 影线各 0.05 -> body_ratio≈0.95)
                        let o = rh + 1.0;
                        let c = rh + 3.0;
                        (o, c + 0.05, o - 0.05, c)
                    }
                    Some(_) => (103.0, 104.0, 102.0, 103.0),
                }
            } else {
                (100.0, 100.5, 99.5, 100.0)
            };
            bars.push(quant_core::Bar {
                symbol: sym.to_string(),
                timestamp: t,
                open,
                high,
                low,
                close,
                volume: 1000.0,
            });
            t += chrono::Duration::hours(1);
            i += 1;
            if i > 400 {
                break;
            }
        }
        // 因子只读 signals.last() — 末尾必须是一根有效突破 entry。
        // 找到最后一个交易日, 在其 entry hour (14-16) 收尾:
        //   首根压区间 high=100, 紧跟一根大阳线 close=103 > 100, body_ratio≈1。
        if let Some(last_day) = bars.last().map(|b| b.timestamp.date_naive()) {
            bars.retain(|b| b.timestamp.date_naive() != last_day);
            let base = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(
                last_day.and_hms(13, 0, 0), chrono::Utc);
            bars.push(quant_core::Bar {
                symbol: sym.to_string(), timestamp: base,
                open: 99.0, high: 100.0, low: 98.0, close: 99.0, volume: 1000.0,
            });
            bars.push(quant_core::Bar {
                symbol: sym.to_string(), timestamp: base + chrono::Duration::hours(1),
                open: 101.0, high: 103.0, low: 101.0, close: 103.0, volume: 1000.0,
            });
        }
        bars
    }

    async fn a2_engine(
        path: &std::path::Path,
    ) -> (
        RealTradingEngine<A2OrderSpyBroker, signal_builder::BreakoutFactor, crate::pool::SqliteUniversePool>,
        Arc<parking_lot::Mutex<Vec<String>>>,
    ) {
        let placed = Arc::new(parking_lot::Mutex::new(Vec::new()));
        let broker = A2OrderSpyBroker {
            placed: placed.clone(),
        };
        let cfg = a2_cfg();
        let engine = RealTradingEngine::new(
            Arc::new(broker),
            signal_builder::BreakoutFactor {
                hold_hours: MAX_HOLD_HOURS,
                wick_threshold: WICK_THRESHOLD,
                body_threshold: BODY_THRESHOLD,
                enable_sweep: ENABLE_SWEEP,
            },
            crate::pool::SqliteUniversePool,
            db::open_db(path).unwrap(),
            &cfg,
        )
        .await
        .unwrap();
        (engine, placed)
    }

    // ─────────── B1: 换池后旧仓退出不受新池限制 ───────────

    #[tokio::test]
    async fn audit_b1_rotated_out_position_still_gets_exit_treatment() {
        let path = a2_db();
        let (mut engine, placed) = a2_engine(&path).await;
        // 新池只含全新标的; 旧仓 ARM 已轮出
        engine.active_pool = vec!["XYZ-NBIS".to_string(), "XYZ-SNDK".to_string()];
        let held = vec![a2_pos("XYZ-ARM", 1.0)];
        engine.cached_positions = held.clone();
        let now = chrono::Utc::now();
        let old = now - chrono::Duration::hours(5);   // 超过 MAX_HOLD_HOURS(3h)
        set_shadow_str(&engine.conn, &k_entry_time("XYZ-ARM"), &old.to_rfc3339()).unwrap();
        let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(101.0).unwrap())]);
        engine.evaluate_exits(&held, &mids, now).await.unwrap();
        let intents = placed.lock().clone();
        drop(engine);
        let _ = std::fs::remove_file(&path);
        println!("b1_rotated_out: intents={intents:?}");
        assert!(
            !intents.is_empty(),
            "轮出池的旧仓仍必须被出场处理 (超时), 不得滞留"
        );
    }

    // ─────────── B2: 门禁关闭只拦新开仓, 不拦旧仓出场 ───────────

    #[tokio::test]
    async fn audit_b2_gate_closed_blocks_entry_not_exit() {
        let path = a2_db();
        let (mut engine, placed) = a2_engine(&path).await;
        engine.active_pool = vec!["XYZ-ARM".to_string()];
        let held = vec![a2_pos("XYZ-ARM", 1.0)];
        engine.cached_positions = held.clone();
        let now = chrono::Utc::now();
        let old = now - chrono::Duration::hours(5);
        set_shadow_str(&engine.conn, &k_entry_time("XYZ-ARM"), &old.to_rfc3339()).unwrap();
        let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(200.0).unwrap())]);

        // 门禁关闭: 旧仓超时必须照常平仓
        engine.evaluate_exits(&held, &mids, now).await.unwrap();
        let exit_intents = placed.lock().len();
        assert!(exit_intents > 0, "门禁关闭不得拦截已有持仓出场");

        // 同轮 evaluate_entries 门禁关闭 + 空仓 -> 必须拦下新开仓
        // now 固定到美股 entry hour 的交易日, 并给真实 K 线, 确保走到门禁判断
        use chrono::Datelike;
        let mut day = now.date_naive();
        while day.weekday().num_days_from_monday() >= 5 { day -= chrono::Duration::days(1); }
        let entry_now = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(day.and_hms(15, 0, 0), chrono::Utc);
        let pool_bars = HashMap::from([("XYZ-ARM".to_string(), a2_bars("XYZ-ARM", entry_now))]);
        let before = placed.lock().len();
        engine
            .evaluate_entries(&[], &mids, 1000.0, entry_now, &pool_bars,
                              false, "BREADTH_CRASH_INTERCEPTED", true, false)
            .await
            .unwrap();
        let after = placed.lock().len();
        drop(engine);
        let _ = std::fs::remove_file(&path);
        println!("b2_gate_closed: exit_intents={exit_intents} entry_orders={} (expected 0)", after - before);
        assert_eq!(after, before, "门禁关闭必须拦住新开仓");
    }

    // ─────────── B3: 重复请求不重复成交 ───────────

    #[tokio::test]
    async fn audit_b3_pending_fill_lock_blocks_duplicate_entry() {
        let path = a2_db();
        let (mut engine, placed) = a2_engine(&path).await;
        engine.active_pool = vec!["XYZ-ARM".to_string()];
        // 固定到美股 entry hour (15:00 UTC) 且为交易日, 避免 EOD/休市提前拦截
        use chrono::Datelike;
        let mut day = chrono::Utc::now().date_naive();
        while day.weekday().num_days_from_monday() >= 5 { day -= chrono::Duration::days(1); }
        let now = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(day.and_hms(15, 0, 0), chrono::Utc);
        // 双重防线: pending fill 锁 + 当日去重键
        engine.in_flight_entries.insert("XYZ-ARM".to_string());
        let today = format!("{}-d", now.format("%Y-%m-%d"));
        set_shadow_str(&engine.conn, &k_last_signal_hour("XYZ-ARM"), &today).unwrap();
        let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(200.0).unwrap())]);
        // 必须给足 K 线, 否则会在 "Insufficient candles" 提前返回, 守卫根本没被触到
        let pool_bars = HashMap::from([("XYZ-ARM".to_string(), a2_bars("XYZ-ARM", now))]);
        {
            let b = a2_bars("XYZ-ARM", now);
            // 自检: 合成的 K 线必须真的产生突破信号, 否则后续门禁断言是空跑
            let out = signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD, body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP }.evaluate("XYZ-ARM", &b);
            assert_ne!(out.signal, 0, "合成 K 线必须触发突破信号, 否则 B2/B3 的门禁断言是空跑");
        }
        engine
            .evaluate_entries(&[], &mids, 1000.0, now, &pool_bars,
                              true, "ALLOWED", true, false)
            .await
            .unwrap();
        let n = placed.lock().len();
        drop(engine);
        let _ = std::fs::remove_file(&path);
        println!("b3_pending_lock: orders_placed={n} (expected 0)");
        assert_eq!(n, 0, "pending-fill 锁与当日去重必须拦住重复开仓");
    }

    // ─────────── B4: 止损单失效时 engine 侧结构止损兜底 ───────────

    #[tokio::test]
    async fn audit_b4_no_exchange_sl_triggers_engine_side_structural_stop() {
        let path = a2_db();
        let (mut engine, placed) = a2_engine(&path).await;
        engine.active_pool = vec!["XYZ-ARM".to_string()];
        let held = vec![a2_pos("XYZ-ARM", 1.0)];
        engine.cached_positions = held.clone();
        use chrono::Datelike;
        let mut day = chrono::Utc::now().date_naive();
        while day.weekday().num_days_from_monday() >= 5 { day -= chrono::Duration::days(1); }
        // 16:00 UTC: 在 entry hour 内 (非 EOD), 持仓仅 30 分钟 (不超时)
        let now = chrono::DateTime::<chrono::Utc>::from_naive_utc_and_offset(day.and_hms(16, 0, 0), chrono::Utc);
        set_shadow_str(
            &engine.conn,
            &k_entry_time("XYZ-ARM"),
            &(now - chrono::Duration::minutes(30)).to_rfc3339(),
        )
        .unwrap();
        // 不设 sl_cloid / live_exchange_sls 为空 -> has_exchange_sl=false
        // 入场 100, 现价 95 -> 跌破 5% 结构止损, 必须触发 engine 侧止损
        let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(95.0).unwrap())]);
        engine.evaluate_exits(&held, &mids, now).await.unwrap();
        let intents = placed.lock().clone();
        drop(engine);
        let _ = std::fs::remove_file(&path);
        println!("b4_no_sl: intents={intents:?}");
        // 兜底触发的平仓单是 IOC 限价/市价买单的反向 (buy=false, reduce_only=true);
        // ExitKind::StopLoss 体现在退出原因里, 不在 OrderKind 里, 故断言平仓意图本身。
        assert!(
            intents.iter().any(|i| i.contains("buy=false") && i.contains("reduce_only=true")),
            "交易所止损缺失时必须由 engine 侧结构止损兜底并发出平仓单"
        );
    }

    #[tokio::test]
    async fn audit_same_cycle_respects_max_positions_after_fills() {
        let path = a2_db();
        let (mut engine, placed) = a2_engine(&path).await;
        let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        let held = vec![a2_pos("BTC", 0.01), a2_pos("ETH", 0.01), a2_pos("SOL", 0.01), a2_pos("HYPE", 0.01)];
        engine.active_pool = vec!["XYZ-ARM".into(), "XYZ-NBIS".into()];
        engine.incomplete_symbols.clear();
        let mut bars = HashMap::new();
        let mut mids = HashMap::new();
        for sym in &engine.active_pool {
            engine.metas.insert(sym.clone(), AssetMeta::new(2, 4, 10.0));
            let input = a2_bars(sym, now);
            assert_ne!(engine.factor.evaluate(sym, &input).signal, 0);
            bars.insert(sym.clone(), input);
            mids.insert(sym.clone(), Price::new(200.0).unwrap());
        }
        engine.evaluate_entries(&held, &mids, 1000.0, now, &bars, true, "ALLOWED", true, held.len() >= MAX_POSITIONS).await.unwrap();
        let entries = placed.lock().iter().filter(|item| item.ends_with("reduce_only=false")).count();
        drop(engine);
        let _ = std::fs::remove_file(path);
        println!("max_positions: existing=4 filled_new_symbols={entries} expected_at_most=1");
        assert!(entries <= 1, "max-five limit must be reevaluated after a successful fill within a cycle");
    }

    struct AuditDegradedReduceBroker { inner: ExitInspectBroker }
    impl hl_client::Broker for AuditDegradedReduceBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> { self.inner.get_positions().await }
        async fn get_equity(&self) -> Result<HlEquity> { self.inner.get_equity().await }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> { self.inner.get_all_mids().await }
        async fn get_candles(&self, s: &Symbol, i: &str, st: i64, et: i64) -> Result<Vec<Bar>> { self.inner.get_candles(s, i, st, et).await }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> { self.inner.get_asset_metas().await }
        async fn place_order(&self, i: OrderIntent) -> Result<OrderExecutionResult> { self.inner.place_order(i).await }
        async fn cancel_by_cloid(&self, s: &Symbol, c: ClientOrderId) -> Result<CancelOutcome> { self.inner.cancel_by_cloid(s,c).await }
        async fn cancel_by_oid(&self, s: &Symbol, o: u64) -> Result<CancelOutcome> { self.inner.cancel_by_oid(s,o).await }
        async fn get_open_orders(&self) -> Result<Vec<HlOpenOrder>> { self.inner.get_open_orders().await }
        fn positions_degraded(&self) -> bool { true }
        async fn update_leverage(&self, s: &Symbol, l: u32, c: bool) -> Result<()> { self.inner.update_leverage(s,l,c).await }
    }
    #[tokio::test]
    async fn audit_reduce_only_rejection_does_not_treat_degraded_empty_as_flat() {
        let path = a2_db();
        let broker = AuditDegradedReduceBroker { inner: ExitInspectBroker { placed_intents: Arc::new(std::sync::Mutex::new(Vec::new())), should_fail: true, fail_error: None, mock_positions: Some(Vec::new()), mock_open_orders: None } };
        let mut engine = RealTradingEngine::new(Arc::new(broker), signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD, body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP }, crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &a2_cfg()).await.unwrap();
        let now = Utc.with_ymd_and_hms(2026, 10, 8, 15, 0, 0).unwrap();
        let held = vec![a2_pos("XYZ-ARM", 1.0)];
        engine.cached_positions = held.clone();
        set_shadow_str(&engine.conn, &k_entry_time("XYZ-ARM"), &(now - chrono::Duration::minutes(30)).to_rfc3339()).unwrap();
        let mids = HashMap::from([("XYZ-ARM".to_string(), Price::new(95.0).unwrap())]);
        engine.evaluate_exits(&held, &mids, now).await.unwrap();
        let retained = engine.cached_positions.len();
        let key_exists = get_shadow_str(&engine.conn, &k_entry_time("XYZ-ARM")).is_some();
        drop(engine);
        let _ = std::fs::remove_file(path);
        println!("reduce_only_degraded: retained={retained} entry_key_exists={key_exists} expected=1,true");
        assert_eq!(retained, 1, "missing position in a degraded scan cannot prove exchange flat");
        assert!(key_exists);
    }
    struct AuditLeverageSpyBroker {
        placed: Arc<parking_lot::Mutex<Vec<String>>>,
        leverage_calls: Arc<std::sync::atomic::AtomicUsize>,
    }

    impl hl_client::Broker for AuditLeverageSpyBroker {
        async fn get_positions(&self) -> Result<Vec<HlPosition>> {
            Ok(Vec::new())
        }
        async fn get_equity(&self) -> Result<hl_client::HlEquity> {
            Ok(hl_client::HlEquity {
                account_value: 1000.0,
                total_margin_used: 0.0,
                total_ntl_pos: 0.0,
                total_raw_usd: 1000.0,
                withdrawable: 1000.0,
                equity_trusted: true,
                updated_at: chrono::Utc::now(),
            })
        }
        async fn get_all_mids(&self) -> Result<HashMap<String, Price>> {
            Ok(HashMap::new())
        }
        async fn get_candles(&self, _s: &Symbol, _i: &str, _st: i64, _et: i64) -> Result<Vec<Bar>> {
            Ok(Vec::new())
        }
        async fn get_asset_metas(&self) -> Result<HashMap<String, AssetMeta>> {
            Ok(HashMap::new())
        }
        async fn place_order(&self, intent: OrderIntent) -> Result<OrderExecutionResult> {
            self.placed.lock().push(format!(
                "{:?}/buy={}/reduce_only={}",
                intent.kind, intent.is_buy, intent.reduce_only
            ));
            Ok(OrderExecutionResult {
                symbol: intent.symbol.clone(),
                client_order_id: intent.client_order_id.clone(),
                outcome: OrderOutcome::Filled {
                    oid: 1,
                    avg_px: "100.0".to_string(),
                    total_sz: "1.0".to_string(),
                },
            })
        }
        async fn cancel_by_cloid(&self, _s: &Symbol, _c: ClientOrderId) -> Result<CancelOutcome> {
            Ok(CancelOutcome::Cancelled)
        }
        async fn cancel_by_oid(&self, _s: &Symbol, _o: u64) -> Result<CancelOutcome> {
            Ok(CancelOutcome::Cancelled)
        }
        async fn get_open_orders(&self) -> Result<Vec<hl_client::HlOpenOrder>> {
            Ok(Vec::new())
        }
        fn positions_degraded(&self) -> bool {
            false
        }
        async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {
            self.leverage_calls.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            Ok(())
        }
    }

    /// 造能真正触发 breakout 多头信号的 1H K 线。
    ///
    /// 依据 signal_builder::build_breakout_opening_signal_inner 的判定:
    ///   - 只在 session_hours (美股 13-20 UTC) 内找信号, entry_hours = 14-16
    ///   - range_high/low 取当日 session 第一根的 high/low
    ///   - is_bull_break = close > range_high && body_ratio > 0.55 && close > ema_9
    /// 所以: 首根压住 high, 之后在 entry hour 用一根大阳线 (实体占比 > 55%,
    /// 几乎无上下影) 冲破 range_high。

    #[tokio::test]
    async fn audit_dry_run_does_not_mutate_account_leverage() {
        let path = a2_db();
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let broker = AuditLeverageSpyBroker { placed: Arc::new(parking_lot::Mutex::new(Vec::new())), leverage_calls: calls.clone() };
        let mut cfg = a2_cfg();
        cfg.dry_run = true;
        let engine = RealTradingEngine::new(Arc::new(broker), signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD, body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP }, crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &cfg).await.unwrap();
        let changed = calls.load(std::sync::atomic::Ordering::SeqCst);
        drop(engine);
        let _ = std::fs::remove_file(path);
        println!("dry_run: leverage_write_calls={changed} expected=0");
        assert_eq!(changed, 0, "dry-run must not call exchange account write methods");
    }
}
```

### 面板AST与dry-run探针构造

```python
import ast
import contextlib
import io
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

root = Path('/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework')
source = (root / 'quant/dashboard/app.py').read_text()
tree = ast.parse(source)
chosen = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('query_db', '_get_breaker_state', '_get_ledger_base_and_peak', 'api_risk_status')]
for node in chosen:
    node.decorator_list = []
db = root / 'scratch/missing-dashboard.db'
ns = {'sqlite3': sqlite3, 'datetime': datetime, 'timezone': timezone, 'DB_TRADING': str(db), 'INITIAL_CAPITAL': 1000.0, 'jsonify': lambda value: value}
exec(compile(ast.Module(body=chosen, type_ignores=[]), str(root / 'quant/dashboard/app.py'), 'exec'), ns)
data = ns['api_risk_status']()
dashboard_result = {'missing_database_created': db.exists(), 'is_stopped': data['is_stopped'], 'current_equity': data['current_equity'], 'has_validity_flag': any(k in data for k in ('available', 'valid', 'data_status'))}
print('dashboard_missing', dashboard_result)
(root / 'scratch/dashboard-probe.json').write_text(json.dumps(dashboard_result, indent=2))
db.unlink(missing_ok=True)

engine_path = root / 'scratch/risk-probe/src/engine_probe.rs'
engine = engine_path.read_text()
start = engine.index('    struct A2OrderSpyBroker')
end = engine.index('    fn a2_bars', start)
spy = engine[start:end].replace('A2OrderSpyBroker', 'AuditLeverageSpyBroker')
spy = spy.replace('placed: Arc<parking_lot::Mutex<Vec<String>>>,', 'placed: Arc<parking_lot::Mutex<Vec<String>>>,\n        leverage_calls: Arc<std::sync::atomic::AtomicUsize>,')
spy = spy.replace('async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {\n            Ok(())', 'async fn update_leverage(&self, _s: &Symbol, _l: u32, _c: bool) -> Result<()> {\n            self.leverage_calls.fetch_add(1, std::sync::atomic::Ordering::SeqCst);\n            Ok(())')
case = r'''
    #[tokio::test]
    async fn audit_dry_run_does_not_mutate_account_leverage() {
        let path = a2_db();
        let calls = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let broker = AuditLeverageSpyBroker { placed: Arc::new(parking_lot::Mutex::new(Vec::new())), leverage_calls: calls.clone() };
        let mut cfg = a2_cfg();
        cfg.dry_run = true;
        let engine = RealTradingEngine::new(Arc::new(broker), signal_builder::BreakoutFactor { hold_hours: MAX_HOLD_HOURS, wick_threshold: WICK_THRESHOLD, body_threshold: BODY_THRESHOLD, enable_sweep: ENABLE_SWEEP }, crate::pool::SqliteUniversePool, db::open_db(&path).unwrap(), &cfg).await.unwrap();
        let changed = calls.load(std::sync::atomic::Ordering::SeqCst);
        drop(engine);
        let _ = std::fs::remove_file(path);
        println!("dry_run: leverage_write_calls={changed} expected=0");
        assert_eq!(changed, 0, "dry-run must not call exchange account write methods");
    }
'''
end = engine.rfind('}')
engine_path.write_text(engine[:end] + spy + case + engine[end:])
print('dry-run original-source probe appended')
```

### 部署AST隔离复现

```python
import ast
import contextlib
import io
import json
import os
import sys
import types
from pathlib import Path

root = Path('/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework')
source = root / 'quant/scripts/deploy_rust_binary.py'
tree = ast.parse(source.read_text())
nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'execute_cutover']
commands = []

def ssh_stub(command):
    commands.append(command)
    if command.startswith('sha256sum'):
        return True, 'b' * 64, ''
    if command == 'systemctl is-active xnlh-real':
        return True, 'active', ''
    return True, '', ''

ns = {'check_dirty_inputs': lambda **kwargs: None, 'check_local_binary': lambda: 'a' * 64,
      'test_connectivity': lambda **kwargs: None, 'check_remote_safety': lambda **kwargs: None,
      'backup_remote_binaries': lambda **kwargs: None, 'run_ssh': ssh_stub,
      'run_scp_upload': lambda *args: (True, '', ''), 'execute_rollback': lambda **kwargs: None,
      'time': types.SimpleNamespace(sleep=lambda value: None), 'sys': sys,
      'os': types.SimpleNamespace(path=types.SimpleNamespace(exists=lambda path: False))}
for name in ('HOST', 'LOCAL_BIN', 'LOCAL_OPS_BIN', 'LOCAL_SERVICE', 'REMOTE_BIN_DIR', 'REMOTE_BACKUP_DIR', 'REMOTE_BIN_PATH', 'REMOTE_OPS_BIN_PATH', 'REMOTE_SERVICE_PATH', 'REMOTE_SVC_BAK'):
    ns[name] = '/audit-fake/' + name
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)
output = io.StringIO()
with contextlib.redirect_stdout(output):
    returned = ns['execute_cutover'](False)
record = {'mismatch_logged': 'SHA256 校验不匹配' in output.getvalue(), 'restart_requested': any('systemctl restart xnlh-real' in cmd for cmd in commands), 'return_value': returned, 'all_io_mocked': True}
print(output.getvalue())
print(json.dumps(record, ensure_ascii=False))
(root / 'scratch/deploy-probe.json').write_text(json.dumps(record, indent=2))
assert not record['restart_requested'], 'checksum mismatch must stop before activating the candidate'
```

### 换池AST隔离复现原始材料

```text
import ast
import contextlib
import hashlib
import io
import os
import sqlite3
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

folder = Path(__file__).resolve().parent
source = Path('/mnt/d/XNLH/scratch/codex-T-AUD-20261013/quant/universe/run_daily.py')
raw = source.read_bytes()
tree = ast.parse(raw)
nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ('step4_rotate', 'main')]
package = types.ModuleType('audit_universe')
package.__path__ = []
sys.modules[package.__name__] = package
cfg = types.ModuleType('audit_universe.config')
cfg._DB_PATH = str(folder / 'rotation-isolated.db')
cfg.ASSET_SCORE_V2 = {'rotation_days': 14, 'production_pool_size': 1}
sys.modules[cfg.__name__] = cfg
score = types.ModuleType('audit_universe.asset_score_v2')
score.compute_asset_scores = lambda *args, **kwargs: [{'symbol': 'XYZ-NEW'}]
sys.modules[score.__name__] = score
bridge_calls = []

def failed_bridge():
    bridge_calls.append(True)
    print('[SIMULATED] bridge returns False; trading pool remains OLD')
    return False

ns = {'__package__': 'audit_universe', 'os': os, 'sys': sys, 'datetime': datetime,
      'timezone': timezone, 'sqlite3': sqlite3, 'init_db': lambda: None,
      'evaluate_transitions': lambda **kwargs: [],
      'get_all_symbols': lambda: [{'symbol': 'XYZ-NEW', 'state': 'PRODUCTION'}],
      'step2_evaluate': lambda: None, 'step3_score': lambda: None,
      'step35_v2_pipeline': lambda: None, 'step46_breadth_gate': lambda: None,
      'step5_report': lambda: None, 'step45_bridge': failed_bridge}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), 'exec'), ns)
sys.argv = ['run_daily.py', '--eval-only', '--skip-refresh']
os.environ['XNLH_RUN_DAILY_LOCK'] = str(folder / 'rotation-isolated.lock')
out = io.StringIO()
with contextlib.redirect_stdout(out):
    result = ns['main']()
    next_due = ns['step4_rotate']()
with sqlite3.connect(cfg._DB_PATH) as conn:
    stamp = conn.execute("SELECT v FROM kv WHERE k='last_rotation_date'").fetchone()
print('source_sha256', hashlib.sha256(raw).hexdigest())
print(out.getvalue())
print('RESULT', {'main_return': result, 'bridge_calls': len(bridge_calls), 'rotation_stamp': stamp[0] if stamp else None, 'next_due': next_due})
assert stamp is None, 'failed trading-pool bridge must not mark rotation fully committed'
```

### Go缺库API复现

```go
package main

import (
    "fmt"
    "net/http/httptest"
    "os"
    "path/filepath"
    "xnlh/ops/pkg/config"
    "xnlh/ops/pkg/serve"
)

func main() {
    dir, err := os.MkdirTemp("", "xnlh-audit-go-api-")
    if err != nil { panic(err) }
    defer os.RemoveAll(dir)
    missing := filepath.Join(dir, "missing.db")
    api := serve.NewAPIHandler(&config.Config{ProjectRoot: dir, DataDir: dir, TradingDBPath: missing})
    recorder := httptest.NewRecorder()
    api.HandleRiskStatus(recorder, httptest.NewRequest("GET", "/api/risk_status", nil))
    _, statErr := os.Stat(missing)
    fmt.Printf("status=%d missing_db_created=%v body=%s\n", recorder.Code, statErr == nil, recorder.Body.String())
}
```

### 固定源码函数对照脚本

```python
import hashlib
import json
import re
import subprocess
from pathlib import Path

root = Path('/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework')
path = 'quant-rs/bins/xnlh-real/src/engine.rs'
current = (root / path).read_text()
deployed = subprocess.check_output(['git', '-C', str(root), 'show', 'bbedbc3:' + path], text=True)

def function_tokens(source, name):
    start = re.search(r'\bfn\s+' + name + r'\s*\(', source).start()
    toks = re.findall(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|[A-Za-z_]\w*|\d+(?:\.\d+)?|[^\s]', source[start:])
    tokens = []
    depth = 0
    entered = False
    for token in toks:
        if token.startswith(('//', '/*')):
            continue
        tokens.append(token)
        if token == '{':
            depth += 1
            entered = True
        elif token == '}':
            depth -= 1
            if entered and depth == 0:
                break
    return json.dumps(tokens, separators=(',', ':')).encode()

records = []
for name in ('new', 'evaluate_entries', 'evaluate_exits', 'evaluate_exits_and_risk'):
    a, b = function_tokens(current, name), function_tokens(deployed, name)
    row = {'function': name, 'normalized_tokens_equal': a == b, 'current_sha256': hashlib.sha256(a).hexdigest(), 'deployed_source_sha256': hashlib.sha256(b).hexdigest()}
    records.append(row)
    print(row)
fixture = (root / 'scratch/risk-probe/src/engine_probe.rs').read_text()
cut = fixture.index('    #[tokio::test]\n    async fn audit_take_profit_is_not_a_stop_loss')
print('probe_original_prefix_unchanged', fixture[:cut] == current[:current.rfind('}')])
(root / 'scratch/version-evidence.json').write_text(json.dumps(records, indent=2))
```

### 完整曲线实测误差采集脚本

```python
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

root = Path('/mnt/d/XNLH/scratch/codex-T-AUD-20261013-rework')
original = np.testing.assert_allclose
observed = []
def measured(actual, expected, *args, **kwargs):
    a, b = np.asarray(actual), np.asarray(expected)
    observed.append({'points': int(a.size), 'max_absolute_error': float(np.max(np.abs(a - b))), 'rtol': kwargs.get('rtol'), 'atol': kwargs.get('atol')})
    return original(actual, expected, *args, **kwargs)
np.testing.assert_allclose = measured
code = pytest.main(['-q', '-rs', str(root / 'quant/tests/test_backtest_audit_regressions.py') + '::test_rust_benchmark_sleeves_parity_with_python'])
import quant_rs
native = Path(quant_rs.quant_rs.__file__)
record = {'exit_code': code, 'comparisons': observed, 'installed_quant_rs_path': str(native), 'installed_quant_rs_sha256': hashlib.sha256(native.read_bytes()).hexdigest()}
(root / 'scratch/parity-metrics.json').write_text(json.dumps(record, indent=2))
print(json.dumps(record))
assert code == 0 and observed, 'parity must execute, not skip'
```

## 收尾状态

审核记录、确认工单、Q/E/L证据与文件清单已补全；业务缺陷没有修复。报告等待文档候选审批，不合并被否决的旧OMP结论。本分支独有提交仅codex文档，不携入OMP源码或主干外代码。原有晨间T-OPS-46记录在独立分支，未借本单改写生产锚点。
