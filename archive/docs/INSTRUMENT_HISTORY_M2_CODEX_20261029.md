# M2：多供应商独立历史与离线评估（codex，2026-10-29）

## 1. 交付与授权范围

用户在M1候选完成后明确“开始”，本批实施M2。分支
`codex/T-FEAT-20261029-instrument-history-m2`从最新`origin/main=02defae`创建，
承接本人的M1三项提交（本分支为4171d4a、3a480ce、b29715a）。
这是含M1依赖的联合候选，不应先单独合原M1分支再直接快进本分支。

不启用子代理；实现者自行审阅，不声称独立审计。未连接生产、读生产库/凭据、
修改调度、部署、采用新二进制或合入main。既有共享底座发布记录仍在b32c1c0独立分支。

## 2. 固定文件和调用闭包

| 文件 | 本批变化 / 默认入口 |
|---|---|
| quant/hl/history.py（新） | 显式离线目录、标记SQLite、完整身份/代际/规格绑定、严格整批校验、增量/补缺及覆盖报告 |
| quant/hl/client.py | 原Info客户端增加原生coin candleSnapshot；仅新调用提供实际预算权重，旧请求默认行为保持 |
| quant/universe/catalog_pipeline.py（新） | 实际rolling→quality→context→v2→只读桥接，私有DB，每次重放独立目录 |
| quant/universe/run_daily.py | 三个catalog子命令在main的生产锁/全局init_db之前分流；无参数原流程保持 |
| quant/universe/rolling_engine.py | 可选显式OHLCV/市场，原默认loader和计算保持 |
| quant/universe/context_features.py | 可选显式OHLCV；同样截断至评估日前30日，原公式保持 |
| quant/universe/quality_scorer.py | 可选私有DB；该路径只读评估日前历史，原无参路径保持 |
| quant/trading/signal_builder.py | 仅增加可选US/KR市场绑定，复用原固定UTC时窗/共享信号；未传时原分类保持 |
| quant/trading/pool_bridge.py | 新增纯metadata预览，严格完整键；不调用sync_pool、注册symbol或分配权重 |
| quant/scripts/deploy.py、quant-go/pkg/ops/deploy.go与deploy_test.go | 把新离线模块纳入实际发布包的静态依赖闭包；不启用离线任务 |
| quant/tests/test_instrument_history.py（新） | 原生HTTP夹具、真实评估、正反例和真实run_daily子进程隔离 |

没有搬库或重写import路径；不修改既有universe模型/表结构。
catalog专用SQLite仅在明确指定的离线目录建表；既有生产数据目录和项目业务目录拒绝作为输出位置。
本地M2并不为hl-sync配置新watch任务、不替换FeedWatcher默认刷新链，也不声称云端已能自动发现/回填。
新catalog_pipeline本轮仅用于本地显式工作流；因run_daily静态导入它，两套发布清单须包含该依赖以维持现有闭包契约。包含文件不等于启用任务，本批不安排生产发布或调度。

## 3. 数据和评估契约

- 主键绑定catalog_id、完整instrument_key、generation、spec_digest；SQLite保存绑定JSON与目录快照。
  不剥离DEX前缀，不借xyz历史；重上架或规格变化后必须重新准备对应历史。
- 请求只用native_coin，interval=1h，endTime为UTC当前小时起点减1毫秒。
  每行严格校验s/i/t/T、整点对齐、完整闭合、有限且正的OHLC、非负量与价格范围。
  冲突重复/坏条目使整批失败；同值重复去重。
- 首次取可得历史，之后从所需范围的最早缺口补取，并重取最近两根闭合bar。
  每次至多5000小时；不使用翻页突破交易所保留上限。
  失败不写任何bar，但持久化失败记录；空响应也不沿用旧成功状态。
- 覆盖检查按现有90D最大窗口的实际含端点口径要求2161根小时bar；这不是新股“满N天自动准入”规则。
  任一所需小时缺失即报告实际缺口，不补零。不根据first_seen伪造真实上市日期。
  该完整网格是离线完整窗口的准备条件，不能声称等同旧生产所有数据政策或EMA收敛证明。
- 只有目录中明确reviewed且market为US/KR的equity/etf/index进入离线评估。
  未审分类可拉原始历史，但不会因名字像股票而自动进入评分。连续市场/其他分类不冒用股票模型。
- 可选session只绑定到已经存在的US/KR固定UTC分支，保持13..20和0..6时窗及14/15/16、1/2/3入场小时。
  不启用随纽约开盘移动的市场时钟B。此输入避免新DEX名称去读取宿主成交量指纹、误猜市场。
- 每次评估使用新私有DB，按用户明确给出的日期升序真实重放；每个日期只消费该日之前数据。
  不复制旧评分凑次数，v2仍读取此前至少2次评估及原健康/流动性/排名阈值。
  多个历史日期的重放不是多个自然观察日或Shadow实盘经历。
- 使用selection_hl原回测引擎配置，共享信号、SLTP、context、quality及v2数学逻辑；
  离线评估没有生产组合相关性参考，向quality传入空production_symbols；这不代表实盘组合多样化已证明。
  成交量百分位只在明确指定的完整合约集合中计算，不读全局alpha_os、不扩展XYZ别名。
  它是显式离线合约cohort，不是现有生产参考宇宙；多家同底层路由政策尚待M3，不能占用多个生产名额。
- 输入帧摘要、目录摘要、代际/规格/分类、实际评估源码/配置指纹和实际评估次数随report及私有DB保存。
  最终报告完成前出错会删除暂存评估；每次成功输出独立目录，不覆盖旧结果。
  保存的是输入manifest/摘要而非完整历史归档；若实际评分被用于研究决策，须另按quant/research纪律冻结当时workspace、规则和环境，不依赖可变历史库永久复现。
- 原评估器在零亏损样本可返回PF=Infinity。JSON报告显式用字符串保留Infinity，
  不伪造0、上限值或改变底层计算；NaN指标拒绝输出。底层原全赢样本稳定性计算会产生既有NumPy警告，
  本批测试如实保留，不顺手修改评分政策。
- 只读桥接输出asset_id、精度、抵押和底层身份，selection/execution始终false；
  不调用旧sync_pool(persist=False)，因为该旧入口即使不落盘也会修改进程配置。

## 4. 显式使用入口

全部在WSL中执行；以下路径为模板，目录及合约必须来自当前M1目录。

```bash
python -m quant.hl.client catalog-discover --output scratch/catalog/catalog.json
python -m quant.universe.run_daily catalog-prepare \
  --catalog scratch/catalog/catalog.json --workspace scratch/catalog/offline \
  --instrument hyperliquid/xyz/xyz:AAPL --hours 5000
python -m quant.universe.run_daily catalog-readiness \
  --catalog scratch/catalog/catalog.json --workspace scratch/catalog/offline \
  --instrument hyperliquid/xyz/xyz:AAPL --eval-date 2026-10-29
python -m quant.universe.run_daily catalog-evaluate \
  --catalog scratch/catalog/catalog.json --workspace scratch/catalog/offline \
  --instrument hyperliquid/xyz/xyz:AAPL \
  --eval-date 2026-10-26 --eval-date 2026-10-27 --eval-date 2026-10-28 --eval-date 2026-10-29
```

当前仓内reviewed_instruments为空：上例会明确报告classification_required，不承诺AAPL可评分。
先核对经济分类及来源，再单独审阅规则差分；本批没有自行填入真实股票映射。
prepare首错停止剩余请求；单进程保守预算120权重/分钟，重试最多2次，遵守原退避。
该预算不在其他进程/共享IP上预留额度；未安装任何自动任务。
readiness不满足退出1；evaluate缺任一请求窗口报告incomplete并退出1，评分候选为空不强造入选。

## 5. 验证

### 定向与关联回归

最终组合命令：

```bash
PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider \
  quant/tests/test_instrument_history.py quant/tests/test_instrument_catalog.py \
  quant/tests/test_signal_unification.py quant/tests/test_signal_builder_contract.py \
  quant/tests/test_pool_bridge.py quant/tests/test_pool_rotation_roundtrip.py \
  quant/tests/test_strategy_profiles_contract.py quant/tests/test_hl_infra_hardening.py \
  quant/tests/test_hl_signal_auditor.py
```

149 passed，25.51s；4条来自全盈利边界样本的既有NumPy警告。
M2自身32项参数化测试；覆盖四家同名、逐项坏响应、请求权重/429/超时、幂等/补缺、
短历史、规格与重上架隔离、过期/未分类、目录/软链/异库、删除后显式重建、
实际非空v2候选和桥接、失败输出清理、截断后数据扰动不影响此前评分。
真实run_daily子进程以SQLite审计钩子拒绝任何非离线目录连接。
US/KR两类同输入下默认/显式评估逐字段一致；真实流水线禁止旧loader/宿主分类器，
并用连接守卫验证所有数据库连接落在私有目录。

先写测试时缺模块失败，开发过程的fixture价格断言/模拟API未按请求范围裁剪、
URI审计钩子未解码、全赢PF无法JSON编码均已定位并修正；没有放宽生产门禁断言。
public-v1不用于策略收益论证，合成数据测试也不用于挑选实际生产股票。

### 官方公共接口（非生产服务器）

2026-10-29 10:13:15 UTC：
xyz:AAPL、para:10Y、mkts:BVIV、io:NVDA分别收到4根闭合1H bar，4/4严格解析和落盘通过。
这些是按明确样本验证四家传输，包含非股票样本，不宣称四家股票全部合格。
分类保持未审，正式选择/执行均false。
原始请求/响应、目录、带标记的公开行情SQLite压缩快照和收据保存在
[public-v1](instrument-history-m2-20261029/public-v1/receipt.json)，执行wrapper同目录归档。
没有调用账户接口、读取任何私钥/生产库。

官方依据：
[Info candleSnapshot](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint)
（原生coin、最近5000根）；
[限频说明](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/rate-limits-and-user-limits)
（Info基础权重及candleSnapshot按60项增加权重）。
本地预算保守向上取整，不能等同交易所动态限额保证。

### 完整门禁

首轮固定c038945执行原始code_check.py --full，12/13、直接退出1；862通过/1失败/5跳过。
失败为test_static_runtime_import_closure_stays_inside_release_manifest：新catalog_pipeline未进入两套发布清单。
原门禁/测试断言保持；补齐两端真实清单，并将新模块加入Go must-have断言。
反例及直接退出码保存在[import-closure-failure](instrument-history-m2-20261029/import-closure-failure/receipt.json)。
完整失败轮收据在[full-gate-v1](instrument-history-m2-20261029/full-gate-v1/receipt.json)。
补足后reference_layout+M2定向37通过；Go ops测试与gofmt检查通过。新固定提交18338eac250de2038cd9690eac36f045101c2a24再跑原始完整门禁。
最终13/13 PASS，863 passed / 5 skipped / 4 warnings，子进程直接退出码0，
门禁115.54s / 外部单调115.72s。原始日志SHA256：
`5e05bd737a7adcd916c3d691f40930e93abc4099bd87af718192e04fb46f27d1`。
[最终收据](instrument-history-m2-20261029/full-gate-v2/receipt.json)与完整gzip日志、
执行wrapper和业务指纹同时归档；业务指纹无变化，C-09与52项参数审计保持。
采用的本地Go工具在门禁构建后恢复为023a23381896fbe1b880a07700cbf0e15a495fa4e48631e3a0d4bf693f4b5ec6，
没有以门禁构建的2b24ca94替换日常工具。未连接生产；DATA分项显示的是本地输入池，不能当成最新云端生产池。
具体源码、退出码、原始日志及指纹以后续同目录收据为准。

## 6. 保留边界

M1/M2候选未合、未部署；M3执行SDK/精度/订阅/保护/归属和同底层路由尚未实施。
模型市场时钟B独立保留。不能把四家公共传输、离线可评分或v2候选当作实盘接入验收。
