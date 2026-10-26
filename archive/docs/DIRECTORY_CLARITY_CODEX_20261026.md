# 目录职责整理（codex；2026-10-26）

## 授权与范围

user明确“Implement the proposed plan.”，此前已选“规划实际目录整理”“先保留现役路径”。基点origin/main@0b43c767244b46686fc8bf4611e6fd007a3e4541。
仅十六个冻结参考实现原样归位、旧trading.*兼容挂载、导航及发布依赖完整性；不移动现役业务模块/数据库，不改Rust/策略/风控/阈值，不连接生产、不部署或合main。
主工作树为agy分支，本批独立worktree/分支codex/T-OPS-20261026-directory-clarity，不改他人的候选。

## 调查与迁移

静态入口及延迟导入、动态check_breadth加载、systemd模板/cron、Python/Go部署清单已核。
现役面板/选股/采集/回测仍使用trading中的公共模块；冻结engine/alpha_engine/risk/health只供参数审计、集成验证或测试。
旧archive/legacy/trading中十二实现仍被验证链加载，不能按“没有直接import”删除。

四个冻结引擎模块与十二个归档兼容模块集中到quant/reference/trading；逐件SHA256与原始blob一致，类/默认参数/内部计算完全未改。
quant/trading/__init__.py只将唯一兼容路径改指参考目录，不再挂载交易历史归档；旧trading.*名称、枚举、单例与monkeypatch保留，不新增quant.reference.*公共API。
旧归档目录只保留迁移说明。更新已有五篇README导航，不新增活跃Markdown；Rust bins/crates/vendor、Go cmd/pkg/embed、手动CLI、数据实体/软链和两类日历保持原位。

## 真实发布包发现的既有缺口

迁移前新反向用例4项失败：新布局不存在、旧兼容路径未切换、旧清单包含四个冻结模块、仅使用真实发布清单复制的选股入口导入失败。
最后一项不是迁移造成：registry.py真实导入momentum_selector，原Python/Go发布清单均缺该文件；静态运行闭包确认只缺这一实现。
本批两端各补一条相同载荷项quant/universe/momentum_selector.py，不修改其算法或下单行为；不是测试从原仓库补依赖。
两个清单通过既有动态glob随迁移剔除四个冻结模块，参考目录没有进入发布包，现役入口和共享依赖保持。

## 验证（源固定前）

- 正式test_reference_layout.py驱动真实兼容导入、真实生产factory、仅清单载荷中的选股与采集模块；禁网、禁dotenv、只允许私有SQLite连接，验证模块来源不逃出独立目录。
- 原反例4失败；修后4通过；13个相关测试模块合计99通过，无跳过。
- 新增静态闭包检查包含函数内延迟导入和父包，修正首次把既有namespace包marker当作必需载荷的测试模型后，布局套件最终5通过。
- 静态模型仅允许既有未打包initializer含docstring或常量__version__；不得隐藏可执行初始化。真实发布包入口导入另作独立验证，不以静态模型替代。
- 参数审计52/52、Go部署清单/压缩包既有定向及race通过，均为隔离namespace；原始数字退出码、日志SHA保留。源固定前收据明确tracked_diff_empty=false，不冒称已提交源。
- 本地私有数据副本与固定历史基线分开，外网不可达，dotenv及本地SSH目录覆盖为空；原库未写、无生产访问。
- 完整发布门禁及只读独立审阅结果随后据实追加；当前不宣称已具备合入资格。

[迁移SHA与路径](directory-clarity-20261026/migration.json) · [迁移前反例](directory-clarity-20261026/red.log.gz) · [相关测试](directory-clarity-20261026/targeted.log.gz) · [静态闭包](directory-clarity-20261026/closure-final.log.gz) · [参数审计](directory-clarity-20261026/params.json) · [Go清单/race](directory-clarity-20261026/go.json)。

原始输出保持逐字节原样，以gzip归档，避免pytest错误报告中的原生行末空白被改写；压缩前后摘要与长度见directory-clarity-20261026/log-artifacts.json。

## 完整门禁首次失败及定位

固定28772b3首轮12/13、退出1，TESTS两失败/576通过/5跳过；加入只读堆栈观察器后同源复现12/13。
实际失败为test_market_calendar.test_engine_holiday_guard_wiring及test_breadth_engine_gate.test_engine_guard_wiring：两项通过os.path.join硬编码旧trading/engine.py位置，迁移后FileNotFoundError。
这两项是本次迁移造成的静态测试寻址失效，不归咎于既有并行不稳定。

改为importlib.util.find_spec("trading.engine").origin定位真实冻结源，不执行引擎实例，不改原守卫存在性、时序或模式断言；另外断言spec及origin有效。
两项测试的原assert语法树逐条保留；15项相关布局/日历/广度用例通过。修正后固定新提交再跑全量，前两次失败收据原样保留。

## 最终验收

固定实现与测试提交94ab8b0252890969e2a4d02b824c480feab39068，受测时tracked diff为空。
最终完整门禁13/13、直接子进程退出0，单调40.34秒；TESTS 578通过/5既有跳过，跳过不算本批验证。
日志原文SHA256为83b6f3b9c70fba702f6a55a16b49dffa05bdf863229a986b5a192ca35347f97f；原始两次12/13记录和错误堆栈均保留，不改门禁或断言迁就。

user明确允许本批一个只读审阅Agent；审阅结果通过、无阻塞，十六文件逐字节、旧接口/发布包边界、清单漏项、九条原守卫assert及全量收据已独立核实。
审阅指出两处README节号被误写为反引号，已恢复原§并复核；不涉及代码或权限变更。
后续仅补证据和文档：STATUS加目录导航及旧快照标识，不改历史资金/版本数字；README独立diff留存，规则段未动。

[最终直接收据](directory-clarity-20261026/full-final.json) · [最终原始日志gzip](directory-clarity-20261026/full-final.log.gz) · [只读审阅](directory-clarity-20261026/readonly-review.txt) · [根README独立diff](directory-clarity-20261026/README-navigation.diff)。

复现说明：归档verify.py是当次运行原文，先复制到仓库scratch/verify.py，并将同目录failure_observer.py复制到scratch/failure_observer.py，再按收据argv执行相应模式。
它依赖先准备scratch/isolated-data及私有软链；准备步骤复用已归档的dashboard-data-consistency-20261026/integration/run_full_integrated.py中argv定义之前的本地隔离设置（同样从scratch运行），既有准备段执行后额外创建空目录scratch/isolated-data/empty-ssh，dotenv/SSH空覆盖参数见收据。
这些是本地验收助手，不是生产发布脚本；运行前确保日志名不存在，失败输出不覆盖。

状态：verified_pending_merge。仅本地整理，未合入main、未部署、未连接生产或读取生产数据库。
原主工作树及agy候选保持原样；测试数据、构建链接与临时脚本在收据归档后清理，共享缓存不删除。
