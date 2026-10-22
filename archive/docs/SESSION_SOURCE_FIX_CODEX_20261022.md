# SD-01 时段数据源边界与缓存修复（codex；2026-10-22）

## 范围与已有交付

用户“继续工作吧”，承接看板SD-01/P1两文件计划。本轮仅quant/config/session_detect.py及quant/tests/test_session_detect.py，不改信号消费者、种子名单、KR/US窗口、60%阈值或模型参数。没有生产连接、读库、部署或真实通知。

基于最新origin/main111b761创建codex/T-FIX-20261022-session-source，再快进纳入codex自己此前待合的4610b08/dd20c52发布文档。它们仅记录上一轮EF-01已发布的收据，旧部署分支不再单独合；本轮不据历史记录宣称生产当前状态。主工作树CLAUDE.md/.claude/settings.json两项用户删除保留。

## 缺陷与修复

真实消费者trading.signal_builder.classify_session未指定db_path时，会先调用默认发现；旧实现显式A缺库后继续发现B，或config.paths已在旧环境B导入后优先读取B；默认缓存以None而非已解析路径作为键，切换来源仍可能返回旧市场分类。相对文件名切换工作目录、变更lookback和同文件/WAL更新也能沿用旧缓存。

修复顺序：
1. 显式db_path仍最高优先。默认发现先看本次XNLH_DATA_DIR，角色按hyperliquid_1h→alpha_os优先；缺库返回所选目录中的缺失路径，读取结果为None，不跨去旧布局。首选文件已存在但空/坏/为目录时仍未知，不用次选角色掩盖。
2. 没有显式环境时保留原config.paths/旧布局发现；已存在hyperliquid→alpha软链保持兼容，没有移动数据库或重写import。
3. 查询前解析实际绝对路径；缓存键为标的/解析后的路径/lookback，缓存值附带主库/WAL设备号、inode、大小及mtime_ns。版本变动才重读，同一键覆盖旧版本，避免每次行情更新累积一个新键。不存在或无法取得文件版本的源在读缓存前就返回未知；不创建缺失目录或空库。
4. SQLite使用Path.as_uri编码真实文件名，再显式mode=ro，避免文件名中的问号/井号被解释成URI参数而读错或造空文件。主库/WAL元数据不是内容SHA或防篡改证据。
5. 继续沿用现有返回None与消费者US保守回退；不是未知时阻止所有交易的新策略。原小时聚合、默认30天回看及按当前时间计算的语义未改；不把本批升级为历史as-of因果回放修复。

## 验证与自审

同一正式测试文件先在旧源码运行：23项中10失败/13通过；修复后23通过（17项新增场景），直接驱动真实模块与classify_session，而不是只复刻路径算法。覆盖缺失A/有效B、导入旧环境、切换默认源、相对文件/CWD、显式文件覆盖、角色优先、空/坏库/目录、无env旧布局、软链、URI特殊字符、回看缓存及普通写入/WAL写入后更新。

关联session/presets/risk/source_boundary/entry_readonly五套81通过，0skip。冻结配置AST与signal_builder整文件SHA逐项对照，无策略消费者改动。生产文件外仅正式测试和归档/看板/决策修改。

初轮red因Windows挂载目录上的pytest临时捕获FileNotFoundError而0 tests；原退出1/日志保留，不能当作缺陷复现。仅把运行时临时目录迁到本worktree的Linux scratch后，源码/正式测试未变，red-v2才实际执行出10失败。所有测试清凭据、隐藏本地.env、禁网、私有数据库；没有触碰业务主库。

本轮codex自审：检查读取优先、缓存来源/版本、只读URI、缺失/异常恢复及真实消费者；没有启用子Agent，不声称独立审阅。完整命令、脚本、源/日志指纹与直接退出码见[证据JSON](SESSION_SOURCE_FIX_EVIDENCE_CODEX_20261022.json)。

## 验收边界

固定业务ded414c全量code_check.py --full **13/13 PASS**，数字退出0、单调164.18秒；467 passed/6 skipped、parity2 passed/20 deselected、Rust/ops对账通过。前后工作树diff为空；三个本地源库主文件SHA未变，不扩大为所有sidecar未动。没有单独再跑全套pytest。

既有6项skip、缓存Rust后端和独立构建等证据缺口不升格；原始数据为已有本地fresh_data，mode=ro backup到私有目录后验证，hyperliquid→alpha别名仅指向私有副本。本批没有重编Rust/Go，也不把门禁中的缓存后端当本次干净release产物。独立干净构建/完整费用与资金费、EF02外部部分减仓、EF03资金流、client离线fixture及历史/自然事件观察不因本批升级。T-OPS-32已修路径不重做，目录/软链保留按原决定，不为打勾搬库。

代码合main与生产操作仍须用户批准；本轮不执行这两项。


归档时间：2026-10-22 04:41:24 UTC。本候选承接上一轮已部署EF-01收据，但本轮未连生产；生产运行状态只引用当时记录，不冒称今日实时核查。
