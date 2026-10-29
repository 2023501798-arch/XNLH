# U3：有效参数与只读配置接口调查、实施计划

codex，2026-10-29。状态：scope_ready_pending_confirmation。用户“开始吧”后推进本项调查；本次没有实施U3业务改动，没有合入U1/U2，不连接生产、不启用子代理。

## 1. 调查结论

现役有三种有效参数口径，不能直接用一份研究默认覆盖生产，也不能把缺少运行证据的Go响应改成“运行已核实”。建议一批完成“单源参数声明、原生派生、两端只读响应语义、既有前端消费”，保留原模型/数值/时钟，不新增平台。

本次记录了19份源码/测试/清单的SHA，见[源身份](profile-interface-u3-survey-20261029/source.json)及[入口行号](profile-interface-u3-survey-20261029/entrypoints.txt)。以下是95de2b3候选上的离线事实，不是最新云端进程证明。

| 角色 | 实际入口 | 当前来源/差别 |
|---|---|---|
| Rust生产声明 | real/config.rs:19–69；main.rs装配factor；engine/breaker消费const | 20个数值/布尔常量；15字段C-09算法与独立EXPECTED_PARAM_HASH；AppConfig环境项另外加载 |
| Python研究默认 | backtest/presets.py | BREAKOUT_V20 16个engine入参、4个signal入参；PARAM_HASH标识研究口径 |
| HL选股有效参数 | universe/config.py:221 → rolling_engine._run_backtest:100 | 真实构造SLTPEngine时覆盖3项成本假设；不能只检查presets就认为读到最终kwargs |
| Python只读配置 | dashboard/app.py:1586 | 返回repository_preset、runtime_verified=false；不是生产进程回写配置 |
| Go只读配置 | serve/api.go:378 | 返回unknown/no_trusted_runtime_config_source、参数为空；账户地址独立保留 |
| 共用前端 | panel.js:378/447，两份同源 | 接受完整旧响应；parseTrustedConfig返回值没有保留configuration_source/runtime_verified，因此后续渲染缺少来源语义 |
| 现有审计 | param_audit.py:47–159 | 从config.rs文本解析20常量、校验独立签名；若常量转为include派生，审计入口必须同步定位，不能降低20项守卫 |

## 2. 真实入口离线结果

[执行源码](profile-interface-u3-survey-20261029/probe.py.txt)、子进程/Go辅助源码、直接返回码、gzip原始输出及[结果](profile-interface-u3-survey-20261029/probe-results.json)均归档。

- 使用真实rolling_engine._run_backtest，传入12行仅含signal的合成DataFrame，在SLTPEngine构造处截获kwargs并立即停止，不运行回测或真实行情。对照研究默认，唯一三项差别：taker 0.0005→0.000086，maker 0.0002→0.000029，slippage 0.0003→0.0002。它们是仓库当前假设，不是本轮验证的交易所最新费率。
- 研究PARAM_HASH为mb1h_h3_w38_b55_sl3_ts15_tp8_2x_rb1_sw0_84510e020169；Python实际REAL_PARAM_HASH与Rust源码EXPECTED_PARAM_HASH同为bd92ed9d062647a5378230f8a985a10e8258b5046cae61c376a9bca2f5211b85。Rust侧本轮只做静态读取，没有运行Rust程序。
- 实际认证Flask /api/engine_config分别消费私有SQLite和缺失私有库：均保留repository_preset/runtime_verified=false；缺库时breaker.valid=false，未创建缺失库；私有库SHA不变。所有SQLite连接限定私有目录、网络被禁、dotenv禁用，不读宿主真实库。
- Go实际BuildHandler+httptest返回HTTP200/unknown；无TCP监听，无DB打开/生成。未调用配置加载器或连接交易所。
- [真实共享JS探针](profile-interface-u3-survey-20261029/javascript-results.json)用上述实际响应验证：两种Python响应均被解析，Go保持不可用；解析后的配置对象丢弃来源字段。现有PARAM_HASH文案明确是展示标签，本轮不据此宣称发现线上错账或新增紧急故障。

## 3. 维护方式：唯一作者输入，三个明确profile

新增contracts/strategy-profiles.rules.json，固定声明共享模型参数、生产/研究/选股三种profile及只读响应版本语义。新增同目录cases保存跨端正反例，manifest只负责导航。继承/覆盖限定为已知profile和已知字段，不允许任意代码、插件路径或循环继承。

- shared：dual_mode_1h契约ID、momentum_breakout显示名、v2.0模型版本、fixed_utc时钟策略及现行共享信号/退出/杠杆值。
- live_hl：当前生产分配、费率、止损执行缓冲和熔断参数；不接收研究覆盖。
- research_default：完整保留现行16项engine及4项signal入参，保持现有研究哈希。
- selection_hl：研究默认加上述3项覆盖，不再在rolling_engine手抄费用/滑点。
- 原生派生：stdlib生成器显式--write/只读--check；输出纯Python数据模块、Rust常量文件、Go声明文件，并带规则摘要。作者仅改规则JSON，禁止手改派生表。
- Rust公开const名、Python公开presets字典/函数/import路径、Go现有HTTP路由保留。Python取profile时返回独立副本，防止一处修改污染其他用途。

生产EXPECTED_PARAM_HASH、Python EXPECTED_REAL_PARAM_HASH继续独立、人工审阅维护；生成器不得自动更新这两个期望值。15字段算法/格式不变。研究PARAM_HASH和前端展示标签保持各自含义，不替换成生产签名。WICK/BODY等不在现行15字段哈希内，不宣称C-09因此覆盖所有字段；原冻结参数断言继续独立保留，不改成读同一JSON自证。

## 4. 只读响应语义与兼容

共同响应版本把definition（仓库声明）与runtime（进程核实）分开。两端都可提供同源definition，包含profile_id、model_id/model_version、clock_policy、规则摘要、生产声明签名及参数；没有运行采集来源时runtime仍unverified，asof/process_build_id为空，runtime_verified=false。

- 新Go参数来自被编译的仓库声明，不伪造为当前Rust进程配置；Python同理。定义available不等于运行已核实。
- 原version/factor/factor_params/risk_params/leverage等字段作为兼容投影，由同一definition产生，不保留另一份手抄常量。
- 共享JS保留来源和核实状态，只在现有参数位置区分“仓库配置”和“运行配置”；不增卡片、Tab、黑色运行区、布局或壁纸改动。
- 新版schema存在却损坏/未知/缺字段时直接不可用，禁止退回旧完整字段洗白；真正旧响应继续兼容，并标记legacy_unverified。
- 请求失败立即失效缓存；缺失/NaN/Inf/布尔伪装/未知profile、跨profile参数混用均拒绝。账户地址、持仓/权益读取与配置可用性保持独立。
- 保持readonly：不读主.env，不把账户/凭据/订单能力放进声明，不让API调用写DB或以请求时间冒充进程配置时间。

本批不新建进程配置采集器，也不声称实现远程运行身份核实；那需要有实际生产证据来源后再接入。ALLOW_SHORT、DRY_RUN、poll_interval及路径等AppConfig环境项不迁进静态profile。

## 5. 拟实施文件和导入/发布闭包

业务/数据限定以下18件；实际超出时先报具体原因，不顺手重构其他目录。

| 类型 | 文件 |
|---|---|
| 唯一规则/对照/导航 | contracts/strategy-profiles.rules.json（新）、strategy-profiles.cases.json（新）、manifest.json |
| 生成器 | quant/scripts/generate_strategy_profiles.py（新） |
| Python派生/既有消费者 | quant/backtest/strategy_profiles_generated.py（新）、presets.py；quant/universe/rolling_engine.py；quant/trading/strategy_config.py |
| Rust派生/现有配置 | quant-rs/bins/xnlh-real/src/strategy_profiles_generated.rs（新）、config.rs |
| Go派生/现有API | quant-go/pkg/serve/strategy_profiles_generated.go（新）、api.go |
| PythonAPI/共用消费 | quant/dashboard/app.py；quant/dashboard/static/js/panel.js；quant-go/pkg/serve/assets/static/js/panel.js |
| 审计/发布闭包 | quant/scripts/param_audit.py、deploy.py；quant-go/pkg/ops/deploy.go |

导入新增节点只有Python presets→纯生成数据模块；universe.config、rolling_engine、strategy_config、dashboard继续复用原入口。Rust为config.rs include同目录常量；ORPHAN_CONFIRM_ROUNDS等非本批策略/成本参数仍留原处。Go派生文件在原serve包编译。无模块搬迁/公开import重写，不改config包初始化；首次导入不得读取环境、建目录、连接数据库或网络。

param_audit只读取已知派生文件和config.rs，保留20常量数量/类型/独立基线及期望签名检查，禁止任意include递归或静默忽略缺文件。两套deploy清单补充contracts文件及Python生成模块；Rust/Go需要新编译，Python消费者需要匹配载荷并重启才生效。通用发布器现有服务清单不能当作本批具体停启授权。

定向测试落点：新增quant/tests/test_strategy_profiles_contract.py；现有test_backtest_presets.py、test_go_config_evidence_regressions.py、test_dashboard_completion.py、test_calendar_contract_layout.py；Go serve/engine_config_test.go、ops/deploy_test.go及Rust config.rs内测试。保留原冻结基线/坏配置/权限测试，必要兼容预期变更必须明确区分“仓库定义可用”和“运行仍未核实”。

## 6. 实施顺序和停止条件

1. 冻结本次原生值/字典/哈希/真实kwargs及API行为，先写反向用例：派生漂移、错误profile/类型、非法数值、新schema损坏携带完整旧字段、源/运行真假混用、互相污染、私有首次导入和发布漏件。
2. 建规则与生成器，接既有Python/Rust入口，确认数值、实际kwargs、字典类型、两类既有哈希不变；生成器不得自动修改批准基线。
3. 接两端definition/runtime协议与共用JS，跑真实Flask、Go HTTP入口及实际JS回归；私有DB前后SHA不变，不改变账户订阅/持仓/权益。
4. 定向Python/Go/Rust、Clippy/格式、参数审计及发布打包通过后，再对最终批次跑一次标准完整门禁；U1/U2旧门禁不能覆盖U3。

任何原参数/签名/模型时窗变化，或需要engine.rs/breaker.rs改行为、写库迁移、外部账户查询、目录搬迁，停止并另报。无生产读库、部署、重启/回滚或合入授权。当前只是可审批实施范围，U3尚未落业务代码，U1/U2仍待用户明确合入确认。

## 实施续行

user随后明确“开始执行”，已按上述18件业务/数据范围本地实施，见[实施与验证](STRATEGY_PROFILES_U3_IMPLEMENTATION_CODEX_20261029.md)。原调查结论保留其当时范围；未合入/部署。
