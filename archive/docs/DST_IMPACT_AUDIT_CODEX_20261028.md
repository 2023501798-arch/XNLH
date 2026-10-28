# 冬令时专项影响核查（codex，2026-10-28）

## 结论与边界

基线 `ed3de3447fecc0413bb365d179e52d60ccc720a0`。本轮为仓内现役调用链专项检查，不是全仓逐行安全证明；未改业务代码、模型参数或定时任务，未连接生产、未读生产数据库/凭据，不启用子代理。

美国2026-11-01结束夏令时，切换后的首个常规交易日为11-02。正常完整交易日的纽约09:30–16:00，对应UTC14:30–21:00、北京时间22:30–次日05:00。日期依据：[NIST](https://www.nist.gov/pml/time-and-frequency-division/popular-links/daylight-saving-time-dst)。不推及提前收盘日或股票永续合约交易所自己的交易日历。

**确认4组显示/口径缺陷；策略窗口冻结、信号延续、整小时守卫分别列明，不能整体后移一小时。** 已有Rust冬夏令时边界测试通过，不等于完整实例/生产切换验收。前端两份同源脚本都有下列显示问题。

## 1. 覆盖清单

| 领域 | 入口/调用 | 冬令时影响与结论 |
|---|---|---|
| Rust日历与实盘退出 | `xnlh-real/src/market_calendar.rs:129`、`engine.rs:1567,5524` | DST按日期切换：US允许小时由13..20变为14..21；冬令时EOD从20变21 UTC。开盘按整小时而非14:30精确分钟，见B2。 |
| Rust整点调度与行情 | `main.rs:303`→`engine.rs:1377`→`hl-client/src/client.rs:1687` | 调度使用UTC整点；client剔除t+周期>end的未闭合bar，无纽约重复01点歧义，不应整体后移。 |
| Rust信号 | `signal-builder/src/lib.rs:316,370,429,502` | US参考窗13..=20，突破触发bar14/15/16，输出可延续hold_hours；截止20。固定UTC，不自动DST平移。 |
| Python信号/因子/面板信号 | `quant/trading/signal_builder.py:111`→`factors/breakout.py:44`→`dashboard/app.py:1208` | 与Rust同样冻结UTC。因子排除未闭合末bar；信号timestamp含闭合语义，不能把14点bar等同14点发单。 |
| 回测执行 | `quant/backtest/engine.py:146`、`sltp-engine/src/lib.rs:284` | 都以上一bar信号在当前bar执行。Python/Rust信号源相同不代表实盘EOD守卫与回测出场已整体等价，见B3。 |
| 选股/评分/滚动 | `run_daily.py`→`rolling_engine.py:83`→同一信号与SLTPEngine；`asset_score_v2.py`/rolling_backtest | 改窗口会改变评估交易、近期健康、排行与池子，影响面不止实盘；本轮未重算收益/分数或改历史结果。 |
| 会话识别 | `config/session_detect.py:21`、`signal-builder/src/lib.rs:87` | 指纹US窗口均13..20（含20点），冬季14..20仍在其中；13点盘前量也会计入。未证实当前标的误分，不按缺陷直接改阈值。 |
| 真实市场日历/公共采集 | `config/market_calendar.py:79`→`scripts/market_collector.py:102` | 通过America/New_York识别09:30–16:00，分钟边界实测正确；固定SESSIONS_UTC仅定义无调用，不是现役硬截止。WS/REST样本标记/采集行为按各路径核查，不把样本时段当引擎信号时段。 |
| 面板后端市场状态 | `data/market_calendar.py:31`→`dashboard/app.py:1337` | 开盘DST换算正常；调用不检查周末/节假日，回退也只看小时，见D4。 |
| 面板前端 | `panel.js:363,497,841,860,900,1693`及Go同源副本 | 开盘换算、EOD说明、阶段/倒计时三组问题，见D1–D3。 |
| Go运维/Go serve | `quant-go/pkg/ops/deploy.go:49`、`pkg/serve/api.go:430`、`pkg/serve/system.go:45` | 现役运维与云端Rust ops分开；Go共享页面受同样显示问题影响。Go serve的USMarket仍固定CLOSED，是未启用面板候选已有占位，不代表线上Python状态。CLI cron是固定调度模板，不自行读纽约时区；不把Go serve当生产面板。 |
| Rust ops/广度/报表 | `xnlh-ops/src/{breadth,signals,preflight,heartbeat}.rs` | UTC日期/时差、日线聚合、读signals统计，不直接平移信号窗口；report模板21:00与冬季收盘同点有先后竞争风险，尚未复现实例漏报。 |
| 日损/冷却/账户费用 | `breaker.rs:376`、`account_collector.rs`、`sltp-engine`资金费时点 | UTC换日、真实经过时长、流水UTC身份保持；不随纽约时钟回拨重置日损/重复记账。未用生产数据证明财务完整。 |
| 韩/日股、加密与存储 | 同源分类、UTC记录、1H整点、UTC展示 | 韩日当地无本次美国DST变化；24/7不能跟美股整体平移。仅检查本次美国切换，不新增其他市场政策。 |

## 2. 已确认、可直接安排的显示修复

### D1：纽约开盘换算多加1小时（P1，显示正确性）

`panel.js:860`的 `9 + Math.abs(nyOffsetH) + 1` 把纽约09:30错误换成夏季14:30 / 冬季15:30 UTC；正确为13:30 / 14:30。真实函数实测：

- 10-30 13:00 UTC：显示“美股9:30 ET=14:30 UTC（夏令时）”。
- 11-02 14:00 UTC：显示“美股9:30 ET=15:30 UTC（冬令时）”。
- 同一函数另处冬季提示写14:30，页面内部自相矛盾。

**工单**：更正显示换算，用两季日期及切换日验证；Intl失败时不以默认GMT-4伪造可信纽约时钟。保持Python/Go共享资产一致，不改模型。

### D2：固定20点“硬平仓”说明与冬季引擎21点不符（P1，显示正确性）

共享SESSIONS将信号的20点截止当成实盘硬平仓；参数说明、微胶囊、阶段条共同引用。11-02 20:30真实函数给出 `EOD FLAT` 与“20:00:00 UTC硬平仓线已过”，而Rust此时明确 `is_eod=false`。

**工单**：分别展示模型信号截止和引擎EOD规则，避免“已FLAT”冒充真实仓位。同步规范文字和阶段条。不得把后台持仓、下单或退出时点随显示改掉。

### D3：信号bar时点/闭合评估/延续信号被一个入场窗概括（P1，显示正确性）

面板以当前小时14..16显示入场窗，17点显示仅管理。真实模型中14点突破可输出14/15/16点bar信号；16点突破可输出16/17/18。正常完整数据在15/16/17或17/18/19 UTC闭合后才供引擎读取。实盘还受持仓、去重、Gate、风险、降级等拦截，因此不等于这些时点一定发单。

**工单**：倒计时、阶段条和信号矩阵区分bar形成/闭合、当前信号和实际执行记录；不能仅把结束小时从16改成17就声称完整修复，因为hold_hours延续仍需说明。该问题两季均存在，冬令时让“开盘”字面含义差异更突出。

### D4：后端市场OPEN未包含交易日判定（P1，显示正确性）

从真实 `api_system_status` AST执行，隔离服务/数据库IO，固定10-31（周六）15:00 UTC，返回 `us_market=OPEN`；同刻正规会话日历为false。前端阶段条/倒计时也只按小时，不排周末/假日。

**工单**：市场标签消费完整日期+时区日历；策略阶段与交易许可分列。现有正规日历只涵盖整日假日，不能顺便宣称已支持半日市。错误/不支持日历应按已有数据可信规则处理。

## 3. 有影响，但不能直接当普通时区补丁修改

### B1 固定UTC模型相对纽约开盘移动

Python显式记载2026-08-22验收的冻结口径（注释“前移”方向不准确：实际是市场UTC开盘后移、固定窗相对开盘提前）。13:00参考bar在冬季早于纽约14:30常规开盘；14:00 bar覆盖开盘前半小时与开盘后半小时。两端仍计算同一模型，但不能称为全年同一个“纽约开盘后第几根”模型。

改变参考bar/触发bar/输出截止会穿透实盘、回测、选股评分。若用户要NYSE相对时钟模型，应独立定义并验证，而非只在Rust入口+1小时。当前不改冻结模型。

### B2 实盘开盘守卫的粒度为小时

`us_trading_hours_utc` 返回Range<u32>，冬季14:00–14:29不是EOD；正规日历从14:30才true。现有普通路径14点只读取13点闭合bar，冻结函数13点无非零信号；**未据此证实14:00–14:29实际开过仓**。需要先确认股票永续是否要求严格跟随正股分钟边界，再做实例级回放；不能把整小时守卫直接定性为已发生盘前成交。

### B3 实盘/回测退出语义和历史窗口

信号输出截止20 UTC、SLTPEngine上一bar读取、live显式EOD21 UTC是不同层。3h持仓往往更早结束；不能从源码差异直接推导某笔一定多持1小时。本轮测试不构成冬季逐交易/净值曲线等价证明，未新算收益。若实施纽约自适应模型，必须一起覆盖相关回测/评分与退出规则。

### B4 成交量指纹与固定定时任务

- 指纹13..20包括冬季最后20点bar，没有“必然漏最后一小时”的证据；只有未知标的流量分布变化的可能，种子/例外优先级保持。
- Go模板（假定调度时区UTC）：周二12:15选股、07:15广度、*/5巡检、00:45/12:45盘前检查、13:00成交采集、21:00日报、21:10信号报告。均不会自动纽约换时。选股/检查在冬季仍位于美盘之前，提前量变长，不自动算漏跑。
- 21:00日报与冬季实盘EOD同时，可能先报告后平仓；21:10更晚但仍需确认report语义和实际cron。此项为静态时序风险，没有新取生产日志证明漏报/漏算。
- 10-27历史生产过滤cron与模板一致；该证据是当时快照。本轮未刷新生产cron、系统时区、已部署源码/二进制、tzdata，也没有修改它们。面板unit的TZ=UTC不等于cron宿主时区已核。

## 4. 实测与证据等级

1. Python定向已有测试：`pytest -q -p no:cacheprovider quant/tests/test_market_calendar.py quant/tests/test_signal_builder_contract.py quant/tests/test_signal_unification.py quant/tests/test_risk_review_regressions.py -k 'calendar or regular_session or signal'`：16 passed,21 deselected。使用PYTHONDONTWRITEBYTECODE=1。
2. Rust现有DST测试：`cargo test --offline --locked -p xnlh-real tops39 -- --nocapture`：2 passed,332 filtered。包含11-01日期切换和冬季20/21点EOD。
3. Rust信号构建：`cargo test --offline --locked -p signal-builder -- --nocapture`：12 passed，doc-tests0。未修改/增加Rust测试文件。
4. [真实函数隔离探针](dst-impact-20261028/probe-command.py.txt)与[原始工具结果](dst-impact-20261028/probe-output.json)：六个calendar/collector分钟边界；真实Flask函数（服务/DB IO stub，非HTTP认证验收）；真实panel函数+最小DOM+冻结Date（非完整浏览器视觉验收）。Node执行真实源码切片，不复刻公式。
5. [真实Python模型合成输入](dst-impact-20261028/signal-probe-command.py.txt)与[工具结果](dst-impact-20261028/signal-probe-output.json)：EWY（显式US覆盖，避免宿主数据库指纹），两日相同形状输入分别14/16点突破。最早评估小时是依据bar闭合推导，未向真实引擎发送订单。
6. pytest/cargo数字来自本会话实际工具输出；没有另存独立原始完整日志，不补造日志SHA。探针初次执行缺少shutil隔离注入而失败，补齐测试上下文后返回0；业务源码从未修改。
7. 未跑全量门禁（纯审计文档、不提代码PR），未连接生产；上述问题影响当前仓内源码，生产对应部署版本须按实际SHA再确认。两份共享资产一致，源线索可用于后续定点修复。

## 5. 建议推进顺序与停止条件

**第一批：仅显示与日历接口修复D1–D4。** 在现有面板布局中改准时钟、状态和标签；不重做视觉，不新增运行大板块。范围预期：Python后端/日历接口、Python/Go同源JS与必要模板、定向测试。报备精确文件后实施，含代码候选合入前跑完整门禁；上线单独批准。

**第二步：决定是否要改模型。** 维持冻结UTC就保留B1/B3，补清语义和有限实例回放；若要NYSE相对开盘窗口，则先研究规格与回测/Shadow，不直接生产换窗。B2/B4先对照明确时段契约和实际调度取证，不自动生成一串未证实P1。

完成本次专项以覆盖清单、确认问题、影响边界和可执行工单为准，不要求所有未来市场情形都证明完毕；本轮未修复，未合main，未部署。
