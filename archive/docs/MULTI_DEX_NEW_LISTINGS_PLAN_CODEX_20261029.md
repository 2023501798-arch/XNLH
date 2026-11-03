# 多供应商与新增股票合约接入：调查与实施计划（2026-10-29，codex）

状态：调查完成，三批实施方案待确认。本轮只有文档，不修改业务代码、元数据缓存、数据库、生产池或服务；
未启用子代理、未连接生产、未请求账户数据、未执行公共行情API批量抓取。
对象是Hyperliquid的xyz/para/mkts/io四个优先builder DEX，并保留未来其他DEX接入的接口。
“新股”在本计划中指HL新上线的股票相关永续合约；不把HL首次发现当成现实股票IPO日期。

## 1. 本次起点与结论

- 代码基线origin/main=02defae029543373289d80b304c9014b42d94b31。
- U1共享日历、U2带DEX身份、U3三profile已完成本地实现；本会话此前已从fbe4a2c配套部署，
  执行记录b32c1c03644ebf006f865195cc5ea359cde5c532在独立发布记录分支，未在本规划中自行合入。
  规划引用的部署锚点另存multi-dex-listings-plan-20261029/deployment-anchor.json，不冒称本轮重新查云端。
- 现有系统**可以枚举全DEX和核对多DEX持仓，但选股/执行装配仍主要面向main+xyz**。
  不是“加三个名字就能交易”，也不需要另建供应商平台。
- 复用原Info API/WS客户端、hl_meta、hl-sync、FeedWatcher、现有v2选股、Pool Bridge及Rust执行。
  扩展的是供应商目录、运行元数据与接入能力，突破信号函数、参数、资金管理阈值保持。
- U2只承诺静态兼容别名/身份隔离，不承诺所有DEX的元数据、报价和下单装配已经齐备。
  U1只提供市场日历，不等于已完成相对纽约开盘的模型时钟B。

## 2. 已核对的真实调用链

| 环节 | 当前实际实现 | 对本计划的影响 |
|---|---|---|
| 全DEX发现 | quant/hl/client.py:182–285的perpDexs、逐DEX metaAndAssetCtxs、build_full_meta | 已有发现入口，应扩展它，不重写另一套枚举器；当前本轮没有实时标的数量/上新清单 |
| 动态快照 | client.py:291–306保存hl_meta.json；当前直接write_text | 尚未构成持续的上新/变更差分流程；计划补版本/原子发布/分DEX完整性，不混入静态contracts |
| 股票分类 | client.py:246–248把xyz归hip2_stock，其余builder_dex；并非证券品种权威分类 | 不能把para/mkts/io全部当股票；xyz中也可能含指数/商品，不仅靠DEX名决定交易资格 |
| Python识别/精度 | symbols.py:121–188载入快照和api_name；198–241有XYZ默认路由及缺失精度默认值 | 非xyz应保持显式coin；新可交易标的必须有确切元数据，不能靠默认XYZ/默认精度准入 |
| 历史同步 | hl-sync/src/main.rs:104–117支持从meta映射db_sym/api_coin并跳退市 | 已能复用多DEX的名字映射；watch_loop:602–620把任务构建在循环前，不应假定持续发现上新 |
| 选股扫描 | universe/run_daily.py:39–102仅hip2_stock/XYZ-候选，listing_date=None | 新供应商默认进不了该候选入口；首次发现/合约上线/现实IPO日期应分开记录 |
| 选股拉新 | universe/data_refresh.py:77–100仍筛hip2_stock/XYZ-；232–239落内部名和clean变体 | 需统一显式DEX身份和读取位置，避免多供应商数据在别名层相互覆盖 |
| 实际轮换 | run_daily.step35_v2_pipeline→asset_score_v2.compute_asset_scores→registry._check_rotation→pool_bridge | 活跃的是v2 Top5/14D；registry轮换不是要求每个候选依次经过全部旧状态，所以不能拿旧720bar/三轮升迁注释当唯一准入保证 |
| 评分与样本 | asset_score_v2.py:531–557核对有效评估数量，后续健康/流动性过滤 | 沿用实际函数/当前阈值；不把旁路hyperliquid_selector.py的15标的/100bar规则当生产标准 |
| 池桥接 | trading/pool_bridge.py:36–139按symbol/base/stock_code查规则及缺失默认，sync_pool负责单事务发布 | 同名股票不同DEX不能按裸stock_code LIMIT1取错规则；准备期不得写正式pool_symbols |
| Rust交易元数据 | hl-client/client.rs:576–630合并main+xyz并修正xyz asset ID；1806–1852取两类精度 | 持仓全DEX查询不等于可对所有DEX下单；需补完整DEX执行快照与身份校验 |
| Rust行情 | client.rs:650附近WS及1388–1419 REST均主要main+xyz | 新DEX开仓/保护前必须有本合约报价；不得借另一家同名股票行情 |
| 动态刷新 | engine.rs:1354–1369池名单变化时刷新本地metas | 不足以证明SDK的coin_to_asset、报价订阅同时更新；需联合接线验证，不能只刷新一张精度表 |
| 缺失精度 | engine.rs:2287–2291默认AssetMeta(2,4,10) | 新供应商准入应在能力层拒绝缺证据，不能让兜底精度代替交易规则 |
| 账户范围 | client.rs:766–844使用现有spot USDC权益与main margin字段 | 不从多DEX持仓枚举推导所有抵押币/账户模式都已支持；非既有结算口径先留目录/研究 |
| 采样与面板 | scripts/market_collector.py:239/615有xyz回退；dashboard有XYZ别名与统计口径 | 对显式DEX核对行情/显示来源即可，不新增运行页或重做布局 |

上述是静态源码事实，未升级为新供应商真实交易验收；本轮没有据此生成无界P1修复队列。
精确源码SHA见[源码指纹](multi-dex-listings-plan-20261029/source-evidence.json)，旧注释与实际调用冲突时以调用为准。

## 3. 统一接口放在哪里

沿用“静态规则在contracts，动态事实在运行数据”：

- contracts/asset-identity.rules.json继续维护U2兼容路由和有依据的别名，不塞入实时上新名单、精度或报价。
- 建议新增contracts/instrument-universe.rules.json，集中维护接入范围与政策：
  优先DEX、允许的品类/市场日历、已审核底层股票映射、发现/数据准备/执行启用开关。
  它是候选文件，尚未创建；schema/cases随具体实施固定，不把所有新规则都塞U2别名文件。
- 扩展已有hl_meta.json动态记录，或在其已有生成目录存版本化清单：
  observed_utc、snapshot revision/digest、各DEX获取结果、原生coin、dex_index、asset_id、
  szDecimals、杠杆/保证金模式/抵押币字段、isDelisted及source证据。
- 建议Python新增quant/hl/instruments.py作为目录/解析/差分的单一入口；旧SymbolResolver作为兼容适配器。
  Rust/Go消费同一语义的原生结构，不让Rust进程跨语言依赖Python运行。
- 数据主键沿用完整(venue, dex, native_coin)；底层股票underlying_id另字段维护。
  asset_id是交易所寻址值，不当永久历史身份；native coin大小写/命名空间保留原值。
- 历史XYZ-* /裸名只作明确的xyz兼容投影，不把para:XXX、mkts:XXX、io:XXX合并。
- 首次发现first_seen_utc、合约实际上线时间listed_at、最早可用bar、现实IPO日期独立。
  接口未提供上市时间就留缺失来源，不捏造；有清晰的待准备原因，而不是默默丢弃新标的。
- 动态快照要有所有者和唯一刷新入口；业务读者用同一revision。
  先完成全部校验再发布，失败保留上次有效快照并标明时效；不把部分响应覆盖成完整空表。

## 4. 三个实施批次

### M1：供应商与标的目录、上新差分

目标：系统能持续识别“哪家新增了什么、改了哪些规则、哪些抓取失败”，但不改变交易候选集。

范围（待实施前固定清单）：
- quant/hl/client.py、quant/hl/symbols.py；
- 新的目录入口及静态准入规则/对照用例；
- 复用现有CLI/脚本暴露discover/diff/check，不新建服务或控制面板。

行为：
1. 从perpDexs实际注册表发现DEX，优先处理xyz/para/mkts/io；未来新增DEX也能登记。
   “登记”与“允许进入股票策略”分开，不因注册表出现就自动启用。
2. 按DEX获取meta/contexts并校验配对、命名空间、数值与完整性；保留原注册表index，
   按官方规则校验asset_id，不能先删null再把下标重排。
3. 生成新增、规则变化、明确退市、重新出现等差分与first_seen。
   某家429/超时/少一页不是退市证据，不能删除它的既有目录/持仓身份。
4. 明确证券品类、底层股票、交易市场日历/结算模式；未确认者留目录，不能默认US股票。
5. 退市/同名重新上线保存历史状态，不能把旧合约历史无条件继承给新一期合约。
6. 快照原子发布、幂等差分、重启后不重复“上新”；元数据变化可触发后续重新准备。

验收：真实现有发现/解析入口的fixture覆盖四DEX同名、未来DEX、null索引、
坏精度/命名空间冲突、单DEX失败、重复轮询、规则更改/退市/重新出现。
验证仅目录产物变动；原生产候选/排名/池与旧xyz寻址保持。

### M2：历史行情、数据成熟度与选股桥接

目标：四家合格股票合约能准备自己的行情并参与离线/Shadow评估；正式生产池暂不开放新增供应商。

范围：
- hl-sync元数据任务更新、FeedWatcher/选股数据刷新；
- universe/run_daily.py扫描接入、实际rolling/context/v2评分查询身份；
- pool_bridge的精确合约匹配与只读check（本批不执行正式发布）；
- 必要的models/db增量元数据字段，迁移脚本与import调用清单实施前固定，不默认搬库。

行为：
1. 每条历史用本DEX原生coin拉取，落独立完整身份；同名四家数据不拼接。
   重复别名视图不得被当作多个独立样本用于评分或广度分母。
2. 新合约先回填可得历史，随后增量追平；检查已闭合bar、覆盖范围、缺口、精度、时效与重试。
3. 数据不足只标明实际缺口/等待积累，不用补零或借xyz历史造出可评估样本。
   官方candleSnapshot只给最近5000根；分页不能穿透此保留上限。
4. 按现有selection_hl、v2真实窗口/评估数量/健康/流动性规则准备，不降低门槛迁就新股。
   不擅定“刚上市满N天自动入池”，也不更换突破模型。
5. NEW/DATA-INSUFFICIENT等准备状态与现有交易状态机分层，先输出检查结果/Shadow候选。
   防止旧轮换中“目标池直接晋升”让尚未具备执行能力的新供应商穿过。
6. 现有720bar旧状态分支、v2至少评估次数等具体参数按实际链路形成资格表；
   若发现必须新增/改变准入政策，单独列差异确认，不顺手改成自定数字。
7. 同一底层股票多个合约的去重/路由政策要明确；在政策未确认前不让同一股票占多个生产名额。
8. **广度门禁参考宇宙与分母保持原定义**。新增供应商候选不自动加入breadth，
   避免只为接新标的就改变现有开仓门禁。
9. 发现/回填与生产共享IP时明确限频预算，采样层级和退避；优先保护现有对账/出场请求。
   不把“全部上新”无差别订阅高频L2以耗尽资源。

验收：真实刷新→落库→v2评估→只读池桥接，四家同名不串数；
短历史、新鲜但有缺口、forming/future、429、删除后重试、重启幂等均有定位；
原有xyz候选及门禁在相同输入下结果保持；正式pool_symbols零写入。
若研究收益/选股结果被用于决策，规格和可复现脚本进入quant/research，避免在scratch引用不可复现数字。

### M3：Rust执行适配、现有展示和受控放行

目标：新供应商合约达到与现有xyz同样的寻址、行情、保护、对账与成本归属要求，再允许现有选股流程使用。

范围：
- hl-client客户端的执行meta/asset ID/精度/报价订阅；
- engine/pool在装配、刷新与能力检查上的必要接线（属于核心路径，合入另行明确确认）；
- Go只读核查、原面板股票名/供应商/行情匹配及共享静态资源相容性；
- 不建Go网页服务、账户平台或新运行Tab，不修改信号函数/阈值。

行为：
1. 为所需DEX装配完整coin→asset_id、精度、杠杆/保证金模式和本合约行情；
   新开仓与已有持仓保护各自保留明确范围。某家停止接新仓不能停止保护其已持仓位。
2. 刷新联合更新目录、SDK coin_to_asset和metas/报价；验证通过后发布完整revision，
   不让新目录配旧SDK映射。SDK不能安全热换时，首版可采用明确受控重启，不默称已支持全链热更新。
3. 新可交易合约缺元数据、报价错源、过期、margin/collateral不支持时拦截准入；
   不靠默认AssetMeta或xyz回退给新供应商补洞。
4. 核对抵押币/USDC权益、保证金与手续费/资金费来源能否沿用现有账户口径。
   不在本批自行引入非USDC结算、多账户或追溯风控政策。
5. 同底层股票去重与路由先使用经确认的确定性规则；不自动择低费、跨DEX套利、
   多家同时下单或把同名不同合约当成同一仓位。
6. 现有表格/接口只补显式DEX和正确报价/名字，保持费用和执行日志对应的真实合约。
   用户需要时才设计展示方案，本计划不引入黑底运行信息面板。
7. 测试与Shadow通过后，形成固定供应商/品类/合约范围，由原选股/换池入口在既定节拍接入；
   发现上新不会即时开仓，不绕过回测→Shadow→受控实盘。

验收：四DEX同名从目录→行情→候选→池→SDK寻址→下单请求/部分成交/SL/撤单/
重启恢复→持仓/挂单对账→费用归属的真实入口离线端到端；不对账户发真实测试单。
纯xyz旧用例保持，新元数据缺失/某DEX降级不影响已有仓位保护。
发布前完整13道门禁；真实新合约成交/保护效果仍待自然事件，不冒充离线通过即已验证实盘。

## 5. 顺序、依赖与完成边界

1. 当前先确认M1具体范围，做目录/差分这一批；M1阶段不修改股票候选集与生产准入。
2. M1的身份/快照接口稳定后做M2，不与尚未实施的市场时钟B混改；
   U1市场分类/日历可复用，模型固定UTC仍是现状；相对纽约时钟B独立验证。
3. M2只能输出准备/Shadow结果，等待M3执行能力与政策放行。
   M3首次核心文件范围要列明，正常合入/副本/切换授权不由此计划代替。
4. 每批定向验证后才一次完整发布门禁；不因本计划纯文档重复跑code_check。
5. 已部署底座记录分支仍保留，计划分支不自行合入它；用户后续可以将纯文档分支攒批批准。

有限完成定义：以后某优先DEX上新时，不必逐个新增代码常量；运行目录会发现并说明准备状态，
相同合约的数据、身份和交易规则贯穿全链；合格后由既定选股决定是否入池。
未来DEX/新品类须由配置和可用能力决定支持范围，不承诺任意供应商或任意金融品种零改动上线。

## 6. 待M1实测确认的事实（不冒称已查）

- 当前四家实时注册顺序、标的数量、最近新增/退市名单：本轮未请求实时API，M1先取公共只读快照。
- 服务器hl_meta/hl-sync是否按某周期更新、实际任务参数与缓存revision：本轮未连接生产。
- 每家具体合约抵押币、市场品类/日历、保证金模式、可用历史和限频开销：以实测元数据/公开规则核对，
  不由名字猜测、不写死成四家相同。
- 实际生产v2准入与模型时钟B的验证结果：保持现行模型，此计划不授权切换。
- 多供应商同股票如何选一家：在实物对照后明确规则和影响，不在当前计划中用回测收益倒推选择。

## 7. 官方协议依据

2026-10-29查阅官方文档，未把第三方SDK文章当权威：
- [Perpetuals：perpDexs/meta/contexts](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals)：
  用实际注册表与分DEX元数据。
- [Asset IDs](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/asset-ids)：
  builder coin保留dex:coin，asset=100000+dex_index*10000+index_in_meta。
- [Tick and lot size](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size)：
  数量精度与价格有效位/小数约束，不只看固定price_decimals。
- [Candle snapshot](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint#candle-snapshot)：
  最近5000根、HIP-3使用DEX前缀；新合约历史不足不能靠翻页制造。
