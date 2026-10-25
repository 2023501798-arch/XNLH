# XNLH Python 面板现代化方案（codex；2026-10-25）

## 目标、授权与当前交付

user希望面板做前后端产品化、大规模现代化开发，并明确关注Flask开发服务器不适合生产。本轮准备可审阅的产品方案、离线交互原型、模块/调用闭包、验收与发布计划，不把该意图当作尚未给出的模块拆分、main合入或生产操作批准。

基点origin/main=`99e7e0b8a66bed3c3966c358322eb980b22ad74b`。上一工程收尾候选c916bda独立未合；本方案不混入或自行合它。本地Py/Go考察已证明当前继续Python的成本更低，同时Python本身需要修只读/UTC/失效处理与运行入口。本方案不是只加几张卡，而是以现有系统为数据底座的完整只读产品重构。

本轮没有修改业务、安装依赖、启动长期服务或连接生产。交互原型本地位置：`D:/XNLH/scratch/dashboard-modernization-20261025/preview.html`，可离线打开；所有金额/轨迹/状态均为合成示意。原型只有UI状态与布局，不是已实现的数据接口或生产功能。

视觉/设备偏好已通过异步问题询问，尚无答复时的草案假设：专业深色控制台、电脑和手机均可完整使用；用户回复后可调整。不得把未答当作用户批准。默认方向仅用于原型与实施范围建议。

[桌面原型](DASHBOARD_MODERNIZATION_20261025/preview-desktop.png)｜[实际390px iframe布局](DASHBOARD_MODERNIZATION_20261025/preview-mobile390.png)｜[不可用状态](DASHBOARD_MODERNIZATION_20261025/preview-unavailable.png)｜[成本页面](DASHBOARD_MODERNIZATION_20261025/preview-costs.png)｜[布局与交互收据](DASHBOARD_MODERNIZATION_20261025/preview-validation.json)。390px是页面有效CSS宽度，非真机触控验收。

## 产品范围和五个工作区域

| 区域 | 用户能回答的问题 | 完整功能要求 |
|---|---|---|
| 运行概览 | 系统是否在运转？为什么没有开仓？哪些数据可信？ | 权益/持仓原时点、Gate与实际asof、原熔断状态、行情/采集进度、明确阻断与未知；不承诺门禁解除就下单 |
| 持仓与保护 | 真实持仓/残仓多少？止损价是什么？订单是否已确认？ | 完整持仓批次、实际开仓时刻、SL与TP独立显示、保护确认/待核/换防/撤单未决、外部减仓待核，分别展示价格与保护证据 |
| 交易与成本 | 当时怎么记账/判断连亏？后续成本如何修订？ | 旧交易列表/筛选/分页与生命周期详情；原风险依据、费用组成/修订/撤回、可比或不可比原因，保持旧风险决定 |
| 账户证据 | 三路流水采集到哪里？查询完整还是财务完整？本金观察意味着什么？ | scope/端点/窗口/采集时点/遍历/冲突/预算与降级，资金费未知、本金候选类别/方向/资产/缺口，原始证据按需有界展开 |
| 系统与版本 | 看的是哪个运行件？数据源在哪里？巡检有没有失效？ | 运行身份与核验时刻、预设参数来源、服务活性/独立巡检、数据角色与最后同步、有限日志/验收链接，不导出凭据或任意路径 |

五区共用一个清晰导航。电脑侧栏、手机可触控导航；详情抽屉/独立详情URL可复制定位。筛选有明确默认窗口，重进页面保留筛选但不复用过期正常状态。现有壁纸若保留，作为受控背景，不覆盖正文对比；默认原型为深色实色表面。

不加入下单/撤单/Gate开关/解熔断/改参数，不恢复已撤实验页面，不接第二模型。Funding最终归属、NAV和全成本风险政策未启用，界面显示事实与缺口，不借UI重构改风险或会计。

## 总体架构

```mermaid
flowchart LR
    Browser[浏览器 · 页面与状态组件] --> Edge[可信HTTPS入口或SSH隧道]
    Edge --> WSGI[Gunicorn · 受控进程/线程]
    WSGI --> Factory[Flask create_app · 设置/认证/启动校验]
    Factory --> Routes[Blueprint路由 · v1契约及旧接口兼容]
    Routes --> Services[展示与证据服务 · 不作资金政策决策]
    Services --> Repos[只读Repositories · 有界参数/一致快照]
    Repos --> DB[(既有SQLite账本/行情/证据侧账)]
    Factory --> Runtime[受控行情Runtime · 单worker唯一实例]
    Runtime --> PublicFeed[现有只读公开行情通道]
    Runtime --> Services
```

技术基线：Flask应用工厂与Blueprint、Gunicorn生产WSGI、Jinja页面壳、模块化JavaScript与CSS设计系统，继续现有SQLite。前端API边界做运行期校验，所有货币精度/展示舍入不回写账本。无需独立前端服务、消息队列或第二数据库。

[Flask官方部署](https://flask.palletsprojects.com/en/stable/deploying/)要求生产使用专用WSGI；[应用工厂模式](https://flask.palletsprojects.com/en/stable/patterns/appfactories/)便于配置隔离和实例化测试；[Gunicorn官方接入](https://flask.palletsprojects.com/en/stable/deploying/gunicorn/)支持工厂加载。选择这些模式不等于仓内已完成相应改造。

## 后端职责与读写边界

1. **Settings与启动校验**：显式面板配置，不读取主.env/密钥文件；保留现有凭据名与值形态拒绝。检查进入create_app/生产入口，不只留在__main__；不因改用WSGI而失效。只验证面板所需路径/角色，缺库显示不可用，不建库/迁表/建目录。
2. **Repositories**：连接mode=ro，参数绑定，严格有限数/类型/时间校验；每次请求有资源预算，表与scope白名单、可控分页/窗口；需要原子读取的head/revision/审计在同一snapshot。错误不吞成空数组或0，查询时不调用trading.db.get_connection。
3. **Services**：把存储记录转换为UI契约；现役UTC不减8小时，旧CST仅按明确历史来源兼容。原权益、旧pnl、已记录费用、实际最终收益不同口径分别标注；不从余额差推本金，不重复扣除费用。
4. **Routes**：只提供明确GET读取，不接受SQL/文件路径/生产控制参数。v1路由统一响应，旧/api/*保留一轮兼容期并有真实入口回归，不悄悄更改数值含义。
5. **Runtime**：行情采集/缓存有锁、唯一启动、可停止、可注入；首次HTTP请求不再竞态启动多个后台线程。包导入不启动线程，create_app不建立外网连接，Gunicorn worker就绪后显式启动，退出时幂等停止。不增加原HTTP预算/频率，不启动Python交易。
6. **可观测性**：结构化错误/访问日志，有限request_id、不打印认证头和凭据；区分进程活性、数据就绪和金融证据完整性。健康检查不启动采集、不写数据库；Gate关闭是正常业务阻断，不据此判进程挂了或触发重启。

成本/本金验证的特殊边界：当前Rust读函数有private/pub(crate)限制，HTTP不能直接调用。第一层仅读现有记录并验证存储一致性，标明as-recorded而非独立核实；未持久化的后台风险差异不能从日志金额拼装。若确需Rust稳定只读投影，先单独提交范围并获批，再接入；本方案不预授权Rust核心改动或复制其归因政策到Python。

## v1前后端契约

每个组件独立返回`schema_version / status / source / scope / asof / observed_at / stale_after_s / data / issues`。状态至少区分available、empty、stale、unavailable、unsupported、unverifiable；合法空观察不等于财务零值。源时间、采集时间、页面读取时间分开，全部UTC。缺数据使用显式无值与原因，不用0或空仓代替。

- 聚合HTTP200不抹去子组件失败；持仓无效不能清成FLAT，其他组件正常也不能刷新它的时效。
- 旧值可作为“最后可信值”展示，但时间/过期标签随值绑定；断网后既不装作当前正常，也不触发假平仓Toast。
- 货币/费用以带币种的规范十进制文本传递，禁止NaN/Infinity进入JSON；展示可舍入，核查不按页面舍入金额做结算。
- 错误响应保持稳定代码与可读原因，金融API加no-store；静态资源按内容版本缓存，旧页面与新接口版本不匹配时明确提示重新加载。
- 无可信运行源时显示未知；Python预设只能标预设，页面派生标签不是生产PARAM_HASH；运行SHA必须有来源和核验时点。
- 详情分页/时间窗限额在后端约束；渲染使用textContent或转义模板，不把任意symbol/错误原文拼进innerHTML。

## 生产运行与安全标准

初始建议配置是单worker、gthread/4线程、preload关闭；这是为现有进程内行情缓存/唯一采集设计的起点，性能和资源仍须实测，不能照CPU公式盲目多开worker。未来多worker前必须解决共享采集/缓存归属，本轮不增新平台。[Gunicorn线程设计](https://docs.gunicorn.org/en/stable/design.html?highlight=workers)强调负载与资源决定配置，不能把默认参数当容量证明。

生产入口拟用`dashboard.wsgi:application`，Gunicorn绑定loopback，systemd监管，保留访问/错误日志、优雅停止与明确就绪检查。上线不再直接app.run。配置超时需要覆盖请求、SQLite忙等待及行情网络请求；仅有HTTP超时不代表SQL已被取消。

对外链路必须明确：已有可信HTTPS反代可复用；没有时可先经SSH隧道访问loopback，若需要手机公网访问，则必须先确定域名/证书/反代入口再部署，不把明文Basic Auth当现代化安全完成。域名、证书和现有网关未核，不能在方案中编造。本轮不安装nginx/改防火墙或更改冻结的服务器账号权限。

建议为面板准备独立、可回退的版本化venv，固定Gunicorn及实际依赖，避免升级共享venv影响采集/选股；具体版本在实施时核官方版本/安全信息并锁定。原pandas/numpy/既有因子兼容依赖不顺手删，精简另按真实闭包评估。

CSP、frame-ancestors、内容类型保护、敏感响应缓存策略、明确跨域策略纳入测试；第三方字体/脚本资源优先本地或系统字体。现有只读认证延续，专用环境中不得含交易凭据；应用只读不等于操作系统账号已无写权限，原T-SEC/T-OPS-14冻结不被本方案冒称完成。

## 页面与可用性验收标准

- 360/390/768/1280/1920 CSS px布局；页面无整体横向溢出，大表可在明确容器内横向滚动，关键状态不靠hover。真实手机浏览器至少一轮检查，不以原型iframe代替所有真机验收。
- 常规正文和关键数值有稳定字号/对比，不把关键信息塞进10px小字；颜色外同时有文字/图标。键盘、焦点、抽屉关闭与焦点返回、减少动态效果需验证。
- 采用WCAG2.2相关AA指标：普通文字4.5:1、大字3:1，目标尺寸及间距按24CSSpx相关要求检查；不是预先宣称整站已取得WCAG符合性。[W3C标准](https://www.w3.org/TR/WCAG22/)。
- 正常/初次加载/合法空/部分失败/过期/断开/重新连接/接口不支持都要有可读视图。无数据图表不画虚构收益曲线，历史曲线与当前不可用状态不混淆。
- 首屏回答“系统是否运转、为何不入场、哪些状态未核实”，详情再展示批次/归属/修订；页面信息面向操作判断，源码表名和内部算法只在证据详情出现。

## 模块拆分与文件计划（待确认）

保留quant/dashboard目录及旧服务入口可回溯，不搬库/拔链，不改quant/trading核心或Rust。以下是计划路径，当前尚未创建业务模块；每批若需范围外文件再报备。

| 文件组 | 计划文件 | 职责/迁移内容 |
|---|---|---|
| 入口与工厂 | dashboard/__init__.py、app.py、wsgi.py | 无循环依赖的工厂、旧入口兼容、新生产入口；旧路由/运行入口迁移可追溯 |
| 配置/认证/契约 | dashboard/settings.py、security.py、contracts.py | 显式环境、startup guard、Basic Auth及安全头、状态/时间/数值响应契约 |
| 只读读取 | dashboard/repositories/__init__.py、ledger.py、market.py、evidence.py | 数据连接/角色与预算；账户/市场/证据读取，拒绝写连接和DDL |
| 服务与生命周期 | dashboard/services/__init__.py、presentation.py、runtime.py | 展示投影、行情缓存/worker生命周期与单实例；不计算新策略风险政策 |
| HTTP路由 | dashboard/routes/__init__.py、pages.py、api.py、legacy.py | 页面、v1 API、原26路径有价值部分兼容；旧health写路径关闭或只读重做，旧研究/流接口先登记消费者再去留 |
| 前端 | templates/terminal_v6.html、static/css/panel.css、static/js/panel.js及modules/{api,store,format,components,overview,holdings,costs,evidence,system}.js | 单页壳/设计token/独立状态与页面组件；旧文件名保留，避免旧服务和发布清单失联 |
| 运行配置 | dashboard/gunicorn.conf.py、quant/services/xnlh-dashboard.service、quant/requirements.txt | 固定WSGI/worker/日志/环境与依赖；这里只准备仓内候选，不写服务器 |
| 发布与同源检查 | quant/scripts/deploy.py、quant/scripts/code_check.py、Go对应assets目录 | 发布所有新包文件/模块；维持原三资源检查并追加新模块闭包校验，不删校验迁就重构 |
| 正式测试 | 既有dashboard_readonly/env_isolation/go_config/system_audit/engine_fixes/risk_review相关测试及新增dashboard_factory/contracts/runtime/api/browser正式用例 | 改为真实工厂/路由与状态注入，不删失败断言；源码抽函数测试改指真实新模块，不测试自写平行逻辑 |

Go仅同步共享静态闭包和必要兼容测试，不移植Go后端业务。新页面读取v1能力接口；旧Go后端无此能力时应明确“不支持当前数据接口”，不能退到硬编码旧池。保留旧HTTP路由并不等于新UI需要长期兼容不真实的Go响应。

## import与运行调用闭包

当前基线[直接import与消费者记录](DASHBOARD_MODERNIZATION_20261025/closure-before.json)包括app.py→strategy_config/signal_builder/factor注册/health/state、HTTP专用dotenv、延迟行情线程；测试中有直接import、runpy及源码抽函数；deploy.py列举旧app/模板/JS/CSS；Go embed和code_check也引用这些资源。

拟定闭包：

```text
systemd → Gunicorn → dashboard.wsgi → dashboard.create_app
  → settings/security/contracts
  → routes(pages/api/legacy)
  → services(presentation/runtime)
  → repositories(ledger/market/evidence) → readonly sqlite3
  → 既有只读行情provider / 必要的预设兼容provider

浏览器 → panel.js → modules(api/store/format/components/各页面)
  → /api/v1/* 或明确旧兼容入口 → 同一读取服务

测试 → create_app(私有配置/虚拟时钟/受控provider) → 真路由/真SQLite
部署 → 所有Python包文件 + 所有前端模块 + WSGI配置 + 固定依赖manifest
Go → embed共享资源；v1未支持时显示unsupported
```

导入包只声明对象；显式create_app做配置校验/装配而不联网；Gunicorn worker钩子启动runtime，worker_exit停止runtime；关闭preload，避免fork前创建网络/SQLite连接。app.py兼容facade仅保留必要入口，旧内部helper测试迁到新服务真实路径，避免临时全局变量补丁架空新仓库。

实施前后都用AST/rg重算静态/动态import与路径字符串、所有路由、测试runpy/源码解析引用、Go嵌入资源和发布manifest；检查不存在循环import、未部署新模块、旧入口残留写连接或未启动的runtime。不能仅看import成功就标调用闭包完成。

## 已确认缺陷集中纳入，而不是继续零散修补

范围承接本地完整考察：

- UTC减8小时和持仓时长错误；旧health GET可建库/建表。
- 聚合请求200但持仓组件无效时被清为FLAT并标新鲜；全失败初始0/旧池；旧值继续正常。
- 交易统计缺库/坏库成功全零；非有限持仓数造成Infinity或空JSON。
- SL依赖TP才显示；CROSS固定；预设被读作运行配置。
- 独立保护/采集/费用/风险依据/本金候选未接UI；未验证事项照实显示，不能补0凑齐。

相关事实与原始收据在本地`/mnt/d/XNLH/scratch/panel-investigation-20261025/`及`panel-stack-review-20261025/`；实施开始应把确定的复现输入固化到正式测试，不仅引用scratch已清的私有DB。

## 实施里程碑与验收

### M1 读写边界、契约和生产入口基础

先把本轮真实反例变为失败测试，再搭工厂/只读读取/认证与启动guard、UTC/有限数/失效契约、唯一行情runtime和WSGI本地启动。保留旧HTTP兼容与真实数据读取，剥离health写路径；不切生产服务。

验收：模块导入与GET不建库/改schema；缺库/坏数据/旧schema/锁等待/未来/超大输入明确失败；私有SQLite含WAL前后数据与schema不变；假凭据按名和形态均拒绝启动；并发请求只启动一个行情实例；退出/重启可清理；当前真实Rust DDL适配，原已确认场景仍通过。

### M2 全新页面与端到端状态

按照设计系统完成五区、列表筛选/详情、响应式、状态store/API校验，统一旧值/未知/空值、SL显示、模式来源、逐组件asof。功能页接M1真实接口，不能靠固定JSON把页面装满。

验收：真实HTTP→真实SQLite→浏览器；断网、部分失败、组件无效、恢复和跨UTC日反例；数据失效不假平仓Toast或保持当前绿灯；桌面/真390px/手机实测、键盘与对比度；Go静态闭包同源，unsupported路径不造事实。

### M3 已交付证据适配

三路采集状态、成本版本与缺口、风险依据和本金观察有界读取；先展示已记录事实。尚无稳定运行投影的结果保持未核实，必要Rust范围另立明确审批，不让UI改造悄悄变为风险系统重写。

验收：head/revision错配、scope混淆、撤回、迟到/重复观察、缺历史timestamp、无风险审计、超大JSON、金额不可核实都可读且不改账；历史决定不被修订覆盖、空窗口不当全历史0。

### M4 集成候选与一次受控发布准备

在一个集成候选完成正式测试、依赖锁定/打包/manifest、WSGI运行验证和最终13/13；按阶段保留可审提交，但不每改一个组件就申请一次main或部署。打包包括全部新Python包/前端模块/配置和固定依赖，核对旧入口/共享资源完整，先本地验收再报批。

生产准备需最新服务/文件身份、另获授权的backup基线、固定文件列表/哈希、只重启dashboard、旧版本/venv/unit/资源完整回退。Rust real/ops/collector、策略/风险/Gate不动。HTTPS/隧道入口明确且可验证后才称满足对外运行标准；错误仅留证，不自行回滚。

## 有限完成标准

完成的是这一版产品化面板：正式WSGI入口、认证/启动guard与只读查询、五区已实现数据展示、逐字段口径和未知、响应式与真实端到端测试、可核对版本/日志/发布与回退材料。已有缺陷集中修复，界面与后端一起交付。

不以首笔市场事件、资金费最终性、NAV启用、第二模型或服务器权限冻结项完成为本轮终点。原型可交互并不等于M1–M4已实现；没有生产发布前不能说用户线上已升级。

## 本次准备的验证与待确认

离线原型已验证5个导航切换、详情抽屉开关与不可用状态清值，桌面1578CSSpx/手机容器390CSSpx均无页面横溢出、未捕获JS错误。原型全部合成数据，没有外部请求；该结果只证明设计演示，不证明后端API或WCAG全站符合性。

首次原型QA包装脚本因嵌套引号语法失败，未运行页面；修正一次性脚本后完成上述检查，不将该脚本问题列业务缺陷。临时QA脚本用后删除；保留HTML设计稿、截图和收据。

本文、看板与决策仅作方案提交，按文档检查，不运行代码全量门禁。AGENTS.md §3 Ask First 6要求模块拆分/import路径重写先确认，本计划与闭包供user回复“按方案实施”；该回复仅确认本地重构范围，不包括main合入、生产读库、依赖在服务器安装、部署/重启/回滚或未列Rust改动。若视觉另有回复，先更新原型与计划再实施。
