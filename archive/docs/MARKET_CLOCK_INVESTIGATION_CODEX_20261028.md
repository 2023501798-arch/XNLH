# 全链路市场时钟调查与实施建议（codex，2026-10-28）

## 1. 当前结论与证据范围

调查源码为90e687c（业务候选a45cfab），按用户要求只读追踪。现有Python日历/显示候选保留、暂不单独上线。本轮没有业务修改、行情库/盲测数据/生产读取、回测收益计算、服务操作或子代理。

**需要统一的是日历事实、模型本地时钟及执行边界三个层次。** 不宜继续加人工夏冬开关；也不能让前端动态了、信号继续固定UTC。推荐以一份可审查规则数据生成有限覆盖期的UTC交易日程，由各端消费，消除独立维护的假期表与DST算法。

本报告是静态调用与设计调查，不是运行实例/逐笔收益验收。原有93项测试只证明前一显示候选，不升格为新策略验证。研究规范仍要求先登记冻结规格再读数据；封存窗口及既定评估日不因本次需求自动取消。

## 2. 调用与发布闭包

| 链路 | 已核实文件/入口 | 实施影响 |
|---|---|---|
| Rust核心信号 | `quant-rs/crates/signal-builder/src/lib.rs:223,297,502` | 对每个交易日取日程，不能在整段历史开头固定一组小时；继续共用去重/排序、EMA和突破条件 |
| Rust live | `bins/xnlh-real/src/main.rs:303`→`engine.rs:1377,1567,2122,2209,5524` | 整点同步不平移；闭合信号、休市/开仓许可、存量EOD退出一起接日程；保留UTC持仓/去重/订单身份 |
| Rust其他直接消费者 | `bins/backtest-cli/src/main.rs:161`、`bins/portfolio-cli/src/main.rs:234`、`crates/portfolio-engine/src/rolling.rs:298`、`bins/xnlh-ops/src/main.rs:1393,1508,1955` | 信号修改会传播至回测、组合、滚动评分和ops内部核查，不可只重建real |
| Python信号与live展示 | `quant/trading/signal_builder.py:74,145`→`factors/breakout.py:36,61`→`dashboard/app.py:1208`；`quant/hl/signal_auditor.py:181` | 同样按日查询；所有实时显示继续排除未闭合bar，展示bar时点/评估时点/执行记录 |
| Python选股 | `universe/run_daily.py`→`asset_score_v2.py`/`rolling_engine.py:83`→同一信号；`rolling_backtest.py:477` | 会改变冬季评估交易与评分；不能沿用旧评分宣称新时钟已验证 |
| Python/Rust回测执行 | `backtest/engine.py:146`、`crates/sltp-engine/src/lib.rs:284` | 均读取上一bar信号；还需显式日程入场许可/收盘退出约束，而非把信号输出截止当成同刻实际强平 |
| Pipeline/PyO3 | `backtest/pipeline/operators/{signal,exit}.py`、`crates/quant-pyo3/src/lib.rs:90`、`quant/core/rust_accel.py` | 现有entry_allowed只有新开许可，不能代替强制退出；若新增时段上下文必须校验数组长度/身份并检测旧扩展能力，不能旧wheel静默忽略 |
| 参数/证据身份 | `xnlh-real/src/config.rs:48`、`backtest/presets.py:94`、`pipeline/provenance.py:73`、`trading/strategy_config.py` | 现有15字段不含时钟身份；旧固定窗与新纽约窗必须可识别。provenance还要纳入日历/公共时钟代码与实际消费的规则数据 |
| 正股日历/标记 | `config/market_calendar.py`→`scripts/{market_collector,sync_market_data}.py` | 收敛为统一日程消费；样本标记不直接决定交易，韩日/加密属性保持 |
| 前端/Go | Python与Go两份`panel.js`；`quant-go/pkg/serve/system.go:45`；`pkg/config/paths.go` | 前端删除独立SESSIONS业务推导；Go不能继续固定USMarket=CLOSED。Go可从明确ProjectRoot读取同一数据，不自动探库/联网 |
| 发布与运维 | `quant/scripts/deploy.py`、`quant-go/pkg/ops/deploy.go`、Rust构建；cron模板 | 日历数据加入显式清单/摘要；Rust重建才能更新嵌入表。日报21:00与冬季收盘同点需调整先后，不整体后移巡检/备份/UTC选股 |

`quant-core`已经同时被signal-builder与live等依赖，已有chrono/serde/serde_json/sha2，可承载小型纯日程查询模块。当前workspace/lock未见chrono-tz；不应假定Rust已有IANA时区运行库。采用生成UTC日程可避免为了当前需求另建平台或让生产依赖Python进程。

## 3. 必须冻结的行为草案（尚未实施）

### 3.1 参考时钟

保留整点1H bar以及原夏季定义在纽约当地的相对位置：参考bar09:00（包含09:30正股开盘），突破触发bar10/11/12，常规收盘16:00。**不是**把K线改成09:30起算。

| 含义 | 夏季UTC | 冬季UTC |
|---|---|---|
| 参考bar起点 | 13:00 | 14:00 |
| 突破触发bar起点 | 14/15/16 | 15/16/17 |
| 首个突破bar闭合后可评估 | 15:00起 | 16:00起 |
| 常规交易日收盘 | 20:00 | 21:00 |

模型阈值、1H采样、EMA、方向和费率不借机调优。信号延续仍由既有hold_hours决定，但实际入场不得在日程收盘时或之后发生。市场时钟变化不改变服务器/存储UTC。

### 3.2 需要作为明确行为变化验收的边界

- **缺参考bar**：当前两端取session_indices的第一根可用bar，不保证是预期参考bar。建议新模式缺指定参考bar就跳过当日新信号；该差异必须登记，不伪装成纯+1小时。不得拿后一bar偷偷顶替。
- **参考bar之前的历史**：EMA warm-up继续使用此前已知bar，不因截取新会话丢掉历史；同日排序/去重行为保持。
- **半日市**：正股收盘即拟议新EOD；恰在收盘闭合的信号不得再开新仓。既有持仓进入退出流程，交易所止损/对账持续；执行失败按既有重试和告警处理，不承诺无行情时精确秒成交。
- **回测EOD**：当前上一bar读取会使简单信号置零在下一bar才生效。建议breakout调用者传显式开仓许可与日程截止上下文，执行器在正确bar处理EOD；通用SLTPEngine不应默认所有策略都属于美股。
- **日历失败/年份过期**：阻止不具可靠时段的新开仓，保留持仓风控与对账；必须设计日历损坏时存量退出的降级处置，不能以整个保护进程停掉代替保守处理。
- **重启/切换/去重**：保持原UTCentry_time、持仓时长、订单身份、未决单和去重键，不清状态来实现切换。策略版本首次替换优先在经核实无持仓/未决单时发布；这不是本轮已核实生产空仓。
- **市场隔离**：本次模型目标是美股纽约时钟；韩日固定本地市场时钟、Crypto 24/7不跟美国DST平移。美盘例外标的继续按既有已确认分类处理；成交量指纹窗口不随意当作正股日历重写。

上述是待冻结规格草案；缺bar、半日市、故障降级等政策不得在实现时偷偷决定。历史对照要分别标注时钟变化和数据完整性政策的差异。

## 4. 推荐的最小维护架构

```mermaid
flowchart LR
  A[唯一维护的市场规则与官方假期数据] --> B[本地确定性生成与校验]
  B --> C[版本化UTC日程与摘要]
  C --> P[Python日历/信号/选股/回测]
  C --> R[Rust quant-core纯查询模块]
  R --> S[signal-builder]
  R --> E[real与回测执行]
  C --> G[Go只读核查]
  P --> U[现有面板消费接口]
```

建议落点（是实施方案，不是本次已新增文件）：

- 一份`quant/config/market_calendar.rules.json`维护市场、时区、支持年份、周末/假期/提前收盘与官方来源；不再手写Python和Rust两份日期表。
- 一份只读生成物`quant/config/market_calendar.sessions.json`按日列出UTC开收盘、模型参考/触发时点及版本；包含闭市日和覆盖区间，缺记录不当普通交易日。模型时钟标识单列，不把事实日历与策略语义混为一谈。
- 本地生成器使用IANA时区，记录生成器/规则/时区数据来源身份；同一输入必须生成同样字节。有限覆盖期输出随仓发布，禁止运行时联网抓表或手改生成物。
- Rust新增`quant-core/src/market_clock.rs`和模块注册，编译嵌入同一日程；Python读取同一生成物，Go从明确ProjectRoot读取，不增加Rust→Python依赖或新服务。未来若Go需要单文件嵌入，副本只能由生成流程产生并逐字节校验，不能成为第二维护源。
- 当前Python`market_calendar`接口改为薄查询层，保留真实调用所需契约；前端只接收日历和策略时间字段，不独立算触发窗口或硬平仓。
- 正股日历摘要、模型时钟策略身份、运行版本/二进制SHA一起核查。运行时钟变更不得仍冒称旧模型身份；优先扩展既有运行配置/证据，不先建立新状态平台。
- 研究可比性记录整文件SHA供追溯，同时记录实际消费日期切片的规则摘要；仅扩展下一年且旧日期未变，不应只因整文件摘要变化就误称旧日期规则发生改变。比较仍须遵守原代码/数据身份约束。

## 5. 文件级实施与退役清单

| 单元 | 预计修改/新增位置 | 验收/退役要求 |
|---|---|---|
| 规则底座 | 上述JSON/生成器、`quant/config/market_calendar.py`、`quant-core/src/{lib,market_clock}.rs` | 一份维护源、确定性生成、三端逐日相同；不新增crate或线上服务 |
| 信号接线 | `quant/trading/signal_builder.py`、`quant-rs/crates/signal-builder/src/lib.rs` | 每个历史交易日分别取时段；完整夏季输入保持旧信号，冬季按冻结表移动；先合成验证 |
| 执行接线 | `xnlh-real/src/{market_calendar,engine,config,main,db}.rs`中经实际需要的最小子集 | 去掉独立时段事实；保留既有保护/在途恢复；仅为必要身份落盘改db，不预先扩大 |
| 回测/桥接 | `quant/backtest/engine.py`、`sltp-engine`、`quant-pyo3`、`pipeline/operators/{signal,exit}.py`、`core/rust_accel.py` | 通用执行器接受显式时段上下文；旧扩展不支持时明确拒绝新模式，不能静默退回旧时钟 |
| 评分/CLI传播 | Python rolling_engine/rolling_backtest及universe评分入口；Rust rolling/portfolio/backtest CLI、ops内嵌调用 | 统一传相同日程/身份，不能只有real开启新模式；不冻结旧分数当新模型分数 |
| 身份证据 | `trading/strategy_config.py`、`backtest/presets.py`、`pipeline/provenance.py`、Rustconfig与运行配置输出 | 记录新时钟身份，原15字段验证不弱化；研究规格先登记再计算结果 |
| 展示/核查 | 当前app、两份共享JS、check_market_calendar.py；Go config/serve/CLI实际必要入口 | 删除前端SESSIONS独立决策、固定USMarket占位；原布局保持，预览与执行版本区分 |
| 发布/定时 | Python/Go deploy清单、生成物守卫、相关cron模板和报告时序 | 删除旧helper上传项；规则/二进制/接口整包身份一致，具体线上改动另报备 |

静态已确认的退役候选：

1. `quant/data/market_calendar.py::MarketCalendar`：跟踪文件搜索只见文件内部和两端deploy清单，无现役外部调用。确认兼容入口后归档/删除，同时移除上传项及失效注释，不留下空壳第二套日历。
2. `market_collector.py::SESSIONS_UTC`：只定义无消费，可在相关批次删除，实际入口继续统一查询。
3. Rust独立假期常量/DST公式与range小时守卫：统一模块接线并通过测试后替换；旧公开helper若仅供测试，测试改用新契约，不永久留两套算法。
4. Python旧硬编码假期表：规则数据接管后移除独立事实；若外部仍需旧常量名，只允许从同一规则导出转发，查到真实消费者才保留。
5. JS写死窗口与Go固定CLOSED：接可信日程/策略版本后删除推导，状态缺失显式未同步，不补一份浏览器日历。
6. 历史固定UTC基线：以Git版本、离线研究入口和测试夹具保留可复现性；生产最终只留验收后的时钟策略。短期迁移若需兼容分支，必须注明消费者和退出条件。
7. `DEFAULT_BEHAVIOR_PARAMS`的旧窗：现役主要消费者包含冻结reference engine；不能整块删除或复活Python实盘。先区分配置仍用字段与冻结参考字段；冻结参考按历史版本解释，不被误同步成新生产逻辑。

没有授权本轮删除以上文件。未跟踪脚本、外部用户或生产手工调用本轮未取证，退役验证必须包含发布清单/测试入口/实际部署引用；“静态无引用”不等于可以直接删服务器文件。

## 6. 后续批次与验收

**批次A：规则底座和维护命令。** 固定schema/来源/覆盖范围，生成表；Python/Rust/Go查询和跨端日期向量验证；现有生产模式不先切换。交付更新流程与旧表替换边界。

**批次B：统一模型和执行候选。** 在A身份上接信号、回测、评分、live、面板与签名。用合成bar/冻结期允许的证据验证功能；缺bar、半日市、日历故障、重启有仓与在途单必须覆盖。回测可比性和PyO3实际能力不能只看导入成功。

**批次C：策略验证、退役和受控发布。** 先按研究规范登记/冻结，再核实可用数据和盲测限制，执行规定回测/Shadow。通过后统一清除旧生产分支与失效部署项、跑全量门禁，再按具体授权发布；不因为11-01临近缩减步骤。

每批仅跑相应测试；含代码合入前完整13项门禁。日历数据更新也可能改变交易行为，不能当纯文案绕过验证。若有数据/政策前提未满足，明确停在候选，不额外发明平台或新模型。

长期维护步骤固定为：官方来源核对→更新唯一规则→确定性生成→三端完整覆盖日/边界对照→核对支持年份与实际消费摘要→构建/评审/发布→只读核对线上版本。不人工修改服务器时区，不自动改crontab或生产表。

### 本次停止点

已形成源码调用与发布闭包、时间契约草案、推荐维护架构、文件/退役清单和有限实施批次。尚未冻结研究规格、编写新模型、核验真实数据可用性或执行任何生产操作。上述实施涉及核心风控与模块接线，需按此具体范围确认后推进；本轮只提交调查文档。
