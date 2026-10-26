# 昨晚以来面板改动总评与收尾清单（codex，2026-10-26）

> 后续修复：本批五项已在T-FIX-20261026-DASHBOARD-DATA-CONSISTENCY候选实现并通过13/13，尚未合入/部署；见[修复与验收](DASHBOARD_DATA_CONSISTENCY_FIX_CODEX_20261026.md)。下文保留修复前评估和原始反例。

## 结论

继续维护现役 Python/Flask 面板与 Gunicorn 服务合适，当前评估没有提出重写框架、另建平台或更换服务器的依据。功能、只读边界和日常可读性有实际改善；异常数据一致性及一个真实按钮交互仍需收尾。

本轮确认 **5 个可复现的显示/交互问题**：4 个 P1 显示正确性问题、1 个 P2 损坏记录可观测问题。不涉及本轮修改交易策略、下单、Rust 风控或资金账本；没有把它们描述为 P0 资金执行事故。五项建议作为一个批次修复，不拆成五轮派单。

本轮只做评估和文档整理，**这些问题尚未修复**。没有连接生产，没有读取生产数据库、凭据或账户接口；生产状态引用上一批已保存的后检，不当作本轮实时取证。

## 范围与版本

- 起点：99e7e0b，面板补齐实施前。
- 当前主干：758f8f942ed8afac5a5ffe701c8651639d0e7514；当前面板业务最后修改为433f645。
- 覆盖 Python app/WSGI/服务与依赖清单、HTML/JS/CSS、Go 嵌入静态副本及双方部署清单、相关测试与实际发布记录。
- 本段差分没有 quant-rs 或 quant/trading 的业务修改。010e8e1/433f645包含的回测快照调整单独归类，不能当作面板运行所需功能。
- 所有下表时间均为 UTC。更早的模型/风控工程不在本轮重新验收。

| 源提交 | 时间 | 改动 |
|---|---|---|
| e70beec | 2026-10-25 12:15:24 | 现役数据正确性、只读健康、账户证据接口、WSGI 与部署清单 |
| aff7d03 / 22ac5e5 | 2026-10-25 14:24:36 / 14:35:07 | 交易费用明细、日志与证据页清理、手机卡片、恢复原透明度 |
| 41b4bab | 2026-10-25 15:27:44 | 移除资金费展示，费用与已实现盈亏显示两位 |
| 6cf81ee | 2026-10-25 17:57:00 | 信号逐条保留、状态映射、手机成交背景调整 |
| 433f645 | 2026-10-26 00:05:20 | 显示更多按钮、状态与原因分列、旧前缀清理、固定回测输入 |

## 已实现的能力及实际含义

| 部分 | 当前能力 | 重要口径 |
|---|---|---|
| 生产服务 | Gunicorn 工厂入口，单 worker / 4 threads，关闭 preload；遗留 SSE 返回410 | Flask 开发入口仍用于本地；服务定义走 Gunicorn。依赖清单固定 gunicorn26.2.0，本轮未重新安装或升级 |
| 认证与只读 | Basic Auth 未配置拒绝启动/服务，未认证401；SQLite mode=ro；健康读取现有权益心跳 | 缺库不建空库。工厂拒绝已知交易凭据；应用层隔离不等于已完成 OS 权限隔离 |
| 持仓与权益 | 使用最新整批 position_snapshots；识别 __FLAT__；拒绝非有限值、重复标的、矛盾空仓；权益新鲜度验证 | 正常路径不再把缺库/过期账户当成零仓；行情估值与基线异常仍有下列遗漏 |
| 止损与持仓时长 | 展示当前 shadow 键的有效 SL；不从历史其他生命周期借开仓时间；未给出的 TP 不拼造 | 页面 SL 是本地记录的参考价；本轮未增加交易所止损单实时核验 |
| 成交与费用 | 桌面表格和手机卡片显示 trades.pnl、fee_total；FEE / NET PNL / TOTAL FEES 两位 | pnl按原账本口径展示，不再次扣手续费。fee_total包含原账本已记录口径，不声称已逐笔重新交易所对账 |
| 全历史费用 | closed trades 全历史 Decimal 累加，单独取 fees.total | 接口成交列表最多100条，画面最近8条；总费不被列表截断。先全精度求和后四舍五入，可能不同于逐条显示金额之和 |
| 资金费 | 页面移除 FUNDING 列和手机行，顶部手续费不混入资金费 | 后端及数据库原字段保留。删除展示没有解决或改变资金费归属政策 |
| 信号与执行 | 最近500条已记录信号，UTC/rowid排序；25条递增；FLAT/PENDING/FAILED/EXECUTED/HOLDING/BLOCKED分别解释 | 展示 signals 已有记录，没有新建订单状态机或保证迟到成交必补写 signals。旧 PENDING 是历史记录，不是当前未决队列计数 |
| 显示减负 | 去掉固定score/conf和旧模块名前缀，保留具体拦截原因；移除证据Tab/重复决策日志 | 原证据、兼容只读API仍保留。没有删除策略或费用证据 |
| 设备与样式 | 原壁纸及 --glass=rgba(10,16,28,0.10) 保持；手机成交卡片和桌面表格各自显示 | 新版大规模布局没有实施。最新真实桌面/390手机测量均无横向溢出 |
| Go 与 Python | 共享 HTML/JS/CSS 字节同源；Go/Python 部署清单均包含 gunicorn.conf.py | 当前生产面板仍为 Python；同源静态资源不代替 Go 后端完整业务等价验收 |

## 五项确认问题：同一个后续修复批次

### R1 / P1：显示更多同时触发选项卡切换，隐藏信号列表

- **触发**：信号多于25条，点击实际页面上的“显示更多”。
- **代码**：[模板按钮](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/templates/terminal_v6.html#L248)、[通用监听](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/static/js/panel.js#L2249)；Go共享副本相同。
- **根因**：按钮复用了 audit-tab-btn 样式类，却没有 data-audit-tab。init对所有该类绑定切换监听，得到undefined，把所有选项卡内容设为inactive。
- **证据**：真实 Chrome 桌面、500宽以及 CDP 真390手机均测得 beforeMoreTabActive=true、afterMoreTabActive=false，行数已增到50，JavaScript错误数组为空。
- **影响**：更多记录已经加载但用户看不到；点击“信号与执行”Tab可以恢复。属于展示交互，不影响订单。
- **漏检原因**：原Node模拟DOM的querySelectorAll返回空列表，测试只覆盖按钮本身的点击回调，没有覆盖init绑定的另一条监听。上一轮这是codex漏检。
- **最小修复/验收**：切换监听只处理有data-audit-tab的真正导航按钮；点击更多后列表仍active、25→50→末页、计数与按钮隐藏一致。必须同时覆盖真实init监听。

### R2 / P1：陈旧参考K线仍被用于修正新鲜账本权益

- **触发**：价格缓存失效，数据库价格回退带stale=true，账户权益与持仓快照仍新鲜且有仓。
- **代码**：[价格回退](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/app.py#L755)、[估值输入](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/app.py#L813)、[权益调整](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/app.py#L862)。
- **证据**：私有夹具中账本权益1000、1份多仓入场100/快照标记价110、两日前参考价80。接口仍HTTP200/valid=true，ledger_equity=1000，显示equity=970；真实共享JS显示$970.0000。
- **影响**：行情卡可标陈旧，但权益数值已使用该价；用户看到的账户估值可能偏离新鲜账本。没有回写原权益或风控。
- **漏检原因**：已有测试关注价格缺失、NaN/Inf和账户心跳失败，未覆盖“合法数字+显式陈旧标记+新鲜持仓”的组合。
- **最小修复/验收**：陈旧/未来/未知时间的参考价不参与实时权益修正；保留可证明的账本或新鲜快照基准。覆盖WS新价、陈旧回退、缓存超时、无价格、短仓及空仓。

### R3 / P1：资金基线读取失败被折叠成零，显示虚假累计盈亏

- **触发**：最新equity与空仓快照有效，但基线读取出错，例如shadow_state表缺失。
- **代码**：[基线异常回退](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/app.py#L395)、[基线消费](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/app.py#L778)。
- **证据**：私有库删除shadow_state，保留equity1000与新鲜__FLAT__。接口HTTP200/valid=true、base_capital=0、total_pnl=1000。
- **影响**：整笔权益可被当作盈利；收益比例又可能因base=0显示0%。只影响面板，不改实际风控基线。
- **漏检原因/归因**：except返回零是早期遗留，非昨晚新加；旧测试覆盖整库缺失，没有覆盖“账户仍可读但基线查询失败”。
- **最小修复/验收**：区分可证明的真实零基线、缺可选配置时可读的首笔权益、基线不可读；不把错误当成零。测试合法零、首笔权益回退、缺表、坏值与非有限值。

### R4 / P1：交易区OPEN行在刷新失败后保留，能与新鲜空仓卡矛盾

- **触发**：交易区先成功读取有仓；随后账户监控证明空仓，而/api/positions或交易列表刷新失败。
- **代码**：[fetchTrades](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/static/js/panel.js#L185)、[OPEN渲染](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/static/js/panel.js#L1196)。
- **证据**：双端真实共享JS均复现：账户positions=0，交易区失败前后副标仍“1 OPEN”，原OPEN行保留。
- **影响**：同屏给出相互矛盾的仓位状态。历史成交可以有缓存，但未验证OPEN不能继续冒充当前仓位。
- **漏检原因**：已有失败测试覆盖权益/风险/配置/信号，未覆盖交易区独立openPositions缓存的失败失效。
- **最小修复/验收**：OPEN展示与统一已验证持仓状态一致，或对该独立读取失败明确失效；历史闭合交易与当前持仓分别处理。覆盖两端一成一败、部分失败、恢复和真正空仓。

### R5 / P2：损坏时间戳的信号被静默丢弃，空结果仍返回成功

- **触发**：signals存在记录，但ts无法解析；混合好坏记录也会静默丢弃坏行。
- **代码**：[信号归一化](https://github.com/2023501798-arch/XNLH/blob/758f8f942ed8afac5a5ffe701c8651639d0e7514/quant/dashboard/app.py#L336)。
- **证据**：私有signals表有1条EXECUTED、ts=invalid-time，/api/signals返回200及空数组。
- **影响**：已有记录被表现为“暂无信号”，完整性损失不可见。损坏数据条件未在生产核查。
- **漏检原因/归因**：原有continue行为遗留；最近测试只检查有效UTC、同日状态、缺库和排序。
- **最小修复/验收**：保留损坏记录的可见性或返回明确的不完整状态，不编造时间、不改历史库。覆盖全部损坏、混合记录与合法多时区。

## 验证、生产证据与限制

1. 当前源8个相关测试文件定向复跑：**59 passed in 33.23s，执行退出0**，含真实Gunicorn重启/认证/缺库及共享JS测试；[日志](dashboard-consolidation-20261026/targeted.log)。
2. 三项私有SQLite反例通过真实Flask读取路径复现，[输入与输出](dashboard-consolidation-20261026/probes.json)；共享JS进一步复现陈旧估值和OPEN缓存，[输出](dashboard-consolidation-20261026/ui-probes.json)。这些是缺陷复现，不算修复通过。
3. 真实Chrome验证，桌面实际宽1418、scroll1418；[CDP手机](dashboard-consolidation-20261026/mobile-390.json)实际宽390、scroll390。费用示例FEE0.0535→0.05、NET0.943→0.94、TOTAL1.093→1.09；原透明度保持；更多按钮隐藏Tab的缺陷同时确认。
4. 首轮CLI手机实际宽500，未当成390验收；后补CDP真390。首轮合成夹具漏fees.records且exit_type用大写，产生占位显示；更正夹具后截图与收据重采，首轮JSON仍保留。这些占位不列为生产缺陷。
5. 当前源已有全量13/13、543通过/5跳过，来源433f645，见既有dashboard-review-tail-20261026/full.json。本轮不改业务，未重复全量；通过数不掩盖本轮额外发现的五个缺口。
6. 最近一次生产独立后检为2026-10-26 00:30:39 UTC（dc2ae07记录）：来源758f8f9，HTML/JS新摘要一致，app/CSS与来源相同；dashboard2889378/2889380，real2855416/collector1755712未重启；00:30:27日志785.76/0仓。**本轮未刷新生产事实**。
7. T-OPS-14面板降权/文件系统凭据隔离仍为既有suspended；本次认证与应用启动检查不等于解冻它。没有另立权限或平台改造工单。
8. 旧96笔回测输入缺失与新105快照已分别登记，未在此重新定档。它不是上述面板缺陷的运行依赖，也不以本次59项成功掩盖历史证据缺口。

## 发布与记录的一致性

当前main758f8f9包含功能源；之前两份已推送但未合的部署记录cff5b107、dc2ae07解释了主干看板为什么仍有“未发布/待合”旧文案。本评估候选仅承接它们的归档证据、DECISIONS和任务状态；原分支不重复合，证据字节指纹写入[清单](dashboard-consolidation-20261026/receipt.json)。这只是记录整理，不进行第二次部署。

## 建议下一步

- 一个限定批次修复R1–R5：预计仅app.py及Python/Go共享panel.js三个业务文件，加对应测试；保持壁纸/透明度、费用口径、接口只读和Gunicorn配置。
- 不改Rust、模型/风控参数、数据库结构、真实资金基线；不新建平台、不重排页面。
- 先补五项反向场景，再集中实现、真实按钮/桌面/390手机验收，冻结候选后只跑一次全量门禁；失败则据实处理。
- 该建议登记为T-FIX-20261026-DASHBOARD-DATA-CONSISTENCY，**尚未开工，待用户确认范围**。

## 复现入口与附件

归档的probes.py、probe_ui.py、browser_audit.py和browser_390.py以脚本父目录为源码根。复现时仅将这些审计助手复制到固定源码工作树的scratch/再运行；不运行历史部署目录里的生产助手。浏览器测试使用Windows Chrome、localhost合成API、替代WebSocket及CSP外网阻断；未使用生产凭据或数据。

[桌面截图](dashboard-consolidation-20261026/desktop.png) · [390手机截图](dashboard-consolidation-20261026/mobile-390.png) · [浏览器收据](dashboard-consolidation-20261026/browser.json) · [版本与来源清单](dashboard-consolidation-20261026/receipt.json)。
