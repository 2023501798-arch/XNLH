# T-OPS-32 首批非回测路径边界修复（codex；2026-10-20）

基线main@2a0ac36；用户明确“按这个范围修”，批准[五文件计划](T_OPS_32_NON_BACKTEST_PLAN_CODEX_20261020.md)。本候选只含五个业务文件、正式回归和文档；未合main、未操作生产。

## 改动与契约

- Universe行情显式目录缺库不再回退旧B；未配置仍自动发现，_DB_PATH不变。配置声明保持可导入，缺库按现有消费者返回无数据/报错，未改消费者全部错误语义，不声称统一成一个异常契约。
- Flask历史行情路径在既有dotenv加载之后判定显式目录，隐式server默认随后填充。显式目录缺库/损坏不回退；/api/pool的stock_perp明确valid=false/unavailable/error，其他只读接口和共享页面不改。未配置旧布局兼容。
- FeedWatcher默认参数构造时解析XNLH_DATA_DIR；显式文件与target_db优先，空/空白/NUL/目录路径拒绝，不以or回退。检查用mode=ro且关闭连接，缺失/坏库明确不可用；只有sync创建选中输出。CLI打印实际目标与错误。
- SignalAuditor行情输入和审计输出独立解析，默认遵守显式目录，显式参数优先；审计输出可初始化，行情只读且缺失不造库。相同路径/软硬链接输出不得把审计DDL写入行情。CLI可独立指定--audit-db，不传broker、不联网。
- Go诊断HL路径改用cfg.DataDir/hyperliquid_1h.db，其他三个角色不变。未改Go配置.env加载/回退或Rust。

## 测试与审查（全量结果随后补记）

- 新正式Python回归先在旧业务上7 failed/3 passed，Go valid/missing/corrupt均读旧B而失败；原始red-python/red-go日志和直接数字退出码保留。
- 第一轮候选定向42 passed/1 failed，暴露CLI缺错误/路径显示，已补；未修改失败断言迁就。
- 独立Python与跨模块审查发现dotenv时序漏洞：两类真实配置文件能设目录而显式标记尚未更新；探针复现并加入真实dotenv回归。首版新增测试错误要求提前导入Universe被面板dotenv重载，已收窄为Flask真实路径断言，保留red与red-v2记录；两反例在修复前均失败，修复后通过。
- 45项Python定向通过（新边界+HL auditor/feed+data_refresh+dashboard只读+回测源边界）；Go ops全包race与vet通过。独立Python、Go、通用跨模块审阅均已复核无剩余阻塞；语言审阅不替代全量门禁。
- Go tables覆盖valid/missing/zero/corrupt，stats覆盖HL有/无，trading/alpha/universe真实tables正例和输入/旧B哈希不变。保留Go既有语义：0字节库可以是空schema；stats缺库可跳过，不声称所有动作都非零fail-closed。
- Python子进程只读私有源码/合成库，网络禁用，默认dotenv禁用；两个配置文件场景仅准真实读取指定私有文件。测试不读取宿主.env/真实库。全量拟在user+mount namespace隐藏现有宿主凭据文件，避免Go既有配置测试触及真实.env；不更改业务加载逻辑或宿主文件。
- 原始日志与数字退出码：主仓scratch/nonbacktest-boundary-20261020/。当前不重复跑全量pytest；最终code_check --full待固定本提交后执行。

## 保留边界

首批只修显式目录这条链；Go LoadConfig的trading/universe回退、Rust detect_data_dir/各universe角色、共享resolver导入建目录及物理布局评估仍由T-OPS-32总项保留。未搬库/拔链、改import名称、改变模型或交易引擎；未部署、未读取生产库、未发送消息。
