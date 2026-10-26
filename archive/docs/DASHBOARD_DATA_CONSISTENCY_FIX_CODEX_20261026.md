# 面板一致性五项修复（codex；2026-10-26）

user明确“开始修复吧”。基点758f8f9，承接003c023纯评估及两次已发布证据，原文档分支不重复合。三个业务文件仅app.py与两端共享panel.js；不改Rust、下单/风控、模型、SQL结构、壁纸/透明度、费用数值或Gunicorn，不连接生产。

## 改动与真实接线

1. Tab监听只绑定带data-audit-tab的导航；更多按钮仍用原样式，分页25→50不会关闭信号Tab。
2. 权益估值只用自有live缓存内且全局时钟、标的recv/event时钟齐全/有限/非未来/15秒内的价格。陈旧参考K线保持行情展示，账户回退新鲜持仓快照标记价，权益调整只计相对快照的PnL差，不重复加减。实际HL生产者为hl_ws，已有每标的时钟；CCXT REST使用交易所timestamp和本地接收时钟，缺字段不脑补事件时间。
3. 基线错误由ValueError携带上下文返回账户不可用503；明确零配置、可证明全零历史与无覆盖/NULL/负值/损坏分开；缺覆盖不写零。没有自定义项时仍使用首条正权益，只读事务保证这几次基线查询同一快照。
4. OPEN行统一来自已验证DATA.positions，取消独立/api/positions轮询缓存。fast成功/失败回退、90秒账户过期均同步重绘交易区；闭合成交获取失败清旧列表并显示失败，不清有效持仓。真实/api/trades遇数据库错误返回503；共享脚本也拒绝旧200错误数组。涉及的显示字符串转义，不改原账本金额。
5. 时间损坏的信号保留为time_valid=false、utc_ts=null，显示“时间异常”并在计数中提示；不编造时间、不丢状态、不改库。SQLite显式rowid别名确保带id主键的真实表也有稳定record_id。正常UTC/同日状态/排序兼容保留。

## 验证与证据

- 首批五项反向测试在旧实现19失败/3通过，原日志保留。非有限价格保持既有JSON拒绝503边界，后续测试明确此预期；不会用无效数字估值。
- 增补真实Flask响应→真实共享JS持仓渲染、缺表trades→JS、旧200错误数组、标的缺recv/event、快轮空仓、90秒过期、闭合交易失败恢复、损坏/混合时间、真实零和NULL/负值历史。
- 费用测试直接注入成功数据时补ready状态；既有配置失败隔离测试补已验证账户状态，保持金额/仓位不因配置失败被清空的原断言，不放宽9列/费用精度或账户校验。
- 最终9个相关模块89通过，无跳过。中间费用夹具2失败、旧配置夹具4失败均保留；补齐夹具真实状态及消费链后通过。
- 真实Chrome桌面及CDP390手机已测：更多点击后Tab保持active、50行；金额两位、原透明度、无横向溢出，无JS错误。浏览器使用localhost合成API、禁外网/替代WS，无生产数据。
- 使用用户已允许的一个只读审阅者集中复核；查出的同一失效链三组问题与过期DOM补齐，最终无阻塞。审阅者未改文件/跑测试/联网。
- 固定候选后的完整门禁及直接退出码随后据实归档；本轮未合入、未发布。

历史评估与损坏输入反例见DASHBOARD_CONSOLIDATION_CODEX_20261026.md。旧96回测快照未重验仍按原登记；本批不变更回测基准或门禁断言。

## 最终验收

固定业务源890ee5565bab2e53353e68c3693c445348a13c47。完整门禁13/13，子进程直接捕获退出码0，单调耗时139.80秒；TESTS 573通过/5跳过，既有跳过不算本批已验证。原模型、参数核对52/52，既有Rust/Python与Ops对账、Go静态同源/构建均通过；本批不重建Rust生产二进制。

源审最终确认无剩余阻塞。最终真实浏览器：桌面1418/scroll1418、CDP手机390/scroll390，无JS错误；25→50→61行、更多末页隐藏、Tab始终active，1条坏时间记录可见并计数。金额/原透明度不变。完整门禁一次执行通过，未修改门禁或回测断言。

[完整原始日志](dashboard-data-consistency-20261026/full.log) · [直接退出码](dashboard-data-consistency-20261026/full.json) · [最终定向](dashboard-data-consistency-20261026/targeted-final3.log) · [首轮反例](dashboard-data-consistency-20261026/red.log) · [桌面](dashboard-data-consistency-20261026/desktop.png) · [390手机](dashboard-data-consistency-20261026/mobile-390.png) · [390交互收据](dashboard-data-consistency-20261026/mobile-390.json)。

正式候选承接评估及先前两次发布记录，不重复合原文档分支。临时本地副本/脚本和软链清理；源数据库与生产均未改。本轮停在待用户合入，未部署。

## 最新主干集成复核

推送前发现远程主干已由758f8f9前进到1fa9d63（他人的pytest-xdist并行加速及sync_assets工具）。保留其三文件原样，从最新主干创建codex/T-FIX-20261026-dashboard-data-consistency-sync并顺序承接本批三个自有提交；原2241f41分支由本集成分支替代，不重复合入，不强推。

组合候选d3d73c61983f15ae644355c874b0be773b00127d与原候选的面板业务及测试差分为空，requirements.txt/code_check.py/sync_assets.py与新主干差分为空。

- 首次组合全量12/13，直接退出1；TESTS中test_engine_exchange_switch.py的两项失败（571通过/5跳过），失败原始输出保留。原门禁使用--tb=no，此轮未保存堆栈，不能认定具体原因。
- 两项单独执行2通过；全套相同并行参数573通过/5跳过；将engine_fixes模块排在exchange_switch模块前执行22通过/3跳过，均未复现。未改这些测试、断言或调度参数，不把推测的环境/顺序原因当作事实。
- 增加仅保存失败堆栈的只读pytest observer后执行最终完整门禁，13/13，直接退出0，单调89.87秒，TESTS 573通过/5跳过，无失败堆栈产生。旧间歇失败原因仍未确认；保留为测试稳定性观察，未宣称已修复。
- 最终完整日志SHA256：00d5b0c763823ed3069a94fd57d6cfaa342680dcde8974f58f86d4ba346fffc7。observer不修改测试、断言、跳过或调度；源码随收据归档。

[组合首轮日志](dashboard-data-consistency-20261026/integration/full-integrated.log) · [组合最终日志](dashboard-data-consistency-20261026/integration/full-integrated-final.log) · [组合最终直接收据](dashboard-data-consistency-20261026/integration/full-integrated-final.json) · [并行诊断](dashboard-data-consistency-20261026/integration/parallel-detail.log) · [顺序探针](dashboard-data-consistency-20261026/integration/order-probe.log)。

本轮只提交、推送候选，未合入main、未连接生产或部署。后续合入只使用带-sync的最终候选分支。
