# U3：三种有效profile与只读配置来源统一

codex，2026-10-29。状态：full_gate_passed_pending_user_merge。用户在[18件实施计划](STRATEGY_PROFILES_U3_PLAN_CODEX_20261029.md)后明确“开始执行”。沿用codex/T-REF-20261028-calendar-contracts候选；业务前基线866740b，未合main，不连接生产、不启用子代理。

## 做了什么

1. [strategy-profiles.rules.json](../../contracts/strategy-profiles.rules.json)作为唯一作者输入：共享模型/信号/退出值、生产live_hl、研究research_default、选股selection_hl。选股相对研究只覆盖既有三项成本假设，环境/账户项不加入静态profile。
2. stdlib生成器显式--write/只读--check，派生Python纯数据模块、Rust19项策略常量与Go只读声明；公开导入/const/路由保留。ORPHAN_CONFIRM_ROUNDS仍留config.rs，独立C-09期望值不在生成器输出范围。
3. 原presets、rolling_engine真实构造入参、strategy_config既有值改取相应profile，默认研究哈希、生产哈希、模型时窗不改。首次导入不读规则JSON、数据库或环境，不增加服务。
4. Python/Go /api/engine_config同源返回definition与runtime。声明available，来源repository_profile；运行核实仍unverified，runtime_verified=false，观测时间/进程构建为空。旧平铺字段由同一声明投影，账户地址独立，不再让参数声明依赖数据库可用性。
5. 共享JS保留来源及签名/规则摘要。新版schema坏/缺/未知时拒绝，不退回旧字段；真正旧响应标记legacy_unverified。既有参数行区分“仓库配置/旧接口配置”，没有新增卡片/Tab/黑色运行区，也未改HTML/CSS/壁纸。
6. param_audit显式读取固定派生文件和config.rs，保留20常量计数及原数值/独立基线检查；两套发布清单补齐两份profile JSON和Python生成模块。

业务/数据正好为计划18件，另5件定向测试触点，见[范围/等价核对](strategy-profiles-u3-20261029/equivalence-and-scope.json)。未修改engine.rs、breaker.rs、gate.rs、信号/出场计算、库迁移、cron/unit或规则文件。

## 怎么验证

- 先写正式回归：旧实现15失败/1通过，旧真实共享JS两端失败，分别证明缺少声明/生成/发布依赖和来源消费；不是将它们登记为生产事故。[原入口失败](strategy-profiles-u3-20261029/before.json)、[旧JS失败](strategy-profiles-u3-20261029/before-js.json)及gzip原始日志保留。
- Python最终定向79通过，参数审计52项通过；Go全8包、serve/ops竞态和vet通过；Rust xnlh-real334通过、Clippy -D warnings、fmt通过。最终收据为[python-v2](strategy-profiles-u3-20261029/python-v2.json)、[go-v2](strategy-profiles-u3-20261029/go-v2.json)、[rust-v1](strategy-profiles-u3-20261029/rust-v1.json)；初版通过记录也保留。
- 两端实际生产者对照：认证Flask真实路由与Go BuildHandler/httptest，在同一合成公开账户地址下返回相同JSON值；私有有库与缺库也相同。真实_run_backtest只拦截构造kwargs、未运行真实行情回测。数据库连接受私有目录守卫、dotenv/网络禁止，私有SQLite SHA不变、缺库不创建，见[最终入口探针](strategy-profiles-u3-20261029/end-to-end-v2/probe-results.json)。
- 20组共享响应正反例由两端实际panel.js执行，覆盖缺/坏schema、错误profile、错误来源、假运行证明、伪时间/构建、投影矛盾、缺显示名/止损缓冲、错误整数与旧响应兼容。
- 生成器检查三种派生物漂移不覆写；非法数值/NaN/布尔伪装/重复键/未知覆盖拒绝。修改私有规则并重新生成后，独立C-09期望仍不变，运行断言拒绝；不是自动重算批准基线。
- 与866740b逐项核对：Rust20常量的类型/值相同；Python研究/信号字典、15字段函数默认值、两种哈希相同；Python哈希函数体及Rust哈希函数/期望值所在后缀保持。其他已跟踪业务文件指纹不变。
- Rust审阅按source-command-rust-review清单自查C-01至C-10；本轮未启用独立审阅Agent。未增加依赖、数值/时区/幂等/状态事务实现。

首次实际入口探针复用了调查包装器，其中business_code_changed=false是旧元数据标签，不能用于本批无业务改动证明；原材料保留，最终end-to-end-v2已校准为true并记录工作树修改/源码指纹。此标签不影响原实际响应/数据库SHA；最终引用v2。Rust侧20常量实际编译验证在rust-v1，本探针自己的Rust部分仅静态，不混称完整运行验证。

## 完整合入门禁

固定业务提交2e6156ea9bc89435ff4f31cdacc46c77e9b1a681，运行标准python quant/scripts/code_check.py --full，**13/13 PASS，769 passed / 5 skipped，子进程直接退出0**，外部单调耗时116.03秒。

[直捕收据](strategy-profiles-u3-20261029/full-gate-v1/receipt.json)、[原始gzip日志](strategy-profiles-u3-20261029/full-gate-v1/full.log.gz)、实际包装器和受测业务逐文件指纹已归档；原始日志SHA256为23bcb4aaa0e1be37babfb10617818d637eddf58af310474b634548d308560a3d。gzip回环、13项提取、原业务指纹核对通过，见[最终验证索引](strategy-profiles-u3-20261029/verification.json)。后续收据提交只改文档和状态，不改受测业务/测试。

门禁Go构建产物023a2338...只用于验证，现用工具已恢复ea914351...。Rust数值对账使用既有release后端，其路径/SHA写入收据；本批Rust实际源验证为334项xnlh-real测试、Clippy/格式及独立常量/哈希等价，不宣称已经重建或部署了新生产release。

## 维护与发布边界

维护只改rules，经生成器--write更新三端后审阅差分，--check拒绝手改派生结果。cases是共享测试输入，manifest是导航。独立批准的EXPECTED_PARAM_HASH/EXPECTED_REAL_PARAM_HASH仍人工维护；本批两者都是bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85，未改动。

生产发布需另备匹配的contracts/Python生成模块与读者、重新编译Rust/Go、具体服务停启和回退清单。当前没有采用任何二进制，没有上传/重启/读生产库/凭据。AppConfig的ALLOW_SHORT/DRY_RUN/轮询/路径、市场时钟B、资金费归属/NAV、新标的扩池、第二模型/多账户均未启用或修改。

本批config.rs改为同名派生常量来源，属于核心路径触点，合入仍须单独确认。U1/U2待合状态保留，用户“开始执行”只授权本地实施，不代表合入或部署。
