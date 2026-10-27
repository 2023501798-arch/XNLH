# XNLH 系统边界与整理方案（2026-10-27）

本图固定于仓内基点 586320a9246d2a9eb084ef4fd8727b5e0a57f569。
阶段一（4f696bb）只读本地源码、模板与已有材料；阶段二随后只读核对云端元数据/服务/产物，见[实物清单](SYSTEM_PHYSICAL_INVENTORY_20261027.md)。全程不读数据库内容或凭据。
用户目标是职责、入口、数据、状态和变更影响清楚；不是新增平台、自动重构或证明全部代码无缺陷。
正式调用、六条数据链及有限整改计划见[调查报告](SYSTEM_SURVEY_20261027.md)。
当前工作入口为 [任务面板](../../quant/docs/TASK_BOARD.md)，带时间的运行事实为 [STATUS](../../quant/docs/STATUS.md)。

## 1. 系统身份与环境

| 环境 / 资产 | 用途 | 事实来源 | 不应混同 |
|---|---|---|---|
| 本地 Git 源码 | 开发、测试、构建、准备发布 | commit、工作树差分、锁文件 | 源码已合不等于产物已构建或服务器已发布 |
| 本地数据与实验 | 研究输入、离线快照、固定基线、实验台账 | 显式路径、输入指纹、实验记录 | 本地库不是云端当前账户 |
| 云端 /opt/xnlh | 经批准发布的程序、配置、运行数据 | 发布清单、运行/磁盘摘要、服务元数据、带时间日志 | 本地所有目录不应整体复制过去 |
| archive/ | 旧过程、验收、决策证据和退役材料 | 有日期/基点的原记录 | 历史报告不是当前运行状态 |
| scratch/ | 当次探针、临时副本和交付副本 | 单次任务生命周期 | 不能充当正式源码或永久文档入口 |
| 日常面板 | 解释运行和交易事实 | API 对应的数据、时间与来源 | 页面价格跳动不证明引擎数据链正常；它也不是开发任务管理器 |

云端根层、bin、backup、data及主要服务已做只读实物清单；四个受保护目录未读；两条cron已在正式调查辨明为每日备份。本图不宣称已清理服务器或穷尽所有备份/配置。
本轮未将本地和云端面板互联，也未选择新增本地开发平台。

## 2. 运行主线

~~~mermaid
flowchart LR
    X[Hyperliquid 行情与账户事实] --> R[Rust xnlh-real]
    R --> T[本地账本与风险状态]
    R --> A[alpha_os 行情]
    X --> U[Python run_daily]
    U --> H[选股历史与评分]
    H --> B[pool_bridge]
    B --> P[pool_symbols]
    P --> R
    A --> O[Rust ops 广度与巡检]
    O --> G[门禁状态与巡检日志]
    G --> R
    X --> C[Python L2及逐笔采集器]
    C --> F[小时 jsonl.gz 文件]
    T --> D[Python 只读面板]
    A --> D
    H --> D
    X --> W[浏览器独立行情流]
    W --> D
~~~

图中为逻辑流向，不代表全流程已经具有统一健康状态接口。
行情至少有三条用途不同的链：引擎 K 线/价格、选股历史、L2/逐笔采样。
market_collector 的存活或 TTL 日志，不能证明 alpha_os 的 K 线新鲜；
浏览器独立 WS 可用，也不能证明服务器引擎的 WS 可用。

## 3. 模块职责清单

| 编号 / 模块 | 正式入口或实现 | 输入 → 输出 | 依赖 / 副作用 | 当前身份 |
|---|---|---|---|---|
| M01 实盘执行与风控 | [real/main.rs](../../quant-rs/bins/xnlh-real/src/main.rs)、engine/breaker/gate/db | 行情、池、账户事实、配置 → 下单/撤单、持仓管理、账本和风险状态 | hl-client、signal-builder；会实际交易和写库 | 现役 Rust 生产；唯一交易主进程 |
| M02 交易所协议与类型 | [hl-client](../../quant-rs/crates/hl-client/src/)、[quant-core](../../quant-rs/crates/quant-core/src/) | wire 响应/请求 → 校验后的内部数据及交易指令 | 含只读请求和写交易请求，不能统称只读客户端 | 现役共享基础库，不单独部署成服务 |
| M03 信号与市场时段 | [Python signal_builder](../../quant/trading/signal_builder.py)、[Rust signal-builder](../../quant-rs/crates/signal-builder/src/)、market_calendar | 截止时点的 bar/时段 → 信号与条件 | 两语言各有实现，以参数/行为对账维持同契约 | 当前突破模型冻结；不是同一个二进制 |
| M04 选股与换池 | [run_daily](../../quant/universe/run_daily.py)、asset_score_v2/rotation、[pool_bridge](../../quant/trading/pool_bridge.py) | 历史行情、评价与到期状态 → 评分、生产池、桥接与报告 | feed_watch、symbols、共享 state/db/alert；写选股库和池/门禁键 | 现役 Python 定时链路；Rust rotate 未接管 |
| M05 行情存储与保鲜 | [market_store](../../quant/data/market_store.py)、[feed_watch](../../quant/hl/feed_watch.py)、Rust FeedSync/refresh | 外部 bar → 对应角色的 OHLCV 与同步信息 | 各入口有不同路径选择与写入范围，按调用方核实 | 现役；不与 L2 采样混为同一采集器 |
| M06 L2/逐笔采样 | [market_collector](../../quant/scripts/market_collector.py) | 外部深度/逐笔流 → 按标的/小时的 jsonl.gz | 请求预算、缓冲、停止排空、TTL；写 market_data 和 trades 目录 | 现役 Python 常驻采集，不是账本 trades 表 |
| M07 定时运维 | [xnlh-ops/main.rs](../../quant-rs/bins/xnlh-ops/src/main.rs)、heartbeat/breadth/preflight/reconcile | 配置、数据、账户/日志 → 检查、门禁、报告 | 命令副作用不同；--write/refresh、rotate 与纯查询需分开 | 现役 Rust 工具；定时执行，不是第四个常驻服务 |
| M08 运维控制台 | [Go CLI](../../quant-go/cmd/xnlh-ctl/main.go)、pkg/ops | 参数、配置、SSH/API → 状态/日志、发布或控制 | logs 是日志读取；check/status/doctor 可能读主库；deploy/trip/kill 等有写副作用 | 本地手动工具；不能因工具名是“检查”就推断无副作用 |
| M09 运行面板 | [app.py](../../quant/dashboard/app.py)、[Gunicorn](../../quant/dashboard/gunicorn.conf.py)、共享 HTML/JS | 只读数据库、服务探针、服务端/浏览器价格 → 展示 API/UI | .env.dashboard 认证、行情线程；数据库只读 | 云端现役 Python/Gunicorn；本地启动按本地配置解析数据，浏览器看到的是所访问服务器的数据 |
| M10 Go serve | [serve/server.go](../../quant-go/pkg/serve/server.go) | 本地配置/数据/行情 → Go HTTP API 与内嵌页面 | 部分资源与 Python 共享并由门禁核对 | 存在的可选手动入口；不是已部署云端面板或开发工作台 |
| M11 回测与实验 | [主 CLI](../../quant/scripts/run_modular_backtest.py)、[pipeline](../../quant/backtest/pipeline/)、sltp-engine | 明确的数据/时间/算子 → 交易、曲线、实验台账 | 实际运行会写实验输出；list/compare 保持只读 | 研究入口在役；SLTPEngine 另被现役选股调用，不向生产下单 |
| M12 Rust 计算扩展及其他 CLI | quant-pyo3、backtest-cli/rolling-cli/portfolio-cli/hl-sync | Python/CLI 数据与参数 → 计算结果或行情同步 | 已安装 quant_rs 扩展与源码 workspace 不自动同步；hl-sync 不是纯计算 | 本地计算/手动工具；不是额外实盘进程 |
| M13 共享 Python 与冻结参考 | [trading/__init__](../../quant/trading/__init__.py)、[参考目录](../../quant/reference/trading/) | 共享状态/信号或测试输入 → 对应输出 | trading.* 保留兼容搜索；生产清单排除十六个冻结实现 | 共享模块在役，冻结执行仅对照/测试；不能把整个 trading 判死或判实盘 |
| M14 研究与验证交付 | [研究规范](../../quant/research/README.md)、[code_check](../../quant/scripts/code_check.py)、deploy_rust_binary、Go deploy | 研究输入/固定源/清单 → 研究结论、验证收据、发布物 | 研究和构建可写本地；实际发布须既有授权；verify_ops_parity 为运维行为对账 | 本地开发/交付工具，不是生产资金逐笔核账 |
| M15 项目状态与历史 | [TASK_BOARD](../../quant/docs/TASK_BOARD.md)、[STATUS](../../quant/docs/STATUS.md)、[DECISIONS](../../quant/docs/DECISIONS.md) | 用户范围、Git/发布/运行证据 → 当前工作、状态快照、决策留底 | 记录不是实时监控，也不产生合入或生产操作权限 | 既有三个入口，本批不增加活跃文档种类 |
| M16 配置、账户与符号身份 | [Python paths](../../quant/config/paths.py)、[symbols](../../quant/hl/symbols.py)、Rust config、[Go config](../../quant-go/pkg/config/paths.go) | 环境/文件/CLI、内部名/库名/wire → 当前入口的明确身份和路径 | 各入口优先级须按源码核对，不假定全语言一样；凭据不进入文档或面板 | 现役共享边界，不是单独进程 |
| M17 告警投递 | [Rust alert](../../quant-rs/bins/xnlh-real/src/alert.rs)、[Python alert](../../quant/trading/alert.py)、ops heartbeat | 检查/交易/选股事件 → 通知与发送结果 | 外部 Telegram/网络；检查成功、发送成功、用户收件是不同事实 | 现役模块与定时命令，不能用“没有消息”推断正常 |

逐文件函数细节继续由源码和对应 README 维护；本清单以可审阅模块为粒度，不生成第二套 API 规范。
手动 CLI、测试调用与常驻/定时进程分别登记；没有 import 不足以认定代码废弃。

## 4. 数据权威来源与读写边界

| 数据 / 状态 | 权威来源 | 生产写入边界 | 主要消费者 / 限制 |
|---|---|---|---|
| 实际订单、成交、账户与余额 | 交易所对应账户、市场、事件 | 交易所执行；客户端采集事实 | 引擎/证据采集/核查；日志和本地缓存不是替代事实 |
| trades/equity/position_snapshots | trading_log.db 中已提交记录 | Rust real 核心账本写入 | 面板/审计只读；不是 market_data/trades 文件 |
| shadow_state | 分键的引擎/门禁/选股状态 | real、ops breadth、Python state 等依原职责写指定键 | 不能把整个 trading_log.db 称单写者或允许面板写入 |
| pool_symbols | 已桥接提交的运行池 | Python run_daily → pool_bridge 单事务 | Rust 加载与面板；评分表不等于已生效运行池 |
| account_evidence_* | 原始响应、解析结果和查询检查点 | real 的后台 account_collector | 查询遍历完成不等于财务全部覆盖 |
| account_cost_* / risk audit | 版本化侧账及当时风险决定 | real 的受控事务/后台侧账 | 修订不自动改旧连亏；资金费/NAV 未启用 |
| alpha_os.db / hyperliquid_1h.db | 各入口显式解析到的行情角色 | 引擎/ops 与选股保鲜按各自范围 | 本地两个逻辑名可能同实体；历史生产四实体证据不等于本轮重新核实 |
| universe.db | 选股内部评分与生命周期状态 | Python 选股链 | 运行池以桥接后 pool_symbols 为准；本地惯例路径 quant/universe/universe.db |
| market_data/、trades/ | 采集器小时分片 | market_collector | 样本文件、保留周期和空间预算，非交易核心表 |
| baseline / experiments.db | 已登记快照 / 对应实验台账 | baseline 封存；实验运行写自己的台账 | 门禁缓存保持源身份/WAL/固定字节；缺失不跨库回退 |
| PARAM_HASH / 运行配置 | 对应进程实际配置及其签名 | 随构建与批准部署进入运行 | 页面“展示标签”不是权威运行参数签名 |

本地具体软链和路径按现有配置保留；本图不改变读写者、不重新分库，也不推断今天生产物理路径。
每次核查都要区分逻辑名、解析后的物理文件与证据时点。

## 5. 可核对的入口与证据位置

| 边界 | 本轮静态依据 |
|---|---|
| 三常驻服务 | [real unit](../../quant/services/xnlh-real.service)、[dashboard unit](../../quant/services/xnlh-dashboard.service)、[collector unit](../../quant/services/xnlh-market-collector.service) 的 ExecStart/WorkingDirectory |
| 选股桥接与失败传播 | run_daily.py:330、569–580；桥接失败返回非0，非轮换周不改池 |
| 采集内容/目录 | market_collector.py:86–110、flush_symbol；.jsonl.gz，而非 K 线库 |
| 面板身份 | create_production_app、gunicorn.conf.py、unit；旧 README 内裸 Flask/绝对时延措辞不能替代当前源码 |
| 冻结兼容 | trading/__init__.py:9–13；只对参考目录增加包搜索路径，不新增生产入口 |
| Go 页面/CLI | cmd/xnlh-ctl/main.go 的 logs/serve 路由、pkg/serve/server.go 的路由注册 |
| 构建范围 | quant-rs/Cargo.toml workspace；锁文件、native 二进制和已安装扩展分别核对 |
| 新旧门禁 | [镜像终验](GATE_SHM_EQUIVALENCE_FIX_CODEX_20261026.md)与对应完整收据；是本地输入正确性，不是实盘事件证明 |

后续正式调查补齐选股经 rolling_engine 调用 SLTPEngine 的关系，详见调查报告。
这是边界核对，不是全量代码质量审计；没有逐行重审所有源码或新增性能/形式化要求。

## 6. 本轮优化与停止条件

已实施文档整理：
1. TASK_BOARD 的长过程移入完整历史，只展示当前、候选、已交付、能力/政策、事件观察和冻结项。
2. STATUS 改为仓内交付身份/生产观察/功能状态，旧金融与部署数据按原日期保存。
3. 原 206 个任务编号都在历史索引；压缩原文按 SHA 留存，阅读版仅重定位相对链接并清除行尾空白。
4. Q/E/L 十三项保留含义、证据时间窗和未覆盖处，不把观察/冻结项目改勾完成。

本轮完成条件：模块入口/数据职责可导航；历史可恢复；所有旧任务仍可查；
已有事实不冒充新核查；活跃文档数不增加。只做文档级检查，不跑全量门禁。
没有删库、清云端备份、修改 unit/cron、移动实现目录或重写调用关系。

## 7. 原后续顺序（被正式调查计划细化，未实施）

| 顺序 | 小范围 | 产物 / 验收 | 需另定的动作 |
|---|---|---|---|
| 1 | 本地资产按身份点名 + 云端只读运行资产清单 | 每项有位置、用途、来源、在役/历史状态和清理建议；凭据只登记路径，不读内容 | 删除、搬迁、改权限或改部署清单另按具体范围确认 |
| 2 | 沿现役输入→处理→落盘→执行→观测检查可见性 | 对每条链给当前入口、最近成功/失败的证据及有限缺项；复用现有页面能力 | 实现页面/状态接口前确认有限改动，避免新增平行工作台 |
| 3 | 仅处理已确认的边界冲突 | 一项实际冲突、一组真实入口回归、一个明确结束点 | 不因文件旧或名字不整齐就重构；核心/目录/生产仍按现有规则 |

当前后续顺序以[正式调查第7节](SYSTEM_SURVEY_20261027.md#7-有限后续计划与验收)为准，以下保留阶段一提议的来源。
本轮确认的文档漂移已通过状态入口和历史分离处理。
其余 README 的历史描述、Go 某些检查直接读主库等登记为后续核对关注点，不在本批偷偷改规则或运维行为。
用户的情绪与精力负担不自动变成新增工单；没有新事实时不继续扩大扫描。
