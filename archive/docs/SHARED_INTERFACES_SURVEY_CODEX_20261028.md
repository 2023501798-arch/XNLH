# 统一接口调查与维护方案

codex，2026-10-28。用户要求“现在调查一下统一接口的事”。本轮只调查本地源码与有限离线输入，不修改业务、不搬迁目录、不连接生产、不启用子代理。

调查源码HEAD为`d87e32fe2dec045e44ebe14a04834d4f770669f0`，已合业务基线`9513ef0474e20558fa184e92b8cc6f00469abcc1`。新调查分支`codex/T-AUD-20261028-shared-interfaces`从最新origin/main建立后，快进承接codex自己的三条发布记录；不把这些记录误写成已合主干。本报告以当前源码为准，10-15模型接口报告只作导航，旧未知模型回退缺陷已经修复，不重新登记成当前缺陷。

## 1. 结论

**适合统一的是规则、身份、数据含义、版本和可调用入口；业务实现继续分属Python、Rust和Go。** 已有接口可以保留，当前没有证据支持重写系统、再造插件服务或把所有逻辑塞进一个总配置类。

建议未来新增根级、语言中立的`contracts/`作为共享契约的唯一维护位置，现有各语言模块继续做本地强类型读者/实现。这个目录目前不存在，本轮只给出方案，未创建、未搬迁。先集中静态规则和必要的接口约定，不集中密钥、账户状态、数据库连接或下单权限。

“同一位置”包括一份索引能查到每项规则的作者、版本、生成方式、消费者及发布依赖，不等于三种语言运行时调用同一个Python服务。日历A已经提供可复用的例子：一份UTC生成表，三个本地读者；它仍不是Rust交易时钟B的接线完成证明。

## 2. 用户记得的插件与接口，现状是什么

| 已有设施 | 实际入口与调用 | 现有能力与边界 |
|---|---|---|
| Python因子插件 | [BaseFactor/FactorRegistry](../../quant/trading/factor_base.py)，[默认注册](../../quant/trading/factors/__init__.py) | `compute_signal`输出AlphaSignal；批量接口`compute_signals_df`是另一能力。内置突破与样板因子。注册不代表已接入Rust，也不代表有不同退出/资金规则 |
| 四阶段回测插件 | [BaseUniverse/Gate/Signal/ExitOperator](../../quant/backtest/pipeline/base.py)，[真实调度](../../quant/backtest/pipeline/engine.py) | 选池→门禁→信号→退出可组合，`CustomSignalOperator(func)`可注入函数。主CLI目前仍只允许breakout/planc；不是所有算子都有CLI选择入口 |
| Python滚动回测分派 | [resolve_backtest_factor](../../quant/universe/rolling_backtest.py) | 默认突破直接调用信号函数；其他因子要已注册且支持批量方法。两导入命名空间歧义有拒绝机制，未知模型已不再静默回退 |
| Rust信号接口 | [SignalFactor/FactorOutput](../../quant-rs/crates/signal-builder/src/lib.rs)，[main装配](../../quant-rs/bins/xnlh-real/src/main.rs) | 引擎泛型F调用evaluate；main当前显式构造BreakoutFactor。是编译期替换接口，没有跨语言自动发现/热加载机制 |
| Rust交易所与选池接口 | [Broker](../../quant-rs/crates/hl-client/src/broker.rs)，[UniversePool](../../quant-rs/bins/xnlh-real/src/pool.rs) | 隔离交易所执行和池来源，可保留复用；不应为了统一查询而把place_order/cancel能力授给普通数据读者 |
| 数据与记录接口 | [BacktestContext](../../quant/backtest/pipeline/base.py)、[DuckDBCatalog](../../quant/backtest/adapter/duckdb_catalog.py)、[quant-core类型/账本](../../quant-rs/crates/quant-core/src/types.rs) | 已有离线行情读取、强类型数值及Rust账本记录，不是所有进程共同使用的同一个数据库连接/同一个DTO |

两处容易误认：

- `quant/universe/registry.py`是标的轮换状态机，不是模型插件注册表。
- `trading.alpha_engine`本地兼容实现位于`quant/reference/trading/`，由`quant/trading/__init__.py`扩展搜索路径；它不是Rust生产模型入口。现役选股`run_daily`→`rolling_engine._generate_signal`仍直接调用突破函数，并不会因Python注册了新因子而自动切换。

因此，未来接入一个同规则模型可以复用这些边界，但“注册一个类就全部接通”的注释不能当真实能力承诺。不同退出、门禁或预算的模型，要明确声明相应能力；不因此提前建设多模型平台或第二个实盘引擎。

## 3. 八类共用内容：谁是来源，哪些要统一

| 内容 | 当前来源及已确认消费者 | 建议如何收口 |
|---|---|---|
| 市场日历/时钟 | `quant/config/market_calendar.rules.json`→生成表；Python market_calendar、Rust quant-core::market_clock、Go marketclock。Python面板/采集器/同步脚本消费；Rust实盘旧时钟尚待B替换 | 沿用唯一规则和生成物；正股日历、策略时钟、执行EOD分别命名，不把三者合成一个“收盘时间” |
| 资产身份与交易所名称 | Python hl/symbols、Rust hl-client/client、Go hyperliquid/symbols分别实现；被选股、行情、发单和对账消费 | 集中静态别名与身份定义；区别instrument key、显示名、wire名、交易时段分类。动态精度和交易所meta继续由交易所适配器提供，不冻结成永不更新的静态表 |
| 策略参数与版本 | Rust real/config常量与C-09；Python presets、strategy_config、rolling_engine有效覆盖；param_audit及签名约束 | 生产、研究默认、HL选股有效profile分开。未来一份声明生成各端所需表示，不新增第三份手抄常量；保留独立、需显式审阅的预期签名 |
| 模型能力与装配 | BaseFactor、四算子、SignalFactor、main装配分别存在 | 统一model_id/版本、输入bar、最小历史、clock_policy及支持的退出/执行能力描述；具体算法继续留原模块，装配白名单明确，不用任意路径动态加载 |
| 运行配置/状态返回 | Flask engine_config返回repository_preset且runtime_verified=false；Go同名API返回unknown/无可信源；共享JS校验字段并展示 | 统一响应含义和来源/时点/版本字段，而不是给Go填Python默认值。静态声明不能冒充当前进程状态；无来源的值保留不可用语义 |
| 数据角色与路径 | Python config.paths、Rust AppConfig、Go config各自解析；本地存在同实体别名，生产职责有分工 | 统一logical role与读写能力约定；路径映射属于各环境，不把本地库与云库连成自动同步，更不为统一而合并四库或搬库 |
| 信号/订单/账本含义 | Python AlphaSignal/BacktestTrade、Rust FactorOutput/强类型订单/LiveTradeRecord、Go查询DTO独立 | 共用字段语义、单位、UTC时点、身份和完整性约定；保持bar、信号、订单、成交是不同对象。核心写事务、恢复/止损状态与只读投影不能揉成一个“通用记录类” |
| 构建/发布与校验 | Python/Go分别维护发布清单；Rust编译嵌入日历；PyO3与回测provenance另有身份检查 | 契约版本/数据摘要/消费者/发布依赖可集中登记；每端在本地校验，不增加线上配置中心。声明同版本不能代替编译物/进程实际身份 |

`quant/config/settings.py`自述为历史配置且有旧值，`quant/config/__init__.py`仍`from config.settings import *`。**不建议把它直接升级为新的全系统总入口**：这会把旧默认与环境探测带进新的纯查询契约。现有双命名空间/兼容导入应先保留；任何重写import都要重新列闭包并获批。

## 4. 实测：不是把名字改成一样就算统一

探针只用8个合成字符串、缺省私有元数据路径及当前源码常量；无真实行情、数据库、账户或策略绩效计算。[完整输出](shared-interfaces-survey-20261028/probe-results.json)与复现源码在同目录。

| 输入 | Python from_hl_symbol | Rust from_hl_api_coin | Go NormalizeSymbol |
|---|---|---|---|
| xyz:SMSN | SAMSUNG | SAMSUNG | SAMSUNG |
| xyz:CRWV | CRWV | CRWV | CRWV |
| flx:CRWV | FLX:CRWV | FLX:CRWV | CRWV |
| io:CRCL | IO:CRCL | IO:CRCL | CRCL |
| XYZ:SMSN | SAMSUNG | XYZ:SMSN | SAMSUNG |

- Python是直接按文件加载当前SymbolResolver类，元数据路径明确不存在；Go实际调用仓库包函数，以GOPROXY=off/GOSUMDB=off运行；Rust提取当前两段纯函数原文、rustc独立编译，**不是完整hl-client/引擎执行**。
- Go的`IsSameAsset("xyz:CRWV","flx:CRWV")`实测true。它用于多个消费者，但Go保护单匹配在`reconcile.go:427–432`另有独立DEX相等守卫；不能据这一函数差异宣称线上跨DEX止损已误匹配。
- Go对账持仓map在`reconcile.go:140–154`使用标准化字符串作键，值得在资产身份批次用同名跨DEX完整输入检验。这里没有读生产池/仓位，也未做该完整对账入口的行为复现，**不登记为已证实的生产事故或新增紧急P1**。
- 大写XYZ输入的差异是函数事实；交易所实际wire输入规范/调用前置条件应先定，不能将所有未承诺的输入都直接定性为资金缺陷。

参数方面，用Rust当前15项生产常量调用已有Python生产签名函数，得到`bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85`，与两端预期值一致。本轮没有执行Rust签名实现或重新跑参数全量审计，不把该探针升级为全部参数/模型同源证明。

同时，`BREAKOUT_V20`研究默认taker为0.0005，Rust生产为0.000086，现役HL选股`rolling_engine._run_backtest`显式覆盖为0.000086。它们是不同有效profile/调用层；“集中”时若直接覆盖研究默认，就可能改变旧回测口径。研究`PARAM_HASH`与生产`REAL_PARAM_HASH`也是不同身份，不能拼成一个无来源字符串。

## 5. 推荐形态：共同契约一处，执行边界保留

建议位置为仓库根`contracts/`，以跨语言数据/声明为主，不设Python服务或新平台。下面是**目标结构，不是本轮新增文件**：

```text
contracts/
  manifest.json               # 契约ID/版本、来源、读者、生成命令、fixture、发布依赖
  market-calendar.rules.json  # 日历唯一作者输入；迁移现有文件，不另抄一份
  market-calendar.sessions.json # 生成物；禁手改
  asset-identity.rules.json   # 稳定标识、别名、venue/DEX边界；不充当动态精度快照
  strategy-profiles.json     # 批准后的独立profile；避免全局默认混用
  interface-schemas.json     # 需要跨端传递的字段/单位/状态/能力约定
  conformance-cases.json     # 各原生读者消费的同一批确定性例子
```

文件按真实需求逐项落地，不先创建空目录/空schema凑平台。日历已足够作为第一个契约；资产身份、profile、状态schema逐批进入。profile的值将来若成为权威作者输入，原端相应值必须由它生成/派生，并退役手抄副本；不能只是增加一份说明JSON。

```mermaid
flowchart TD
  C[contracts：规则、版本、身份、测试例] --> P[Python现有读者与算子]
  C --> R[Rust quant-core / signal-builder / hl-client]
  C --> G[Go现有只读查询与运维]
  P --> B[选股与回测]
  P --> D[现有面板后端]
  R --> E[Rust实盘与保护状态机]
  G --> O[运维检查]
  E --> V[只读运行快照或账本投影]
  V --> D
  V --> O
```

各端保留现有本地函数/trait，不为了命名一致再叠一整层无业务价值的代理。Agent从manifest找到真实入口和作者；调用者拿到的是各语言适合的类型，而不是同一个带密钥/写库/下单能力的大对象。

### 必须保留的维护边界

1. **输入状态不可丢**：持仓列表要带完整性/时点；取数失败不能被适配器变成合法空列表。缺少订单身份不能变为新的已成交事实，资金费归属/NAV政策不随schema统一而启用。
2. **身份不重写历史**：保留`dual_mode_1h`契约ID与`momentum_breakout`显示名区别；不重写旧trade_id/alpha_name、C-09预期签名或历史实验指纹。
3. **版本有层次**：schema_version、规则数据版本/摘要、model/参数profile身份、实际运行构建身份分别表达。年份加新日历不是改模型；新时钟策略不能伪装成旧模型同参数。
4. **声明不授予能力**：只读API/取证工具不能因为共用接口就得到place/cancel或自动读生产库；Broker实现、账户硬风控和审批仍在原边界。
5. **导入无隐式启动**：纯规则读取不加载`.env`、开DB、建目录、连交易所；生产/研究/只读路径显式区分。新目录与import迁移要先审批闭包。
6. **原生部署需匹配**：Rust嵌入数据需重建；Python缓存需重启；Go CLI/服务各有采用步骤。新旧契约不可用时拒绝对应消费，不能静默读旧位置。既有Python/Go共用前端字节同源约束和双端信号对账继续保持；schema相同不能替代真实算法输出对账。

## 6. 可执行的实施顺序（尚未批准开工）

| 批次 | 具体成果 / 触点 | 验收与停止条件 |
|---|---|---|
| U1 日历契约归位 | 只集中已有两份日历JSON与契约索引/读者定位；同步Python的RULES_PATH/SESSIONS_PATH、生成器/CLI，Rust include_str，Go CLI调用约定、两端deploy清单与测试。现有原生读者继续复用 | 先取得目录迁移/import闭包计划确认；相同输入生成表逐字节不变，旧调用结果及策略时钟不变。复核所有部署位置，读不到不得回旧源；没有B模型窗口变更。不能只挪文件后漏发布JSON |
| U2 资产身份契约 | 共用静态别名/venue+DEX+native标识规则；分别明确display/base/instrument比较用途；接Python/Rust/Go实际转换与对账消费者 | 先用完整Go对账入口的同名跨DEX列表做合成复现；补大小写/别名/未知DEX正反例。精度来自meta；发单/仓位路径修改另行确认。市场分类/策略session不混作相同字段 |
| U3 profile与只读DTO | 在当前C-09和研究provenance基础上定义分开的有效profile、model/clock能力与参数来源；统一Python/Go配置/状态响应约定，保留共享JS | 默认生产签名、研究默认与HL有效覆盖保持；原生实际值/数据库未知/坏类型/失效数据/旧响应兼容都有例子。不得假称运行参数已证明，不重排面板或复活已撤回运行区 |
| U4 新模型真实需求到来时 | 在既有BaseFactor/算子/SignalFactor与装配白名单上接明确能力描述及唯一模型身份 | 不提前增加模型、多引擎、子账户账本或动态加载平台；新的信号/退出/时钟按研究、回测、Shadow及核心风控审批单独验证 |

U1是最小第一批，不要求一次迁移符号/路径/全仓所有import。物理路径配置、账本schema等目前只登记职责，不新开全仓重构任务。U2里的实际语义变化不能藏进U1“目录整理”。参数C-09不能自动重算预期值来迁就新配置。

上述U1闭包已确认的当前入口：`quant/config/market_calendar.py`、`quant/scripts/generate_market_calendar.py`、`check_market_calendar.py`、`quant-rs/crates/quant-core/src/market_clock.rs`、`quant-go/pkg/marketclock/calendar.go`及`cmd/xnlh-ctl/calendar.go`、`quant/scripts/deploy.py`、`quant-go/pkg/ops/deploy.go`；真实Python消费者包含dashboard/app、market_collector、sync_market_data及reference引擎/已有测试。Go的`--file`是显式路径，不应机械硬编码替换成只有本地可用的路径。完整消费字符串命中清单在证据索引中，包含测试/兼容入口；实现前还要按选定迁移方式重算动态导入和部署载荷，不把字符串扫描称为完整可执行依赖图。

市场时钟B的信号/执行接线仍是独立任务，本轮不借统一契约改模型。可以先定本方案与日历契约位置，再让B使用同一约定，避免B完成后再造第二份时钟；具体代码顺序需按下一批批准范围执行。

## 7. 证据、验证和本轮停止点

- [源身份与逐文件SHA/行号](shared-interfaces-survey-20261028/evidence.json)；[静态消费者清单](shared-interfaces-survey-20261028/consumers.json)。这些证明所读源码与调用点，不证明所有运行时动态路径均已执行。
- [纯输入探针结果](shared-interfaces-survey-20261028/probe-results.json)、[执行入口](shared-interfaces-survey-20261028/interface_probes.py.txt)、Go/Rust原文抽取辅助源与stdout均归档。Rust边界明确为独立纯函数编译；没有冒用缓存hl-client产物或完整引擎运行证据。
- 在同源checkout复现时，先将interface_probes.py.txt复制为`scratch/shared-interfaces-replay-20261028/probe.py`，再以WSL解释器`python -B`运行；源码读取根为脚本中的ROOT，须与证据commit对应。辅助源码/二进制只在该scratch目录生成，复现结束清理辅助脚本/二进制，引用过的原始输出保留；不要直接在归档目录运行临时生成步骤。
- 本轮只检查文档链接、源指纹/行号与探针可复现材料；不运行无关的13道全量门禁，不读取真实行情、私有库、盲测数据或凭据，不重新构建生产引擎。
- 新增的只有本报告/证据及看板调查记录；未创建contracts、未修改README/规则、业务、目录或生产。本轮完成的是调查与可审批建议，实施仍待具体批准。

## 后续U1进展

以上是066543a调查时快照。用户随后明确“开始吧”，U1已在独立候选本地实施，contracts现在已创建；完整范围与验证见[U1记录](CALENDAR_CONTRACTS_U1_CODEX_20261028.md)。调查原始指纹/探针仍保留原时点，不因后续文件迁移改写成当时已经实施。尚未合入或发布U1。
