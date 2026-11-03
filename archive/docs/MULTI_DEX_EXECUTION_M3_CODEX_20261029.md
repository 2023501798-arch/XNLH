# M3 多供应商执行准备与原面板报价兼容（2026-10-29，codex）

状态：最终本地实现及完整门禁已通过，待用户批次/核心合入确认；未合入、未部署，新增供应商默认不入场。

## 1. 范围与基线

- 用户在M1/M2交付后明确“开始吧”，并在本轮明确“继续”；批准本地实施，不含合入或生产动作。
- origin/main基点：02defae029543373289d80b304c9014b42d94b31；承接M2候选bf0139d84471d521ce4eb26d15f85db56fd0e7d2，保留M1/M2原提交，不重写历史。
- 分支：codex/T-FEAT-20261029-multi-dex-execution-m3。代号codex，独立执行；不启用子代理。
- 未连接生产、读取凭据/生产数据库、下真实订单、操作正式pool_symbols或配置调度。

## 2. 实现

| 位置 | 职责 |
|---|---|
| contracts/instrument-execution.rules.json | prepared DEX、旧入场兼容范围、逐合约审阅绑定；新供应商reviewed_contracts为空 |
| hl-client/execution_catalog.rs | 同一启动快照生成原生coin、真实注册索引、SDK asset ID、精度、保证金/抵押币约束、分DEX报价和TTL |
| hl-client/client.rs、broker.rs | 实际REST/WS/SDK接线、杠杆回执检查、入场能力检查、精确撤单和旧仓保护 |
| xnlh-real/engine.rs | 池变化时真正替换metas；缺精度不入场；同底层已持仓/在途意图占位；本原生合约订单归属落盘 |
| xnlh-real/cost_attribution.rs | 以已确认订单归属的原生coin核对流水，保留完整DEX；费用数量/分配/最终性算法不改 |
| dashboard/app.py、双份panel.js | 既有报价栏按池及旧仓订阅DEX，原生/规范键不串价；不改模板、样式、页面布局或增加运行Tab |
| Python/Go deploy manifest、contracts/manifest.json | 新规则的发布闭包与读者索引；不执行发布 |

测试文件包括execution_catalog_tests.rs、multi_dex_execution_tests.rs、offline_fixture.rs、test_multi_dex_display.py及既有契约/打包测试。
Cargo仅增加离线夹具feature和dev-dependency feature引用，未增加新包或修改Cargo.lock；正常release不编译离线HTTP假交易所/已知公开测试私钥构造入口。

### 启动、刷新和保护

1. 真实perpDexs注册表保留null槽位，不将失败猜成xyz=index1。逐prepared DEX核验meta，再取注册表复核同一装配过程未重排。
2. SDK的meta与coin_to_asset由同一Catalog装配；去掉SDK自行推导的错误builder ID及本broker不使用的spot别名。
3. 每家报价独立接收时间、5秒TTL；main或xyz新报价不刷新para/mkts/io。REST回退只取对应DEX；WS按原生coin命名空间分组，不假定官方消息必有dex字段。
4. 正常入场检查由真实HlClient触发metadata复核，距上次复核至少60秒；这不是另建一分钟定时任务。无换池时同样复核。
5. 短暂请求失败只标记该DEX入场不可用，后续复核恢复；已知快照上的reduce-only止损、退出与精确撤单仍可用。
6. 已确认注册索引/规则变化会暂停相关DEX新入场，须受控重启发布完整快照；签名操作另按逐个既有Binding判定。新增其他合约不会封死身份未变的旧仓止损/退出/撤单；只有该旧合约本身寻址/规则变化或消失才锁住其旧寻址，已存在止损不会被本代码撤掉。不得把“整DEX新准入待更新”和“本合约旧寻址已变化”混为一类。
7. 报价429单次即中断本轮后续DEX查询，并沿用5秒进程冷却；metadata429也中断整个扫描，不重试完整扫描。每个metadata请求之间有150ms间隔。
8. 数量只验证现有lot网格，不把已按quant-core取整的数量再次向下取整；价格保留5位有效数字处理，再使用原quant-core round_price落到官方6-szDecimals小数约束。这会修正过去过粗的执行小数位，不改变信号或风控阈值。

### 准入不是自动开仓

- 正常兼容范围仍为main/xyz；para/mkts/io仅具备准备和受保护操作能力。
- reviewed_contracts逐完整instrument_key声明underlying_id、市场/品类及固定规则；默认空表，无新增供应商开仓授权。
- 首版新准入能力限US股票/ETF/指数、USDC token0、实际杠杆/模式更新成功且规则相符的合约。既有KR/JP等旧xyz逻辑保持；非US/非USDC/任意新品类不冒称已支持。
- 新审阅US合约若原信号分类器将其判成KR，直接拦截；没有复制一份信号函数，也没有改原模型分类函数、固定UTC或阈值。
- 同underlying_id的已持仓及未确认订单占用同一暴露位置；不做自动择价、跨DEX套利或四家同时买入。已有未知底层持仓时保守拦截新入场。
- M1发现、M2私有历史/离线v2、M3执行规则各有职责；本轮没有把离线候选写入正式轮换或广度分母。实际放行仍须固定合约范围与回测/Shadow结果及用户批准。

## 3. 真实入口离线验证

所有HTTP/WS假交易所仅绑定127.0.0.1；使用真实SDK签名序列化和实际业务函数，未请求账户网络接口。

- 四家同名ACME：保留注册表空槽后，asset ID分别为110000/130000/140000/150000；原生coin与大写内部符号不串台。
- 真实SDK回路：杠杆回执、入场部分成交0.35、reduce-only止损、按cloid/oid撤单；SDK出站数字ID逐项断言。
- 真实交易引擎+私有SQLite：冻结突破因子产生信号→成交→首次止损→订单归属落盘→重建引擎→保留入场时间与SL→实际HTTP查询持仓与挂单→超时退出。仅交易所边界为fixture。
- 同底层两家同时出信号，只形成一笔入场及其保护单；私有持仓/资金测试数据不能当成生产状态。
- 原生oid归属的费用测试覆盖四家，费用守恒与旧算法一致；其他DEX同名流水/错归属拒绝分配。
- metadata单家500隔离、429短路、装配期间注册表变化、精度/布尔字段损坏、空报价、坏价格、跨DEX时效、杠杆拒绝均有反例。
- 原池切换到新合约时复用启动的杠杆配置接口（cross失败再试isolated），固定杠杆值不变，真实HTTP回归确认无需重启即可获得新资产回执；失败仍禁入，不猜测成功。
- 确认规则变化后，即使后续恢复旧响应也不解除入场/受影响旧合约的重启闩锁；暂时请求失败则能恢复，旧仓保护仍走已验证快照。
- 原面板真实双份panel.js在Node虚拟浏览器中执行WS订阅/回调，四家同名报价分别为100/200/300/400；换池追加订阅不重复。后端报价helper从真实app.py AST加载，验证当前池和移出池旧仓的订阅身份。

范围边界：Python目录/离线v2和Rust执行为相邻阶段各自真实入口测试，不声称一个跨Python进程/SDK/collector全部连成同一次在线交易；生产构造器仍需线上公共API及SDK初始化。本轮不是新合约实盘验收，也未证明资金费最终分摊。

## 4. 验证记录与返修

- hl-client：76项库测试+3项类型测试通过；原23条前向路由兼容向量保持。
- xnlh-real：338项全套回归通过，包含四家真实引擎回路、同底层去重、原生费用归属。
- Python目录/历史/契约/发布布局关联177项通过；4条NumPy运行警告来自私有评分fixture的非有限输入测试，未写成无警告。
- 面板/双端配置/Flask只读关联28项通过；没有生产HTTP请求或布局变更。
- Rust契约审计：实盘ERROR 0 / WARN 38。新增C-06两处提示为lot网格合法性验证中的nearest运算，仅校验不重算出单数量，人工核查后保留提示，无新增豁免。
- 标准workspace check、clippy -D warnings、fmt及完整workspace test（611项通过）的前轮结果见targeted-v3/receipt.json；逐合约保护隔离后的工作区612项及3个release重建通过，见targeted-v4/receipt.json和release-build-provenance-v2.json；前轮609项与Go运维包回归结果见targeted-v2/receipt.json；首轮targeted收据及失败日志不覆盖。
- 额外all-targets Clippy模式被既有测试lint阻断，未写成通过、未加抑制。标准workspace模式另行验证，详见review-limits.json。
- 首轮workspace回归9项未通过：入场周期统一刷新碰到旧fixture的独立元数据注入；已将周期复核收敛到真实HlClient能力入口，保留其他Broker契约，原测试断言未改。修正后的引擎337项已通过。
- 本轮期间的局部编译/静态检查错误按实际定位修复；未将首轮局部检查冒充一次全部通过。

### 完整门禁首轮与后续复核

固定6cab8eb首轮完整门禁12/13，真实退出码1，失败为TESTS：5 failed / 862 passed / 5 skipped。
失败节点从quant/.pytest_cache取得，全部是既有采集器进程SIGTERM/flush用例；没有从门禁摘要取得原始trace，不能独断为“已证明环境原因”。
同一采集器/测试源码的五个节点随后独立复跑5通过、15 deselected（9.62s）；没有修改采集器、放宽断言或更改门禁。
完整门禁v1收据及原始摘要保留，后轮使用标准pytest JUnit XML附加观察输出，以保留具体失败断言。

第二轮固定60c1527仍为12/13，TESTS为1 failed / 866 passed / 5 skipped。
标准JUnit记录明确唯一失败是rest-sleep子进程5秒内没有READY（用例5.071s），尚未进入停机计时。
因此只在test_market_collector_shutdown.py将两处启动准备等待统一为30秒，原3/4秒停机、返回码、flush条数、锁释放断言全部保留；生产采集器源码零改动。
增加真实子进程在准备阶段延迟6秒的反例，仍执行原3秒停机/落盘/锁释放断言，整文件21项通过（20.85s）。
这是测试准备边界修正，明确不是“所有测试条件零变更”；门禁源码与业务断言没有放宽。第二轮原始摘要、JUnit、直接收据全部保留。

此外，复核补齐换池后新资产杠杆回执装配及低于一个lot的数量拒绝；新增真实换池与SDK请求前拒绝测试。
后轮会重新固定提交，重建当前源码的Rust release供对账（本地构建，不是生产部署），再跑完整门禁。

第三轮固定461ccf5完整13/13 PASS，直接退出0，868 passed / 5 skipped，428.53秒；业务指纹不变，Go现用工具恢复，完整JUnit无失败。
收尾按上新情形进一步复核：加入para:BETA而ACME规则不变，旧实现将DEX级入场闩锁错误用于ACME保护；真实HTTP反例先红，撤单报“controlled restart required”。
修正为DEX级新准入状态与逐既有合约unsafe_bindings分开；仍不热换SDK，新合约不放行，但ACME止损/退出/撤单保持。ACME本身精度/寻址发生变化时仍封锁旧签名并要求重启。
反例和处理见protection-on-listing.json；第四轮在这处核心修正后重新固定源码验证，不将第三轮通过冒充最终源码通过。

## 5. 集中源码复核

按Rust评审技能核对C-01..C-10：新入口错误传播、确定性cloid、reduce-only方向、已有止损先挂后撤、既有单进程锁及状态事务、UTC和C-09签名保持。没有修改config.rs、breaker.rs、gate.rs、signal-builder、sltp-engine或quant-core。
新默认规则不扩池，signed请求从本次验证的快照解析原生coin和asset ID；未根据未知规则发单。核心hl-client/engine及费用身份变更仍须在合入时单独明确确认，不能由本地自审代替用户批准。

## 6. 交付与完整门禁

最终固定业务提交：b1250b85437843396610b06668dcf0c9bfacb504。

- 完整命令：python quant/scripts/code_check.py --full，标准门禁代码保持；仅附加标准JUnit观察输出。
- 结果：13/13 PASS，proc_returncode=0；内部433.86s，外部单调434.36s；TESTS 868 passed / 5 skipped / 4 warnings。
- [直接收据](multi-dex-execution-m3-20261029/full-gate-v4/receipt.json)、[原始摘要](multi-dex-execution-m3-20261029/full-gate-v4/full.log.gz)、[JUnit](multi-dex-execution-m3-20261029/full-gate-v4/pytest-observation.xml.gz)、[5项跳过明细](multi-dex-execution-m3-20261029/final-skips.json)均保留；未把skip写成覆盖通过。
- raw log SHA256：4d9c67e994f8eaa2ba50d811981ae1a2f606574b52fafaec53904ee56831af1d；压缩回环校验通过。
- Rust工作区612项通过，check/clippy/fmt通过；3个当前源码release构建通过；最终对账使用本轮新构建xnlh-ops（fcbbfadb…）与backtest-cli（742dd774…），不是把旧ops缓存当新实现。
- M3本地real产物为e7f04cd5ca178e742357ed8dd6c46e99dee26f619c81c497ff3a895b10806b5c，仅构建与离线验证，未上传/运行生产。
- 业务指纹零变化，采用中的Go工具恢复为023a2338…；前两轮12/13、第三轮通过与最后保护修正的证据均保留，没有覆写失败为成功。
- 源码复核无新增阻塞项；额外all-targets旧测试lint边界按review-limits.json保留，不冒称它也通过。
- 收尾日期为用户本地2026-10-30；机器取证时刻为UTC，见各收据。最终文档提交不改变受测业务源码。

候选包含M1/M2祖先，可在用户批次确认后按依赖一次快进合入；本轮不自行合main，不替换已采用Go巡检工具或执行任何生产部署。
